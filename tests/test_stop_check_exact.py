"""stop_check.py: точные ответы и края разбора хода — по выжившим мутантам замера 18.12 (71 %, 163 из 229 @a889289).

Тесты test_stop_check смотрят решение («вернул / не вернул»). Выжили: пропуски строк разбора (continue), ранние
выходы (return), окно последних 400 строк, предел краткости из окружения, метка хода и полный текст ответа.
Поведение хука не меняется — только закрепляется.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_turn_hooks import ROOT, STOP, Stand  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
import stop_check  # noqa: E402

ROLE = "PROVODNIK" + "_ROLE"
BRIEF = "PROVODNIK" + "_BRIEF"


def user(text, **extra):
    return dict({"type": "user", "message": {"role": "user", "content": text}}, **extra)


def agent(*parts, ident="m1"):
    return {"type": "assistant", "message": {"id": ident, "content": list(parts)}}


def text(value):
    return {"type": "text", "text": value}


def tool(name="Bash", data=None):
    return {"type": "tool_use", "name": name, "input": data if data is not None else {"command": "ls"}}


class Transcript(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "t.jsonl")
        clean = {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK" + "_")}
        patch = mock.patch.dict(os.environ, clean, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, *rows):
        with open(self.path, "w") as handle:
            handle.write("".join((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n" for r in rows))
        return self.path


class FinalTextTests(Transcript):
    def test_missing_file(self):
        self.assertEqual(stop_check.final_text(os.path.join(self.tmp.name, "нет.jsonl")), ("", None))
        self.assertEqual(stop_check.last_turn(os.path.join(self.tmp.name, "нет.jsonl")), ("", [], []))

    def test_broken_and_foreign_lines_are_skipped_not_fatal(self):
        path = self.write(user("сделай"), "{битая", "[1, 2]", '"строка"',
                          agent("не часть", text("итог раз"), {"type": "text", "text": "   "}, text("итог два")))
        self.assertEqual(stop_check.final_text(path), ("итог раз\nитог два", None))
        self.assertEqual(stop_check.last_turn(path), ("", ["итог раз", "   ", "итог два"], []))

    def test_tool_call_resets_and_new_message_replaces(self):
        path = self.write(user("сделай", turnOrigin="peer"), agent(text("до вызова"), tool(), text("после")),
                          agent(text("переписанный итог"), ident="m2"))
        self.assertEqual(stop_check.final_text(path), ("переписанный итог", "peer"))

    def test_meta_without_origin_is_not_a_new_turn(self):
        path = self.write(user("сделай", turnOrigin="sdk"), agent(text("итог")),
                          user("отклик хука", isMeta=True))
        self.assertEqual(stop_check.final_text(path), ("итог", "sdk"))
        path = self.write(user("сделай"), agent(text("старый")), user("от сессии", isMeta=True, turnOrigin="peer"),
                          agent(text("новый"), ident="m2"))
        self.assertEqual(stop_check.final_text(path), ("новый", "peer"))

    def test_tool_result_is_not_a_human_turn(self):
        result = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}
        listed = {"type": "user", "message": {"content": ["строка", {"type": "text", "text": "вопрос"}]}}
        path = self.write(user("сделай", turnOrigin="peer"), agent(text("раз")), result, agent(text("два"), ident="m2"))
        self.assertEqual(stop_check.final_text(path), ("два", "peer"))
        path = self.write(user("сделай", turnOrigin="peer"), agent(text("раз")), listed)
        self.assertEqual(stop_check.final_text(path), ("", None))

    def test_window_is_the_last_400_lines(self):
        for gap, origin in ((398, "peer"), (399, None)):
            with self.subTest(gap=gap):
                rows = [user("сделай", turnOrigin="peer")] + ["{}"] * gap + [agent(text("итог"))]
                self.assertEqual(stop_check.final_text(self.write(*rows)), ("итог", origin))
                mark = stop_check.last_turn(self.write(*([user("x", uuid="u1")] + ["{}"] * gap + [agent(text("y"))])))[0]
                self.assertEqual(mark, "u1" if origin else "")


class LastTurnTests(Transcript):
    def test_mark_tools_and_texts(self):
        path = self.write(user("старое", uuid="u0"), agent(text("старый ответ")),
                          user("новое", timestamp="2026-12-18T10:00:00Z"),
                          agent("мусор", text("раз"), tool("Agent", {"subagent_type": "scout"}), tool("Bash", {})))
        self.assertEqual(stop_check.last_turn(path), ("2026-12-18T10:00:00Z", ["раз"],
                                                      ['{"subagent_type": "scout"}', "{}"]))
        path = self.write(user("новое", uuid="u5", timestamp="t"), agent(text("x")))
        self.assertEqual(stop_check.last_turn(path)[0], "u5")

    def test_fork_reads_the_last_three_texts_only(self):
        advice = "Советую перейти на другую платформу."
        path = self.write(user("как быть?", uuid="u1"), agent(text(advice), text("а"), text("б"), text("в")))
        self.assertEqual(stop_check.fork_without_scout(path), ("", "u1"))
        path = self.write(user("как быть?", uuid="u1"), agent(text("а"), text("б"), text(advice)))
        reason, mark = stop_check.fork_without_scout(path)
        self.assertEqual(mark, "u1")
        self.assertEqual(reason, (
            "в ответе развилка с «советую» про платформу, сервис или готовое решение, а разведчика в этом ходе "
            "не было. Выбор основы по памяти — главный источник «шкафов» (закон 4). Запусти разведку: python3 "
            + os.path.join(ROOT, "scripts", "sign.py") + " run <проект> scout --task «работа, масштаб, бюджет, "
            "платформа, жёсткие условия человека»; и дай человеку выбор по карточке. Если развилка не про "
            "выбор основы — скажи одной строкой, почему разведка не нужна."))

    def test_scout_or_decision_card_in_the_turn_silences_the_fork(self):
        advice = "Советую перейти на другую платформу."
        for data in ({"subagent_type": "provodnik:scout"}, {"file_path": "route/decisions/0001.md"}):
            with self.subTest(data):
                path = self.write(user("как быть?", uuid="u1"), agent(tool("Agent", data), text(advice)))
                self.assertEqual(stop_check.fork_without_scout(path), ("", "u1"))

    def test_advice_to_continue_is_not_a_fork(self):
        self.assertFalse(stop_check.advice_about_basis("Советую продолжить: платформа та же."))
        self.assertFalse(stop_check.advice_about_basis("Начать советую с платформы."))
        self.assertTrue(stop_check.advice_about_basis("Советую продолжить, а потом советую другую платформу."))
        self.assertTrue(stop_check.advice_about_basis("Советую " + "x" * 30 + " продолжить на другой платформе."))
        self.assertFalse(stop_check.advice_about_basis("Советую выспаться."))


class BriefLimitTests(Transcript):
    def test_limit_from_the_environment(self):
        self.assertEqual(stop_check.brief_limit(), 150)
        for value, limit in (("40", 40), ("0", 0), ("abc", 150), ("", 150)):
            with self.subTest(value), mock.patch.dict(os.environ, {BRIEF: value}):
                self.assertEqual(stop_check.brief_limit(), limit)

    def test_too_long_edges(self):
        path = self.write(user("сделай"), agent(text("я" * 150)))
        self.assertEqual(stop_check.too_long(path), "")
        path = self.write(user("сделай"), agent(text("я" * 151)))
        self.assertEqual(stop_check.too_long(path), (
            "итог хода — 151 знаков при пределе 150. Человек читает только итог: перепиши его "
            "одним абзацем не длиннее 150 знаков — что сделано, итог, что дальше; без пересказа и воды. "
            "Если без длинного текста нельзя продолжать — начни итог со слова «ВНИМАНИЕ» и скажи, почему."))
        with mock.patch.dict(os.environ, {BRIEF: "0"}):
            self.assertEqual(stop_check.too_long(path), "")
        with mock.patch.dict(os.environ, {ROLE: "приёмщик"}):
            self.assertEqual(stop_check.too_long(path), "")
        for origin in ("sdk", "peer"):
            with self.subTest(origin):
                self.assertEqual(stop_check.too_long(self.write(user("x", turnOrigin=origin),
                                                                agent(text("я" * 151)))), "")
        self.assertEqual(stop_check.too_long(self.write(user("x"), agent(text("— ВНИМАНИЕ: " + "я" * 200)))), "")
        self.assertNotEqual(stop_check.too_long(self.write(user("x"), agent(text("я" * 200 + " ВНИМАНИЕ")))), "")


class StopAnswerTests(Stand):
    """Полный ответ хука в проекте: текст краткости и законов, файл состояния «один раз»."""

    def answer(self, **kw):
        return self.run_hook(STOP, self.stop_event(**kw))

    def test_brief_only_answer_is_exact(self):
        self.say_user("сделай")
        self.say_agent("я" * 151)
        out = json.loads(self.answer(cwd=self.elsewhere))
        self.assertEqual(out, {"decision": "block", "reason": "Краткость: " + stop_check.too_long(self.transcript())})

    def test_laws_answer_and_state_file(self):
        self.put("ROUTE.md", "# Тестовый проект\n\n**Бюджет:** $10\n")  # без масштаба — закон нарушен
        self.say_user("сделай")
        self.say_agent("я" * 151)
        out = json.loads(self.answer())
        reason = out["reason"]
        self.assertEqual(set(out), {"decision", "reason"})
        self.assertTrue(reason.startswith("Проверка Проводника нашла нарушения его законов:\n- "), reason[:80])
        self.assertTrue(reason.endswith(
            "\n- " + stop_check.too_long(self.transcript()) + "\nИсправь то, что можно исправить сейчас. Чего "
            "исправить нельзя или что сделано по слову пользователя — скажи ему одной строкой и запиши в разбор. "
            "Это напоминание приходит один раз."), reason[-300:])
        problems = reason.split(":\n- ", 1)[1].split("\nИсправь")[0].split("\n- ")[:-1]
        with open(os.path.join(self.p, ".claude", "provodnik-state.json")) as handle:
            state = json.load(handle)
        self.assertEqual(state, {"reported": hashlib.sha256("\n".join(sorted(problems)).encode()).hexdigest()[:16],
                                 "fork": ""})
        again = json.loads(self.answer())  # законы — один раз; краткость — каждый ход
        self.assertEqual(again, {"decision": "block", "reason": "Краткость: " + stop_check.too_long(self.transcript())})

    def test_active_stop_and_role_are_silent(self):
        self.put("ROUTE.md", "# Тестовый проект\n\n**Бюджет:** $10\n")
        self.say_user("сделай")
        self.say_agent("я" * 151)
        self.assertEqual(self.answer(active=True), "")
        with mock.patch.dict(os.environ, {ROLE: "приёмщик"}):
            self.assertEqual(self.answer(), "")


if __name__ == "__main__":
    unittest.main()
