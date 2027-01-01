"""Разбор записей разговоров trace.py: счёт токенов, цена, ходы, субагенты, выжимка, ответы наблюдателя.

Правило 7 из docs/TESTING.md: формат записи Claude Code закрепляется на настоящих обезличенных
образцах из tests/data. Свидетель, которого код не может подделать, — строка cost-state, которую
пишет сам Claude Code: в ней его собственный счёт токенов и цены. Синтетика — только в дополнение.
Langfuse не настроен (HOME подменён), в сеть тесты не ходят.
"""
import datetime
import gc
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
sys.path.insert(0, SCRIPTS)
if "trace" in sys.modules and not os.path.abspath(getattr(sys.modules["trace"], "__file__", "")).startswith(SCRIPTS):
    del sys.modules["trace"]  # одноимённый модуль стандартной библиотеки
import trace  # noqa: E402

SMALL = os.path.join(DATA, "small.jsonl")              # один запрос, один ответ, часовой кэш
WITH_SUB = os.path.join(DATA, "with_subagent.jsonl")   # разговор с субагентом-критиком
CONTINUED = os.path.join(DATA, "continued.jsonl")      # продолжение разговора: начало скопировано из прошлого
FIELDS = (("input", "input_tokens"), ("output", "output_tokens"), ("input_cache_read", "cache_read_input_tokens"),
          ("input_cache_creation", "cache_creation_input_tokens"))


def rows_of(path):
    with open(path) as handle:
        return [json.loads(line) for line in handle if line.strip()]


def direct_usage(path):
    """Счёт прямо по файлу: каждое сообщение модели (message.id) — один раз, поля usage как записаны."""
    seen = {}
    for row in rows_of(path):
        if row.get("type") == "assistant":
            seen.setdefault(row["message"]["id"], row["message"]["usage"])
    total = {mine: sum(u.get(theirs, 0) for u in seen.values()) for mine, theirs in FIELDS}
    total["input_cache_creation_1h"] = sum((u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
                                           for u in seen.values())
    return total, len(seen)


def parsed_usage(path):
    answers = [a for turn in trace.parse(path) for a in turn["answers"]]
    keys = [mine for mine, _ in FIELDS] + ["input_cache_creation_1h"]
    return {k: sum(a["usage"][k] for a in answers) for k in keys}, len(answers)


def cost_state(path):
    """Последняя строка cost-state: счёт самого Claude Code по моделям."""
    return [r for r in rows_of(path) if r.get("type") == "cost-state"][-1]["modelUsage"]


def etalon_prices():
    with open(os.path.join(ROOT, "etalon", "prices.json")) as handle:
        data = json.load(handle)
    return data.get("models", data)


# ---------- синтетика в дополнение к образцам ----------

def prompt(ts, text="сделай", **extra):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}, **extra}


def answer(ts, ident, text="ок", tools=(), model="m", out=10):
    content = [{"type": "text", "text": text}] if text else []
    content += [{"type": "tool_use", "id": tid, "name": name, "input": given} for tid, name, given in tools]
    return {"type": "assistant", "timestamp": ts, "message": {
        "id": ident, "model": model, "content": content,
        "usage": {"input_tokens": 1, "output_tokens": out, "cache_read_input_tokens": 0,
                  "cache_creation_input_tokens": 0}}}


def result(ts, tid, output="готово", error=False):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": output, "is_error": error}]}}


def write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        for row in rows:
            handle.write((row if isinstance(row, str) else json.dumps(row, ensure_ascii=False)) + "\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.base, "home")
        self.saved = trace.HOME
        trace.HOME = os.path.join(self.home, ".claude", "provodnik")
        trace.NOTES.clear()
        trace.BROKEN.clear()
        trace.SCORES.clear()

    def tearDown(self):
        trace.HOME = self.saved
        trace.NOTES.clear()
        self.tmp.cleanup()

    def session(self, rows, name="s.jsonl"):
        path = os.path.join(self.base, "store", name)
        write(path, rows)
        return path


class GoldenTest(Base):
    """Настоящие записи: числа разбора сходятся с файлом и со счётом самого Claude Code."""

    def test_tokens_match_direct_count_on_every_sample(self):
        for path in (SMALL, WITH_SUB, CONTINUED, *[s for _, s in trace.subagents(WITH_SUB)]):
            with self.subTest(sample=os.path.basename(path)):
                expected, n = direct_usage(path)
                got, m = parsed_usage(path)
                self.assertEqual(got, expected, f"{path}: разбор разошёлся с usage в файле")
                self.assertEqual(m, n, f"{path}: сообщение модели посчитано не один раз")

    def test_hour_cache_tokens_and_price_match_claude_code_own_count(self):
        """cost-state пишет сам Claude Code: токены и totalCostUSD — внешний свидетель цены часового кэша."""
        witness = cost_state(SMALL)["claude-sonnet-5-5"]
        got, _ = parsed_usage(SMALL)
        self.assertEqual((got["input"], got["output"], got["input_cache_read"], got["input_cache_creation"],
                          got["input_cache_creation_1h"]),
                         (witness["inputTokens"], witness["outputTokens"], witness["cacheReadInputTokens"],
                          witness["cacheCreationInputTokens"], witness["cacheCreationEphemeral1hInputTokens"]))
        price = etalon_prices()["claude-sonnet-5-5"]
        usd = sum(trace.answer_cost(a["usage"], price) for t in trace.parse(SMALL) for a in t["answers"])
        self.assertAlmostEqual(usd, witness["costUSD"], places=9)

    def test_subagent_tokens_and_price_match_claude_code_own_count(self):
        (kind, sub), = trace.subagents(WITH_SUB)
        self.assertEqual(kind, "provodnik:critic")  # тип берётся из настоящего .meta.json
        witness = cost_state(WITH_SUB)["claude-sonnet-5-5"]
        answers = [a for t in trace.parse(sub) for a in t["answers"]]
        self.assertEqual({a["model"] for a in answers}, {"claude-sonnet-5-5"})
        self.assertEqual(sum(a["usage"]["output"] for a in answers), witness["outputTokens"])
        self.assertEqual(sum(a["usage"]["input_cache_creation"] for a in answers), witness["cacheCreationInputTokens"])
        price = etalon_prices()["claude-sonnet-5-5"]
        self.assertAlmostEqual(sum(trace.answer_cost(a["usage"], price) for a in answers), witness["costUSD"], places=9)

    def test_counts_take_main_and_subagent_once(self):
        main, _ = direct_usage(WITH_SUB)
        sub, _ = direct_usage(trace.subagents(WITH_SUB)[0][1])
        numbers, _, _ = trace.counts(WITH_SUB, etalon_prices())
        self.assertEqual(numbers["вывод, токены"], main["output"] + sub["output"])
        self.assertEqual(numbers["субагентов"], 1)
        self.assertEqual(numbers["модели проверяющих"], ["critic: claude-sonnet-5-5"])
        self.assertNotIn("цена не посчитана для моделей", numbers)

    def test_one_human_request_is_one_turn(self):
        """В small.jsonl человек написал один раз (одна строка user с текстом), модель ответила один раз.
        Строки queue-operation перед запросом несут время, но ходом не являются."""
        humans = [r for r in rows_of(SMALL) if r.get("type") == "user" and isinstance(r["message"]["content"], str)]
        self.assertEqual(len(humans), 1)
        self.assertEqual(trace.counts(SMALL, etalon_prices())[0]["ходов"], 1)

    def test_tool_results_and_meta_rows_do_not_start_turns(self):
        turns = trace.parse(WITH_SUB)
        with_tools = [t for t in turns if t["tools"]]
        self.assertEqual(len(with_tools), 1)
        self.assertEqual(len(with_tools[0]["answers"]), 2)  # три строки одного сообщения и ещё одно сообщение
        self.assertEqual(len(with_tools[0]["tools"]), 2)
        self.assertTrue(all(tool["output"] is not None for tool in with_tools[0]["tools"]))

    def test_unknown_record_type_and_new_fields_do_not_break_parsing(self):
        rows = rows_of(SMALL)
        for row in rows:
            if row["type"] == "assistant":
                row["message"]["usage"]["future_tokens"] = 7
                row["message"]["new_field"] = {"x": [1, 2]}
                row["message"]["content"].append({"type": "future_block", "data": "x"})
        rows.insert(5, {"type": "brand-new-kind", "timestamp": "2026-11-27T14:18:21.000Z", "payload": {"a": 1}})
        path = self.session(rows + ["{не json", "[1, 2]", "ещё мусор"])
        numbers, _, _ = trace.counts(path, etalon_prices())
        before, _, _ = trace.counts(SMALL, etalon_prices())
        self.assertEqual(numbers["вывод, токены"], before["вывод, токены"])
        self.assertEqual(numbers["цена"], before["цена"])
        self.assertEqual(numbers["строк не разобрано"], 3)  # битое не пропадает молча (правило 8)

    def test_broken_bytes_do_not_break_parsing(self):
        path = self.session(rows_of(SMALL))
        with open(path, "ab") as handle:
            handle.write(b'{"type": "x", "t": "\xff\xfe"}\n')
        self.assertEqual(parsed_usage(path), parsed_usage(SMALL))

    def test_record_whose_message_is_not_an_object_does_not_break_parsing(self):
        """Правило 8. В живых записях такого пока нет, но новый тип записи может принести «message» строкой;
        хук конца хода ловит только ValueError, и разбор такой записи уронил бы его."""
        rows = rows_of(SMALL)
        rows.insert(5, {"type": "assistant-v2", "timestamp": "2026-11-27T14:18:21.500Z", "message": "строка"})
        numbers, _, _ = trace.counts(self.session(rows), etalon_prices())
        self.assertEqual(numbers["вывод, токены"], direct_usage(SMALL)[0]["output"])


class CountsTest(Base):
    def test_not_a_transcript_is_an_error_with_broken_lines(self):
        path = self.session([{"a": 1}, "мусор", {"type": "summary"}])
        with self.assertRaises(ValueError) as caught:
            trace.counts(path)
        self.assertIn("строк не разобрано: 1", str(caught.exception))
        with self.assertRaises(ValueError):
            trace.counts(self.session([{"type": "summary", "timestamp": "2026-12-01T10:00:00Z"}], "t.jsonl"))

    def test_only_a_prompt_is_a_transcript(self):
        numbers, _, _ = trace.counts(self.session([prompt("2026-12-01T10:00:00Z")]))
        self.assertNotIn("ответы модели", numbers)
        for key in ("ответы не по-русски", "ошибки инструментов", "цена", "скрипты оболочки: с ошибкой",
                    "скрипты оболочки: дольше 30 с", "принято вех в этом разговоре"):
            self.assertEqual(numbers[key], 0, key)  # ноль виден, а не пропущен

    def test_turns_are_numbered_by_human_requests(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a"), "",
                             prompt("2026-12-01T10:01:00Z"), answer("2026-12-01T10:01:01Z", "b", text="")])
        numbers, turns, _ = trace.counts(path)
        self.assertEqual(numbers["ходов"], 2)
        self.assertEqual([t["n"] for t in turns], [1, 2])
        self.assertEqual(turns[1]["said"], "")  # ответ без текста — итога хода нет

    def test_missing_usage_fields_count_as_zero(self):
        row = answer("2026-12-01T10:00:01Z", "a")
        row["message"]["usage"] = {}
        turns = trace.parse(self.session([prompt("2026-12-01T10:00:00Z"), row]))
        self.assertEqual(turns[0]["answers"][0]["usage"], {"input": 0, "output": 0, "input_cache_read": 0,
                                                           "input_cache_creation": 0, "input_cache_creation_1h": 0})
        self.assertEqual(trace.answer_cost({"output": 10}, {}), 0)
        self.assertEqual(trace.answer_cost({}, {"input": 1, "output": 1, "input_cache_read": 1,
                                                "input_cache_creation": 1}), 0)

    def test_tools_without_id_or_name_stay_apart(self):
        row = answer("2026-12-01T10:00:01Z", "a", tools=[(None, None, {"command": "a"}), (None, "Bash", {"command": "b"})])
        path = self.session([prompt("2026-12-01T10:00:00Z"), row])
        tools = trace.parse(path)[0]["tools"]
        self.assertEqual([t["name"] for t in tools], ["tool", "Bash"])
        self.assertNotEqual(tools[0]["id"], tools[1]["id"])
        self.assertEqual([t["id"] for t in trace.parse(path)[0]["tools"]], [t["id"] for t in tools])  # устойчиво

    def test_text_of_takes_only_text_blocks(self):
        self.assertEqual(trace.text_of([{"type": "thinking", "thinking": "x"}, {"type": "text"},
                                        {"type": "text", "text": "a"}, "строка", {"type": "tool_use", "text": "b"}]),
                         "\na")
        self.assertEqual(trace.text_of(None), "")

    def test_unknown_model_is_reported_synthetic_and_missing_are_not(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a1", model="new-model"),
                             answer("2026-12-01T10:00:02Z", "a2", model="<synthetic>"),
                             answer("2026-12-01T10:00:03Z", "a3", model=None),
                             answer("2026-12-01T10:00:04Z", "a4", model="m", out=1000),
                             answer("2026-12-01T10:00:05Z", "a5", model="m", out=234)])
        numbers, _, _ = trace.counts(path, {"m": {"output": 0.001}})
        self.assertEqual(numbers["цена не посчитана для моделей"], ["new-model"])
        self.assertEqual(numbers["цена"], 1.23)  # оба ответа, до центов
        self.assertEqual(numbers["ответы модели"], 5)

    def test_rows_without_message_id_are_told_apart_by_uuid(self):
        one, two = answer("2026-12-01T10:00:01Z", None), answer("2026-12-01T10:00:02Z", None)
        one["uuid"], two["uuid"] = "u1", "u2"
        turns = trace.parse(self.session([prompt("2026-12-01T10:00:00Z"), one, two]))
        self.assertEqual([a["id"] for a in turns[0]["answers"]], ["u1", "u2"])

    def test_same_message_in_several_rows_is_one_answer_with_joined_text(self):
        turns = trace.parse(self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a", "раз"),
                                          answer("2026-12-01T10:00:02Z", "a", "два"),
                                          answer("2026-12-01T10:00:03Z", "a", "")]))
        self.assertEqual(len(turns[0]["answers"]), 1)
        self.assertEqual(turns[0]["answers"][0]["text"], "раз\nдва")
        self.assertEqual(turns[0]["said"], "два")

    def test_meta_user_row_is_not_a_new_turn(self):
        turns = trace.parse(self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a"),
                                          prompt("2026-12-01T10:00:02Z", "<напоминание>", isMeta=True),
                                          answer("2026-12-01T10:00:03Z", "b"),
                                          prompt("2026-12-01T10:00:04Z", [{"type": "text", "text": "ещё"}])]))
        self.assertEqual([len(t["answers"]) for t in turns], [2, 0])
        self.assertEqual(turns[1]["prompt"], "ещё")

    def test_tool_errors_and_results_are_matched_by_id(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"),
                             answer("2026-12-01T10:00:01Z", "a", tools=[("t1", "Bash", {"command": "ls"}),
                                                                       ("t2", "Read", {"file_path": "/x"}),
                                                                       ("t3", "Bash", "строкой")]),
                             result("2026-12-01T10:00:05Z", "t1", "нет файла", error=True),
                             result("2026-12-01T10:00:09Z", "t2", "текст")])
        numbers, turns, _ = trace.counts(path)
        self.assertEqual((numbers["вызовы инструментов"], numbers["ошибки инструментов"]), (3, 1))
        tools = {t["id"]: t for t in turns[0]["tools"]}
        self.assertEqual(tools["t2"]["output"], "текст")
        self.assertEqual(tools["t2"]["end"], "2026-12-01T10:00:09Z")
        self.assertIsNone(tools["t3"]["output"])
        self.assertEqual(tools["t3"]["input"], {"значение": "строкой"})
        self.assertEqual(turns[0]["end"], "2026-12-01T10:00:09Z")

    def test_agent_work_counts_pauses_up_to_five_minutes(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:04:00Z", "a"),
                             answer("2026-12-01T10:24:00Z", "b"),  # 20 минут ожидания — считаем 5
                             prompt("2026-12-01T11:00:00Z"), answer("2026-12-01T11:01:00Z", "c")])
        numbers, _, _ = trace.counts(path)
        self.assertEqual(numbers["работа агента, мин"], 10)
        self.assertEqual(numbers["самый долгий ход, мин"], 9)

    def test_non_russian_answers_are_counted_only_when_long(self):
        english = "This is a long answer written entirely in English, well over eighty characters in length."
        russian = "Это длинный ответ, написанный по-русски, в нём заведомо больше восьмидесяти знаков текста."
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a", english),
                             prompt("2026-12-01T10:01:00Z"), answer("2026-12-01T10:01:01Z", "b", russian),
                             prompt("2026-12-01T10:02:00Z"), answer("2026-12-01T10:02:01Z", "c", "Short English.")])
        self.assertEqual(trace.counts(path)[0]["ответы не по-русски"], 1)

    def test_non_russian_boundary_is_eighty_one_characters_and_a_fifth_cyrillic(self):
        cases = (("x" * 81, 1), ("x" * 80, 0), ("я" * 16 + "x" * 65, 1), ("я" * 17 + "x" * 64, 0))
        for text, expected in cases:
            path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a", text)],
                                f"r{len(text)}{expected}{text[0]}.jsonl")
            with self.subTest(text=text[:20]):
                self.assertEqual(trace.counts(path)[0]["ответы не по-русски"], expected)

    def test_shell_scripts_errors_and_slow_runs(self):
        script = "python3 ~/somewhere/provodnik/scripts/check.py ."
        path = self.session([prompt("2026-12-01T10:00:00Z"),
                             answer("2026-12-01T10:00:00Z", "a", tools=[("t1", "Bash", {"command": script}),
                                                                       ("t2", "Bash", {"command": script}),
                                                                       ("t3", "Bash", {"command": "sleep 60"})]),
                             result("2026-12-01T10:00:31Z", "t1", "упало", error=True),
                             result("2026-12-01T10:00:30Z", "t2"), result("2026-12-01T10:01:00Z", "t3")])
        numbers = trace.counts(path)[0]
        self.assertEqual(numbers["скрипты оболочки: с ошибкой"], 1)
        self.assertEqual(numbers["скрипты оболочки: дольше 30 с"], 1)  # 31 с — да, ровно 30 — нет, чужая команда — нет

    def test_repeated_downloads(self):
        tools = [("t1", "Bash", {"command": "curl -sL https://example.org/a/"}),
                 ("t2", "Bash", {"command": "wget https://example.org/a."}),
                 ("t3", "Bash", {"command": "git clone https://example.org/b"}),
                 ("t4", "Bash", {"command": "echo https://example.org/b"})]
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a", tools=tools)])
        self.assertEqual(trace.counts(path)[0]["повторные скачивания"], 1)

    def test_keys_in_tool_output(self):
        key = "sk-ant-api03-" + "Ab1" * 10
        path = self.session([prompt("2026-12-01T10:00:00Z"),
                             answer("2026-12-01T10:00:01Z", "a", tools=[("t1", "Bash", {"command": "env"}),
                                                                       ("t2", "Read", {"file_path": "/a"}),
                                                                       ("t3", "Read", {"file_path": "/b"})]),
                             result("2026-12-01T10:00:02Z", "t1", "KEY=" + key),
                             result("2026-12-01T10:00:02Z", "t2", [{"type": "text", "text": "ghp_" + "x1" * 12}]),
                             result("2026-12-01T10:00:02Z", "t3", "pk-xbox-series-controller-black-edition")])
        self.assertEqual(trace.counts(path)[0]["ключи в выводе"], 2)

    def test_milestone_acceptance_by_text_and_by_button(self):
        ask = ("t1", "AskUserQuestion", {"questions": []})
        path = self.session([prompt("2026-12-01T10:00:00Z", "  Веха принята, дальше"),
                             answer("2026-12-01T10:00:01Z", "a", tools=[ask]),
                             result("2026-12-01T10:00:02Z", "t1", 'Ответы: "Как веха?"="Утверждаю"'),
                             prompt("2026-12-01T10:01:00Z", "веха не принята"), answer("2026-12-01T10:01:01Z", "b"),
                             prompt("2026-12-01T10:02:00Z", "есть замечания"), answer("2026-12-01T10:02:01Z", "c"),
                             prompt("2026-12-01T10:03:00Z", "принимаю"), answer("2026-12-01T10:03:01Z", "d")])
        self.assertEqual(trace.counts(path)[0]["принято вех в этом разговоре"], 3)

    def test_scouts_and_checkers_from_subagent_meta(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a")], "main.jsonl")
        folder = path[:-6] + "/subagents/"
        web = [("w1", "WebSearch", {"query": "q"}), ("w2", "WebFetch", {"url": "u"}), ("w3", "Read", {})]
        write(folder + "agent-1.jsonl", [prompt("2026-12-01T10:00:02Z"), answer("2026-12-01T10:00:03Z", "s1", tools=web)])
        write(folder + "agent-2.jsonl", [prompt("2026-12-01T10:00:02Z"),
                                         answer("2026-12-01T10:00:03Z", "s2", tools=web[:2] + web[:1])])
        write(folder + "agent-3.jsonl", [prompt("2026-12-01T10:00:02Z"),
                                         answer("2026-12-01T10:00:03Z", "r1", model="claude-x", tools=web)])
        write(folder + "agent-4.jsonl", [prompt("2026-12-01T10:00:02Z"), answer("2026-12-01T10:00:03Z", "g1")])
        write(folder + "agent-5.jsonl", [prompt("2026-12-01T10:00:02Z"), answer("2026-12-01T10:00:03Z", "o1", model="o")])
        write(folder + "agent-6.jsonl", [prompt("2026-12-01T10:00:02Z"), answer("2026-12-01T10:00:03Z", "u1", model="u")])
        write(folder + "agent-7.jsonl", [prompt("2026-12-01T10:00:02Z"), answer("2026-12-01T10:00:03Z", "e1")])
        for name, kind in (("agent-1", "provodnik:scout"), ("agent-2", "scout"), ("agent-3", "provodnik:code-reviewer"),
                           ("agent-5", "observer"), ("agent-6", "x:y:auditor")):
            write(folder + name + ".meta.json", [{"agentType": kind}])
        write(folder + "agent-4.meta.json", ["{битый"])
        write(folder + "agent-7.meta.json", [{"другое": 1}])
        numbers, _, subs = trace.counts(path)
        self.assertEqual([k for k, _ in subs], ["provodnik:scout", "scout", "provodnik:code-reviewer", "agent",
                                                "observer", "x:y:auditor", "agent"])
        self.assertEqual(numbers["разведчиков"], 2)
        self.assertEqual(numbers["разведчик: меньше всего страниц и поисков"], 2)
        self.assertEqual(numbers["модели проверяющих"], ["auditor: u", "code-reviewer: claude-x", "observer: o"])
        self.assertEqual(numbers["ответы модели"], 8)

    def test_hour_cache_write_beyond_total_is_capped(self):
        usage = {"input_cache_creation": 100, "input_cache_creation_1h": 300}
        self.assertAlmostEqual(trace.answer_cost(usage, {"input": 1.0, "input_cache_creation": 1.25}), 200.0)
        self.assertAlmostEqual(trace.answer_cost({"input": 3, "output": 2, "input_cache_read": 10},
                                                 {"input": 1.0, "output": 5.0, "input_cache_read": 0.1}), 14.0)


class ProjectTest(Base):
    def setUp(self):
        super().setUp()
        self.p = os.path.join(self.base, "proj")
        os.makedirs(os.path.join(self.p, "src", "deep"))
        with open(os.path.join(self.p, "ROUTE.md"), "w") as handle:
            handle.write("# М\n")

    def turns(self, names, cwd=None):
        tools = [(f"t{i}", name, {"file_path": os.path.join(self.p, "src", "deep", f"{i}.py")})
                 for i, name in enumerate(names)]
        first = prompt("2026-12-01T10:00:00Z", cwd=cwd) if cwd else prompt("2026-12-01T10:00:00Z")
        return trace.parse(self.session([first, answer("2026-12-01T10:00:01Z", "a", tools=tools)]))

    def test_three_edits_inside_a_route_folder_name_the_project(self):
        self.assertEqual(trace.project_of(self.turns(["Edit", "Write", "MultiEdit"])), self.p)

    def test_reads_before_edits_and_notebooks_count(self):
        self.assertEqual(trace.project_of(self.turns(["Read", "Edit", "NotebookEdit", "Edit"])), self.p)

    def test_edits_without_path_or_at_root_end(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"),
                             answer("2026-12-01T10:00:01Z", "a", tools=[("t1", "Edit", {}), ("t2", "Write", {"file_path": "/x.py"}),
                                                                       ("t3", "Edit", {"file_path": "x.py"})])], "root.jsonl")
        self.assertEqual(trace.project_of(trace.parse(path)), "")

    def test_two_edits_or_reads_are_not_enough(self):
        self.assertEqual(trace.project_of(self.turns(["Edit", "Write", "Read", "Read"])), "")
        self.assertEqual(trace.project_of(self.turns(["Read"] * 5)), "")

    def test_cwd_with_route_is_the_fallback(self):
        self.assertEqual(trace.project_of(self.turns(["Read"], cwd=self.p)), self.p)
        self.assertEqual(trace.project_of(self.turns(["Read"], cwd=self.base)), "")

    def test_laws_read_the_verdict_line_of_check_py(self):
        """Контракт между программами (правило 31): trace читает итоговые строки check.py."""
        with mock.patch.dict(os.environ, {"HOME": self.home}):
            got = trace.laws(self.p)
        self.assertIsNotNone(got)
        passed, total, failed = got
        self.assertLess(passed, total)
        self.assertIn("Масштаб назван в ROUTE.md (закон 1)", failed)
        self.assertIsNone(trace.laws(""))
        self.assertIsNone(trace.laws(os.path.join(self.base, "нет-такой")))


class TextTest(Base):
    def test_secrets_are_masked_but_lookalike_addresses_are_not(self):
        fake = "sk-" + "ant-api03-" + "abcdefghij1234567890"  # поддельный ключ собран из частей: хук коммита ищет ключи
        self.assertEqual(trace.cut(f"ключ {fake} в тексте"), "ключ sk-ant-…скрыто в тексте")
        self.assertEqual(trace.cut("ghp_" + "a1" * 10), "ghp_a1a1…скрыто")
        self.assertEqual(trace.cut("pk-xbox-series-controller-black-edition"), "pk-xbox-series-controller-black-edition")
        self.assertEqual(trace.cut("sk-ab12cdefgh"), "sk-ab12cdefgh")  # короткое — не ключ

    def test_cut_keeps_exact_limit_and_counts_the_rest(self):
        self.assertEqual(trace.cut("абвгд", 5), "абвгд")
        self.assertEqual(trace.cut("абвгде", 5), "абвгд… [ещё 1 знаков]")
        self.assertEqual(trace.cut({"a": "б"}), '{"a": "б"}')

    def test_digest_hides_keys_and_keeps_start_and_end(self):
        key = "sk-proj-" + "Zz9" * 10
        path = self.session([prompt("2026-12-01T10:00:00Z", "НАЧАЛО " + "а" * 3000),
                             answer("2026-12-01T10:00:01Z", "a", "смотрю", tools=[("t1", "Bash", {"command": "cat .env"})]),
                             result("2026-12-01T10:00:02Z", "t1", "KEY=" + key, error=True),
                             prompt("2026-12-01T10:01:00Z", "б" * 3000), answer("2026-12-01T10:01:01Z", "b", "КОНЕЦ")])
        full = trace.digest(path, 10 ** 6)
        self.assertNotIn(key, full)
        self.assertIn("Bash !ОШИБКА: cat .env", full)
        self.assertIn("агент: смотрю", full)
        short = trace.digest(path, 600)
        self.assertTrue(short.lstrip().startswith("[") and "НАЧАЛО" in short[:100])
        self.assertTrue(short.endswith("ИТОГ ХОДА: КОНЕЦ"))
        self.assertLess(len(short), 700)

    def test_digest_shows_outputs_only_for_errors_and_questions(self):
        tools = [("t1", "Read", {"file_path": "/a"}), ("t2", "AskUserQuestion", {"description": "вопрос"}),
                 ("t3", "Bash", {"command": "false"})]
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a", "думаю", tools=tools),
                             result("2026-12-01T10:00:02Z", "t1", "СОДЕРЖИМОЕ"), result("2026-12-01T10:00:02Z", "t2", "ОТВЕТ"),
                             result("2026-12-01T10:00:02Z", "t3", "СБОЙ", error=True)])
        text = trace.digest(path, 10 ** 6)
        self.assertNotIn("СОДЕРЖИМОЕ", text)
        self.assertIn("-> ОТВЕТ", text)
        self.assertIn("Bash !ОШИБКА: false\n      -> СБОЙ", text)
        self.assertIn("    Read: /a", text)
        self.assertEqual(text.count("агент: думаю"), 1)  # текст ответа — один раз на несколько вызовов
        self.assertEqual(trace.digest(path, len(text)), text)  # ровно в предел — не режется

    def test_digest_max_wants_a_number(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a", "готово")])
        for given, code in (("abc", 2), ("1000", 0)):
            with self.subTest(max=given), mock.patch.object(sys, "argv", ["trace.py", "digest", path, "--max", given]), \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                self.assertEqual(trace.main(), code)
            self.assertIn("--max ждёт число" if code else trace.digest(path, 1000), out.getvalue())

    def test_digest_includes_subagents(self):
        path = self.session([prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a", "главный")], "m.jsonl")
        write(path[:-6] + "/subagents/agent-1.jsonl", [prompt("2026-12-01T10:00:02Z", "задание"),
                                                      answer("2026-12-01T10:00:03Z", "b", "ответ субагента")])
        text = trace.digest(path, 10 ** 6)
        self.assertLess(text.index("главный"), text.index("===== субагент agent ====="))
        self.assertIn("ответ субагента", text)


    def test_digest_refuses_a_file_without_turns_like_counts(self):
        for name, rows in (("empty.jsonl", []), ("braces.jsonl", [{}])):
            with self.subTest(file=name):
                path, said = self.session(rows, name), {}
                for mode in ("counts", "digest"):
                    with mock.patch.object(sys, "argv", ["trace.py", mode, path]), \
                            mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                        said[mode] = (trace.main(), out.getvalue())
                self.assertEqual(said["digest"], said["counts"])
                self.assertEqual(said["digest"][0], 1)
                self.assertIn("это не запись разговора Claude Code", said["digest"][1])


class FilesTest(Base):
    def test_files_are_closed(self):
        """Правило 13: незакрытый файл — предупреждение, а предупреждения считаются ошибками."""
        os.makedirs(trace.HOME)
        for name, text in (("langfuse.env", "LANGFUSE_BASE_URL=x\n"), ("prices.json", "{}")):
            with open(os.path.join(trace.HOME, name), "w") as handle:
                handle.write(text)
        sub = os.path.join(self.base, "m", "subagents")
        write(os.path.join(sub, "agent-1.jsonl"), [])
        write(os.path.join(sub, "agent-1.meta.json"), [{"agentType": "scout"}])
        answers = os.path.join(self.base, "a.json")
        write(answers, [[{"вопрос": "Q", "ответ": "нет"}]])
        calls = {"config": trace.config, "prices": lambda: trace.prices(None),
                 "subagents": lambda: trace.subagents(os.path.join(self.base, "m.jsonl")),
                 "verdict": lambda: trace.verdict(None, SMALL, answers, "прогон")}
        for name, call in calls.items():
            with self.subTest(function=name), warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ResourceWarning)
                call()
                gc.collect()
                self.assertEqual([str(w.message)[:60] for w in caught if w.category is ResourceWarning], [])


class MemoryTest(Base):
    def test_big_record_is_not_held_whole(self):
        """Найдено в В1: parse держал в памяти все строки записи сразу; cost.py по 5 ГБ записей на 8 ГБ ОЗУ
        увёл машину в своп на 26 ГБ. Строки, которые в ход не попадают, память не занимают."""
        import tracemalloc
        junk = "x" * 100_000
        rows = [{"type": "user", "timestamp": "2026-01-01T00:00:00Z", "message": {"content": "сделай"}}]
        rows += [{"type": "progress", "timestamp": "2026-01-01T00:00:01Z", "data": junk} for _ in range(200)]
        rows.append({"type": "garbage"})
        path = self.session(rows)
        with open(path, "a") as handle:
            handle.write("не json\n")
        tracemalloc.start()
        try:
            turns = trace.parse(path)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(len(turns), 1)
        self.assertEqual(trace.BROKEN[path], 1)
        self.assertLess(peak, os.path.getsize(path) // 4, f"пик {peak} при файле {os.path.getsize(path)}")


class ObserverTest(Base):
    def answers(self, items):
        path = os.path.join(self.base, "answers.json")
        with open(path, "w") as handle:
            json.dump(items, handle, ensure_ascii=False)
        return path

    def test_clear_answers_are_saved_on_disk_without_langfuse(self):
        code = trace.verdict(None, SMALL, self.answers([{"вопрос": "Q1", "ответ": "Да."}, {"вопрос": "Q2", "ответ": "нет"},
                                                        {"вопрос": "Q3", "ответ": "не видно"}]), "прогон")
        self.assertEqual(code, 0)
        with open(os.path.join(trace.HOME, "verdicts", "прогон-small.js.json")) as handle:
            saved = json.load(handle)
        self.assertEqual(saved["замечаний"], 1)
        self.assertEqual(len(saved["ответы"]), 3)

    def test_unclear_answer_fails_and_is_named(self):
        code = trace.verdict(None, SMALL, self.answers([{"вопрос": "Q1", "ответ": "может быть"}]), "прогон")
        self.assertEqual(code, 1)
        self.assertTrue(any("«Q1»" in n for n in trace.NOTES))

    def test_empty_answers_are_an_error(self):
        for bad in ([], {"ответ": "да"}):
            with self.assertRaises(ValueError):
                trace.verdict(None, SMALL, self.answers(bad), "прогон")


class SettingsTest(Base):
    def put(self, name, text, age_days=0):
        path = os.path.join(trace.HOME, name)
        os.makedirs(trace.HOME, exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        if age_days:
            old = datetime.datetime.now().timestamp() - age_days * 86400
            os.utime(path, (old, old))
        return path

    def test_no_settings_file_means_no_mirror(self):
        self.assertIsNone(trace.config())
        self.assertEqual(trace.NOTES, [])

    def test_incomplete_settings_are_named_not_silent(self):
        self.put("langfuse.env", "LANGFUSE_BASE_URL=http://localhost:1\nLANGFUSE_PUBLIC_KEY=pk\n")
        self.assertIsNone(trace.config())
        self.assertIn("LANGFUSE_SECRET_KEY", trace.NOTES[0])
        self.assertNotIn("LANGFUSE_PUBLIC_KEY", trace.NOTES[0])

    def test_settings_with_export_quotes_and_comments(self):
        self.put("langfuse.env", "# заметка\nexport LANGFUSE_BASE_URL='http://localhost:1/'\n"
                                 "LANGFUSE_PUBLIC_KEY = \"pk\"\nстрока без равенства\nLANGFUSE_SECRET_KEY=s=k\n#LANGFUSE_SECRET_KEY=x\n")
        cfg = trace.config()
        self.assertEqual(cfg["url"], "http://localhost:1")
        self.assertEqual(cfg["auth"], "Basic cGs6cz1r")  # base64 от «pk:s=k»

    def test_prices_without_mirror_come_from_cache_then_snapshot(self):
        self.assertIn("claude-opus-5-5", trace.prices(None))  # кэша нет — снимок из оболочки
        self.put("prices.json", json.dumps({"m": {"input": 1}}))
        self.assertEqual(trace.prices(None), {"m": {"input": 1}})
        self.put("prices.json", json.dumps({"models": {"old": {"input": 2}}}), age_days=3)
        self.assertEqual(trace.prices(None), {"old": {"input": 2}})  # старый кэш лучше пустой таблицы

    def test_prices_from_mirror_are_cached_only_whole(self):
        """Регрессия c55f88e (запись кэша переписана): полная таблица из Langfuse запоминается на диске,
        обрезанная — нет. Подменена только сеть (правило 10)."""
        def model(name, price):
            return {"modelName": name, "prices": {"input": {"price": price}, "output": {"price": price * 5}}}
        pages = {1: {"data": [model("a", 1.0)], "meta": {"totalPages": 2}},
                 2: {"data": [model("b", 2.0)], "meta": {"totalPages": 2}}}
        saved = trace.call
        self.addCleanup(setattr, trace, "call", saved)
        trace.call = lambda cfg, method, path: pages.get(int(path.rsplit("page=", 1)[1]))
        cache = os.path.join(trace.HOME, "prices.json")
        whole = {"a": {"input": 1.0, "output": 5.0, "input_cache_read": 0, "input_cache_creation": 0},
                 "b": {"input": 2.0, "output": 10.0, "input_cache_read": 0, "input_cache_creation": 0}}
        self.assertEqual(trace.prices({"url": "x"}), whole)
        with open(cache) as handle:
            self.assertEqual(json.load(handle), whole, "полная таблица не запомнена")
        os.remove(cache)
        del pages[2]  # вторая страница не пришла — таблица обрезана
        trace.prices({"url": "x"})
        self.assertFalse(os.path.exists(cache), "обрезанная таблица запомнена на сутки")

    def test_load_without_mirror_counts_and_names_the_project(self):
        numbers = trace.load_file(None, WITH_SUB, "прогон", etalon_prices(), quiet=True)
        self.assertEqual(numbers["не доставлено"], 0)
        self.assertEqual(numbers["проект"], "")

class TasksFileTest(Base):
    def test_file_without_tasks_list_is_refused_without_traceback(self):
        """`{}` и `[1]` падали с Traceback. Отдельный процесс с пустым HOME: ключей нет, сеть не нужна."""
        for name, text in (("empty.json", "{}"), ("list.json", "[1]")):
            with self.subTest(text):
                path = os.path.join(self.base, name)
                with open(path, "w") as handle:
                    handle.write(text)
                done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "trace.py"), "tasks", path],
                                      env={**os.environ, "HOME": self.home}, capture_output=True,
                                      encoding="utf-8", timeout=60)
                out = done.stdout + done.stderr
                self.assertEqual(done.returncode, 1, out)
                self.assertNotIn("Traceback", out)
                self.assertIn(f"Не сделано: {path}: нужен объект со списком tasks", out)


if __name__ == "__main__":
    unittest.main()
