"""Хуки хода Проводника как чёрный ящик: stop_check, trace_hook, session_start и журнал сбоев.

Правило 4 из docs/TESTING.md: хук получает настоящий JSON на stdin отдельным процессом, как его
зовёт Claude Code; тест смотрит код выхода и форму ответа. На каждое правило — сработать, граница,
не сработать. Правило 6: текст напоминаний не проверяется, кроме формы, которую читает Claude Code.

Форма ответа сверена с https://code.claude.com/docs/en/hooks (12.12.2026):
- Stop: один JSON-объект на stdout, `{"decision": "block", "reason": "…"}`; reason обязателен при block;
  на входе `stop_hook_active` — true, когда Claude уже продолжает из-за Stop-хука.
- SessionStart: `{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "…"}}`.

HOME подменён: журнал сбоев, цены, состояние порога и Langfuse живут во временной папке.
Сеть не трогается: Langfuse в тестах не настроен, цены лежат файлом в подменённом HOME.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, "scripts", "hooks")
STOP = os.path.join(HOOKS, "stop_check.py")
TRACE = os.path.join(HOOKS, "trace_hook.py")
START = os.path.join(HOOKS, "session_start.py")
GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
CLEAN_ROUTE = "# Тестовый проект\n\n**Масштаб:** один человек\n**Бюджет:** $10\n"
NO_SCALE = "# Тестовый проект\n\n**Бюджет:** $10\n"
MODEL = "test-model"   # цена в подменённом HOME: $1 за токен вывода — цена разговора равна числу токенов


class Stand(unittest.TestCase):
    """Проект с ROUTE.md в git, соседняя папка без маршрута, свой HOME."""

    def setUp(self):
        # роль и предел краткости машины (тесты, запущенные строителем или приёмщиком ночи) не меняют исход:
        # хуки под ролью молчат. Тест, которому роль нужна, ставит её сам в os.environ после setUp.
        for name in [n for n in os.environ if n.startswith("PROVODNIK_")]:
            saved = os.environ.pop(name)
            self.addCleanup(os.environ.__setitem__, name, saved)
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        self.state = os.path.join(self.home, ".claude", "provodnik")
        self.p = os.path.join(base, "proj")
        self.elsewhere = os.path.join(base, "elsewhere")
        os.makedirs(self.state)
        os.makedirs(self.p)
        os.makedirs(self.elsewhere)
        with open(os.path.join(self.state, "prices.json"), "w") as handle:
            json.dump({MODEL: {"input": 0, "output": 1.0, "input_cache_read": 0, "input_cache_creation": 0}}, handle)
        self.put("ROUTE.md", CLEAN_ROUTE)
        self.put("README.md", "проект\n")
        self.git("init", "-q", "-b", "main")
        self.commit("Начало проекта")
        self.rows = []

    def tearDown(self):
        self.tmp.cleanup()

    # --- стенд
    def put(self, rel, text, base=None):
        path = os.path.join(base or self.p, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        return path

    def git(self, *args):
        subprocess.run(GIT + ["-C", self.p, *args], check=True, capture_output=True)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def journal(self):
        try:
            with open(os.path.join(self.state, "hook-errors.log")) as handle:
                return handle.read()
        except OSError:
            return ""

    def run_hook(self, hook, event=None, raw=None, cwd=None):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PLUGIN_ROOT"}
        env["HOME"] = self.home
        stdin = raw if raw is not None else json.dumps(event)
        out = subprocess.run([sys.executable, hook], input=stdin, capture_output=True, text=True,
                             env=env, timeout=30, cwd=cwd or self.elsewhere)
        self.assertEqual(out.returncode, 0, f"хук {os.path.basename(hook)} упал с кодом {out.returncode}: {out.stderr}")
        return out.stdout

    def stop(self, hook, event):
        """Ответ Stop-хука: None — даёт закончить; иначе reason. Форма проверяется по документации."""
        out = self.run_hook(hook, event).strip()
        if not out:
            return None
        answer = json.loads(out)   # весь stdout — один JSON-объект, иначе Claude Code его не применит
        self.assertIsInstance(answer, dict, f"ответ не объект: {out[:200]}")
        self.assertEqual(answer.get("decision"), "block", f"неверная форма ответа Stop-хука: {out[:200]}")
        self.assertIsInstance(answer.get("reason"), str)
        self.assertTrue(answer["reason"].strip(), "при block reason обязателен")
        return answer["reason"]

    # --- запись разговора в виде, который пишет Claude Code
    def say_user(self, text, cwd=None):
        n = len(self.rows)
        self.rows.append({"type": "user", "uuid": f"u{n}", "parentUuid": None, "sessionId": "s1",
                          "timestamp": f"2026-12-01T10:{n // 60:02d}:{n % 60:02d}Z", "cwd": cwd or self.p,
                          "message": {"role": "user", "content": text}})

    def say_agent(self, text="", tools=(), tokens=0, cwd=None):
        n = len(self.rows)
        content = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "tool_use", "id": f"t{n}_{i}", "name": name, "input": data} for i, (name, data) in enumerate(tools)]
        self.rows.append({"type": "assistant", "uuid": f"a{n}", "parentUuid": f"u{n - 1}", "sessionId": "s1",
                          "timestamp": f"2026-12-01T10:{n // 60:02d}:{n % 60:02d}Z", "cwd": cwd or self.p,
                          "message": {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": MODEL,
                                      "content": content, "stop_reason": "end_turn",
                                      "usage": {"input_tokens": 0, "output_tokens": tokens,
                                                "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}})

    def transcript(self):
        path = os.path.join(self.home, "s1.jsonl")
        with open(path, "w") as handle:
            handle.write("".join((row if isinstance(row, str) else json.dumps(row, ensure_ascii=False)) + "\n"
                                 for row in self.rows))
        return path

    def stop_event(self, cwd=None, active=False):
        return {"session_id": "s1", "transcript_path": self.transcript(), "cwd": cwd or self.p,
                "permission_mode": "default", "hook_event_name": "Stop", "stop_hook_active": active}


class StopCheckTests(Stand):
    """Измеримые законы в конце хода: нарушение — block с перечнем, один раз на набор."""

    def check(self, **kw):
        if not self.rows:
            self.say_user("сделай шаг")
            self.say_agent("Готово.")
        return self.stop(STOP, self.stop_event(**kw))

    def test_missing_scale_blocks_with_reason(self):
        self.put("ROUTE.md", NO_SCALE)
        self.assertIn("масштаб", self.check())

    def test_clean_project_lets_claude_stop(self):
        self.assertIsNone(self.check())

    def test_outside_route_folder_is_silent(self):
        self.put("ROUTE.md", NO_SCALE)   # нарушение есть, но разговор идёт в другой папке
        self.assertIsNone(self.check(cwd=self.elsewhere))

    def test_same_violations_are_named_once(self):
        self.put("ROUTE.md", NO_SCALE)
        self.assertIsNotNone(self.check())
        self.assertIsNone(self.check())

    def test_new_set_of_violations_is_named_again(self):
        self.put("ROUTE.md", NO_SCALE)
        self.assertIsNotNone(self.check())
        self.put("ROUTE.md", "# Тестовый проект\n")
        reason = self.check()
        self.assertIsNotNone(reason)
        self.assertIn("бюджет", reason)

    def test_never_blocks_twice_inside_one_turn(self):
        self.put("ROUTE.md", NO_SCALE)
        self.assertIsNone(self.check(active=True))

    def test_draft_name_in_last_commit_blocks(self):
        self.put("a.txt", "x\n")
        self.commit("wip")
        self.assertIn("закон 8", self.check())

    def test_draft_name_in_older_commit_is_not_named(self):
        self.put("a.txt", "x\n")
        self.commit("wip")
        self.put("b.txt", "y\n")
        self.commit("Добавлен второй файл")
        self.assertIsNone(self.check())

    def test_touched_nested_route_is_checked_with_its_folder(self):
        self.put("mods/x/ROUTE.md", NO_SCALE)
        self.put("mods/x/a.txt", "1\n")
        self.commit("Вложенный проект")
        self.put("c.txt", "z\n")
        self.commit("Другой файл")
        self.put("mods/x/a.txt", "2\n")   # правка в рабочей папке: git status даёт « M mods/x/a.txt»
        self.assertIn("[mods/x]", self.check() or "")

    def test_nested_route_in_last_commit_is_checked(self):
        self.put("mods/x/ROUTE.md", NO_SCALE)
        self.commit("Вложенный проект")
        self.assertIn("[mods/x]", self.check())

    def test_new_uncommitted_nested_route_is_checked(self):
        """Новый вложенный проект ещё не в гите: git status сворачивает его в «?? mods/»."""
        self.put("mods/x/ROUTE.md", NO_SCALE)
        self.assertIn("[mods/x]", self.check() or "")

    def test_untouched_nested_route_is_not_checked(self):
        self.put("mods/x/ROUTE.md", NO_SCALE)
        self.commit("Вложенный проект")
        self.put("c.txt", "z\n")
        self.commit("Другой файл")
        self.assertIsNone(self.check())

    def test_second_changed_file_in_nested_route_is_checked(self):
        """Вторая строка git status цела: правка в mods/x видна, если она не первая в списке."""
        self.put("mods/x/ROUTE.md", NO_SCALE)
        self.put("mods/x/a.txt", "1\n")
        self.commit("Вложенный проект")
        self.put("c.txt", "z\n")
        self.commit("Другой файл")
        self.put("README.md", "правка\n")
        self.put("mods/x/a.txt", "2\n")
        self.assertIn("[mods/x]", self.check() or "")

    def test_deep_file_finds_its_nested_route(self):
        self.put("mods/x/ROUTE.md", NO_SCALE)
        self.commit("Вложенный проект")
        self.put("mods/x/src/deep/a.txt", "1\n")
        self.commit("Файл глубоко во вложенном проекте")
        self.assertIn("[mods/x]", self.check() or "")

    def test_conversation_route_is_checked_when_only_nested_files_changed(self):
        self.put("ROUTE.md", NO_SCALE)
        self.put("mods/x/ROUTE.md", CLEAN_ROUTE)
        self.commit("Два маршрута")
        self.put("mods/x/a.txt", "1\n")
        self.commit("Правка во вложенном")
        reason = self.check() or ""
        self.assertIn("масштаб", reason)
        self.assertNotIn("[mods/x]", reason)

    def test_conversation_in_subfolder_of_repo_sees_its_nested_route(self):
        """Пути git status и git log — от корня репозитория, а не от папки разговора."""
        self.put("app/ROUTE.md", CLEAN_ROUTE)
        self.commit("Проект app")
        self.put("app/mods/x/ROUTE.md", NO_SCALE)
        self.commit("Вложенный в app")
        self.assertIn("[mods/x]", self.check(cwd=os.path.join(self.p, "app")) or "")

    def test_repo_root_without_route_checks_touched_nested(self):
        os.remove(os.path.join(self.p, "ROUTE.md"))
        self.put("mods/x/ROUTE.md", NO_SCALE)
        self.put("README.md", "файл вне всех маршрутов\n")
        self.commit("Корень без маршрута, вложенный проект")
        self.assertIn("[mods/x]", self.check() or "")

    def test_sibling_folder_with_same_prefix_is_not_this_project(self):
        """Правило 3: папка `proj-tests` не считается за `proj`. Разговор в <repo>/app, правка в <repo>/app-tests."""
        self.put("app/ROUTE.md", CLEAN_ROUTE)
        self.commit("Проект app")
        self.put("app-tests/ROUTE.md", NO_SCALE)
        self.assertIsNone(self.check(cwd=os.path.join(self.p, "app")))

    # --- развилка «советую» без разведчика
    def test_advice_about_platform_without_scout_blocks(self):
        self.say_user("на чём хранить данные?")
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        self.assertIn("scout", self.check())

    def test_advice_with_scout_in_same_turn_is_silent(self):
        self.say_user("на чём хранить данные?")
        self.say_agent("", tools=[("Bash", {"command": "python3 sign.py run proj scout --task база"})])
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        self.assertIsNone(self.check())

    def test_tool_result_does_not_start_a_new_turn(self):
        """Ответ инструмента Claude Code пишет строкой type=user со списком tool_result — это не новый ход."""
        self.say_user("на чём хранить данные?")
        self.say_agent("", tools=[("Bash", {"command": "python3 sign.py run proj scout --task база"})])
        self.rows.append({"type": "user", "uuid": "r1", "timestamp": "2026-12-01T11:00:00Z", "cwd": self.p,
                          "message": {"role": "user", "content": [
                              {"type": "tool_result", "tool_use_id": "t1_0", "content": "карточка готова"}]}})
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        self.assertIsNone(self.check())

    def test_prompt_as_list_of_text_starts_a_new_turn(self):
        self.say_user("на чём хранить данные?")
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        self.rows.append({"type": "user", "uuid": "p2", "timestamp": "2026-12-01T11:00:00Z", "cwd": self.p,
                          "message": {"role": "user", "content": [{"type": "text", "text": "сделай шаг 2"}]}})
        self.say_agent("Готово.")
        self.assertIsNone(self.check())

    def test_second_advice_after_not_a_fork_is_still_seen(self):
        self.say_user("что дальше?")
        self.say_agent("Советую продолжить в новом разговоре. А для хранения данных советую сервис Supabase.")
        self.assertIsNotNone(self.check())

    def test_broken_line_in_transcript_does_not_hide_the_fork(self):
        self.say_user("на чём хранить данные?")
        self.rows.append("{оборванная строка")
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        self.assertIsNotNone(self.check())

    def test_advice_older_than_last_three_answers_is_not_named(self):
        self.say_user("на чём хранить данные?")
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        for n in range(3):
            self.say_agent(f"Делаю часть {n}.")
        self.assertIsNone(self.check())

    def test_missing_transcript_still_names_violations(self):
        self.put("ROUTE.md", NO_SCALE)
        event = self.stop_event()
        event["transcript_path"] = os.path.join(self.home, "нет.jsonl")
        self.assertIn("масштаб", self.stop(STOP, event))

    def test_advice_to_continue_in_new_chat_is_not_a_fork(self):
        self.say_user("что дальше?")
        self.say_agent("Советую продолжить в новом разговоре: сервис уже работает.")
        self.assertIsNone(self.check())

    def test_advice_not_about_basis_is_silent(self):
        self.say_user("что дальше?")
        self.say_agent("Советую сначала перечитать требования.")
        self.assertIsNone(self.check())

    def test_advice_in_earlier_turn_is_not_named(self):
        self.say_user("на чём хранить данные?")
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        self.say_user("хорошо, сделай шаг 2")
        self.say_agent("Готово.")
        self.assertIsNone(self.check())

    def test_fork_is_named_once_per_turn_and_again_in_next_turn(self):
        self.say_user("на чём хранить данные?")
        self.say_agent("Советую взять сервис Supabase вместо своей базы.")
        self.assertIsNotNone(self.check())
        self.assertIsNone(self.check())
        self.say_user("а для очереди?")
        self.say_agent("Советую сервис RabbitMQ.")
        self.assertIsNotNone(self.check())

    def test_fork_outside_route_folder_is_silent(self):
        self.say_user("на чём хранить данные?", cwd=self.elsewhere)
        self.say_agent("Советую взять сервис Supabase вместо своей базы.", cwd=self.elsewhere)
        self.assertIsNone(self.check(cwd=self.elsewhere))

    # --- сбой не молчит
    def test_broken_stdin_exits_quietly(self):
        self.assertEqual(self.run_hook(STOP, raw="не json").strip(), "")

    def test_crash_is_written_to_journal(self):
        self.assertEqual(self.run_hook(STOP, raw="[]").strip(), "")
        self.assertIn("stop_check: AttributeError", self.journal())

    def test_journal_line_names_the_place_of_the_crash(self):
        """После « @ » — место падения (строка кода или файла), а не пусто и не строка из «^^^»."""
        self.run_hook(STOP, raw="[]")
        line = self.journal().strip()
        self.assertIn("stop_check: AttributeError", line)
        place = line.split(" @ ", 1)[1] if " @ " in line else ""
        self.assertRegex(place, r"[A-Za-z]", f"место сбоя не записано: {line!r}")


class BriefTests(Stand):
    """Краткость итога: текст после последнего вызова инструмента — не длиннее предела, в любой папке."""

    def setUp(self):
        super().setUp()  # PROVODNIK_* машины сняты в Stand.setUp

    def brief(self, final, before="", env=None, active=False):
        self.say_user("сделай")
        if before:
            self.say_agent(before, tools=[("Bash", {"command": "ls"})])
        self.say_agent(final)
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ.update(env or {})
        return self.stop(STOP, self.stop_event(cwd=self.elsewhere, active=active))

    def test_border_is_150_characters(self):
        self.assertIsNone(self.brief("я" * 150))
        self.rows.clear()
        reason = self.brief("я" * 151)
        self.assertIn("151 знаков при пределе 150", reason or "")

    def test_only_text_after_the_last_tool_call_counts(self):
        self.assertIsNone(self.brief("Готово: тесты зелёные.", before="длинный рассказ о работе " * 20))

    def test_attention_lets_a_long_answer_through(self):
        self.assertIsNone(self.brief("ВНИМАНИЕ: без этого нельзя продолжать. " + "я" * 300))
        self.rows.clear()
        self.assertIsNotNone(self.brief("Длинно. " + "я" * 300 + " ВНИМАНИЕ в конце не в счёт"))

    def test_limit_is_a_switch(self):
        self.assertIsNone(self.brief("я" * 300, env={"PROVODNIK_BRIEF": "0"}))
        self.rows.clear()
        self.assertIn("при пределе 400", self.brief("я" * 401, env={"PROVODNIK_BRIEF": "400"}) or "")

    def test_only_answers_to_a_human_are_measured(self):
        """Ход от claude -p (turnOrigin sdk) или другой сессии (peer) читает программа; человеку — краткость."""
        for origin, blocked in (("sdk", False), ("peer", False), ("human", True), ("task_notification", True)):
            with self.subTest(origin=origin):
                self.rows.clear()
                self.say_user("сделай")
                self.rows[-1]["turnOrigin"] = origin
                self.say_agent("я" * 300)
                reason = self.stop(STOP, self.stop_event(cwd=self.elsewhere))
                self.assertEqual(reason is not None, blocked, reason)

    def test_skill_text_and_hook_feedback_keep_the_sdk_origin(self):
        """Опыт 2 (13.12): текст скилла (isMeta) сбрасывал turnOrigin «sdk» — краткость резала ответ программе."""
        self.say_user("сделай")
        self.rows[-1]["turnOrigin"] = "sdk"
        self.say_user("Base directory for this skill: …")
        self.rows[-1]["isMeta"] = True
        self.say_agent("я" * 300)
        self.assertIsNone(self.stop(STOP, self.stop_event(cwd=self.elsewhere)))

    def test_message_from_another_session_starts_a_new_turn(self):
        """Ночь 14.12: сообщение сессии — запись isMeta с turnOrigin; итог прошлого хода прибавлялся (85 → 240)."""
        self.say_user("сделай")
        self.say_agent("я" * 124)
        self.say_user("Another Claude session sent a message: …")
        self.rows[-1].update(isMeta=True, turnOrigin="task_notification")
        self.say_agent("ю" * 115)
        self.assertIsNone(self.stop(STOP, self.stop_event(cwd=self.elsewhere)))
        self.say_agent("ю" * 151)
        self.assertIn("151 знаков", self.stop(STOP, self.stop_event(cwd=self.elsewhere)) or "")

    def test_only_the_last_agent_message_counts(self):
        """Ответ, переписанный после отказа хука, не складывается с прежним: считается одно сообщение агента."""
        self.say_user("сделай")
        self.say_agent("я" * 140)
        self.say_user("Stop hook feedback: …")
        self.rows[-1]["isMeta"] = True
        self.say_agent("ю" * 140)
        self.assertIsNone(self.stop(STOP, self.stop_event(cwd=self.elsewhere)))

    def test_role_process_gets_no_law_checks(self):
        """Опыт 3 (13.12): хук в процессе разведчика требовал «До кода» и портил карточку."""
        self.assertIsNone(self.brief("я" * 300, env={"PROVODNIK_ROLE": "scout"}))

    def test_role_process_answer_is_not_cut(self):
        """Найдено пилотом В1: приёмщик (claude -p с ролью) переписывал отчёт в 150 знаков и терял часть
        для строителя — приёмка не сохранялась."""
        self.assertIsNone(self.brief("я" * 300, env={"PROVODNIK_ROLE": "приёмщик"}))

    def test_no_second_block_in_the_same_turn(self):
        self.assertIsNone(self.brief("я" * 300, active=True))

    def test_brief_joins_law_problems_in_a_project(self):
        self.put("ROUTE.md", NO_SCALE)
        self.say_user("сделай")
        self.say_agent("я" * 300)
        reason = self.stop(STOP, self.stop_event())
        self.assertIn("масштаб", reason)
        self.assertIn("при пределе 150", reason)

    def test_record_whose_message_is_not_an_object_does_not_break_the_hook(self):
        self.say_user("сделай")
        self.rows.append({"type": "assistant", "timestamp": "2026-12-01T10:30:00Z", "message": "строка"})
        self.say_agent("я" * 200)
        self.assertIn("200 знаков", self.stop(STOP, self.stop_event()) or "")  # в проекте: разбор хода и законы


class TraceHookTests(Stand):
    """Порог цены разговора по записи разговора; Langfuse без настроек ничего не отправляет."""

    def spend(self, tokens, cwd=None, tools=()):
        if not self.rows:
            self.say_user("сделай шаг", cwd=cwd)
        self.say_agent("Готово.", tools=tools, tokens=tokens, cwd=cwd)

    def trace(self, **kw):
        return self.stop(TRACE, self.stop_event(**kw))

    def test_above_threshold_reminds(self):
        self.spend(25)
        reason = self.trace()
        self.assertIn("$25", reason)
        self.assertIn("$20", reason)

    def test_exactly_at_threshold_reminds(self):
        self.spend(20)
        self.assertIsNotNone(self.trace())

    def test_below_threshold_is_silent(self):
        self.spend(19)
        self.assertIsNone(self.trace())

    def test_no_repeat_until_next_step(self):
        self.spend(25)
        self.assertIsNotNone(self.trace())
        self.spend(10)   # $35 — та же ступень
        self.assertIsNone(self.trace())
        self.spend(5)    # $40 — следующая
        reason = self.trace()
        self.assertIsNotNone(reason)
        self.assertIn("$60", reason)   # когда напомнит снова
        self.assertIn("Бюджет", reason)   # со второй ступени — обновить расход в ROUTE.md

    def test_first_step_does_not_ask_to_update_budget(self):
        self.spend(25)
        self.assertNotIn("Бюджет", self.trace())

    def test_threshold_from_route(self):
        self.put("ROUTE.md", CLEAN_ROUTE + "**Порог цены разговора:** $5\n")
        self.spend(6)
        self.assertIn("$5", self.trace())

    def test_threshold_from_route_not_reached(self):
        self.put("ROUTE.md", CLEAN_ROUTE + "Порог цены разговора: $50\n")
        self.spend(25)
        self.assertIsNone(self.trace())

    def test_threshold_with_comma(self):
        self.put("ROUTE.md", CLEAN_ROUTE + "Порог цены разговора: $2,5\n")
        self.spend(3)
        self.assertIsNotNone(self.trace())

    def test_zero_threshold_turns_reminder_off(self):
        self.put("ROUTE.md", CLEAN_ROUTE + "Порог цены разговора: $0\n")
        self.spend(100)
        self.assertIsNone(self.trace())
        self.assertEqual(self.journal(), "", "нулевой порог уронил хук")

    def test_threshold_of_one_dollar_works(self):
        self.put("ROUTE.md", CLEAN_ROUTE + "Порог цены разговора: $1\n")
        self.spend(2)
        self.assertIsNotNone(self.trace())

    def test_free_conversation_never_reminds(self):
        """Модель без цены даёт $0 — это не повод напоминать даже при пороге меньше доллара."""
        self.put("ROUTE.md", CLEAN_ROUTE + "Порог цены разговора: $0.5\n")
        self.spend(0)
        self.assertIsNone(self.trace())

    def test_transcript_not_named_jsonl_is_ignored(self):
        self.spend(100)
        path = self.transcript()
        other = path[:-6] + ".txt"
        os.rename(path, other)
        self.assertEqual(self.run_hook(TRACE, {"transcript_path": other, "cwd": self.p}).strip(), "")

    def test_conversation_outside_route_is_silent(self):
        self.spend(100, cwd=self.elsewhere)
        self.assertIsNone(self.trace(cwd=self.elsewhere))

    def test_work_in_project_from_other_folder_counts(self):
        """Разговор открыт вне проекта, но три правки — в папке с ROUTE.md."""
        edits = [("Edit", {"file_path": os.path.join(self.p, f"f{i}.py")}) for i in range(3)]
        self.spend(100, cwd=self.elsewhere, tools=edits)
        self.assertIsNotNone(self.trace(cwd=self.elsewhere))

    def test_two_edits_from_other_folder_are_not_enough(self):
        edits = [("Edit", {"file_path": os.path.join(self.p, f"f{i}.py")}) for i in range(2)]
        self.spend(100, cwd=self.elsewhere, tools=edits)
        self.assertIsNone(self.trace(cwd=self.elsewhere))

    def test_no_reminder_while_continuing_from_stop_hook(self):
        self.spend(25)
        self.assertIsNone(self.trace(active=True))
        self.assertIsNotNone(self.trace())   # ступень не засчитана, напоминание не потеряно

    def test_not_a_transcript_is_silent_and_not_a_crash(self):
        path = os.path.join(self.home, "junk.jsonl")
        with open(path, "w") as handle:
            handle.write('{"type": "summary"}\n')
        self.assertEqual(self.run_hook(TRACE, {"transcript_path": path, "cwd": self.p}).strip(), "")
        self.assertEqual(self.journal(), "")

    def test_no_langfuse_settings_sends_nothing(self):
        self.spend(5)
        self.assertIsNone(self.trace())
        self.assertFalse(os.path.exists(os.path.join(self.state, "trace-send.log")))

    def test_incomplete_langfuse_settings_send_nothing(self):
        with open(os.path.join(self.state, "langfuse.env"), "w") as handle:
            handle.write("LANGFUSE_BASE_URL=http://127.0.0.1:9\nLANGFUSE_PUBLIC_KEY=pk-test\n")
        self.spend(5)
        self.assertIsNone(self.trace())
        self.assertFalse(os.path.exists(os.path.join(self.state, "trace-send.log")))

    def test_crash_is_written_to_journal(self):
        self.assertEqual(self.run_hook(TRACE, raw="[]").strip(), "")
        self.assertIn("trace_hook: AttributeError", self.journal())

    def test_first_reminder_on_fresh_install(self):
        """Папки ~/.claude/provodnik ещё нет: цены — из снимка etalon/prices.json, состояние порога создаётся."""
        shutil.rmtree(self.state)
        self.say_user("сделай шаг")
        self.say_agent("Готово.", tokens=0)
        self.rows[-1]["message"]["model"] = "claude-opus-4-6"
        self.rows[-1]["message"]["usage"]["output_tokens"] = 50_000_000   # заведомо дороже $20 по любой цене
        self.assertIsNotNone(self.trace())
        self.assertTrue(os.path.exists(os.path.join(self.state, "trace-state.json")))


class SessionStartTests(Stand):
    """Что хук начала сессии сообщает Claude; форма ответа — та, что принимает Claude Code."""

    def context(self, cwd=None, raw=None):
        event = {"session_id": "s1", "transcript_path": "", "cwd": cwd or self.p,
                 "hook_event_name": "SessionStart", "source": "startup"}
        out = self.run_hook(START, event, raw=raw)
        answer = json.loads(out)
        self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], "SessionStart")
        text = answer["hookSpecificOutput"]["additionalContext"]
        self.assertIsInstance(text, str)
        return text

    def test_project_route_is_reported(self):
        self.put("ROUTE.md", CLEAN_ROUTE.replace("# Тестовый проект", "# Тестовый проект\n\nРежим: **Продукт**")
                 + "\n| № | Шаг | Кто | Проверка | Статус |\n|---|---|---|---|---|\n"
                   "| 1 | Каркас | агент | ревью | готово |\n| 2 | Сборка | агент | аудит+приёмка | в работе |\n")
        text = self.context()
        self.assertIn("Тестовый проект", text)
        self.assertIn("Продукт", text)
        self.assertIn("2. Сборка — в работе", text)

    def test_budget_and_brigade_are_reported(self):
        self.put("ROUTE.md", CLEAN_ROUTE + "\n## Бригада\n| Кто | Зачем |\n|---|---|\n| scout | разведка |\n")
        text = self.context()
        self.assertIn("Бюджет: $10", text)
        self.assertIn("нанято со склада: 1", text)

    def test_violations_are_named(self):
        self.put("ROUTE.md", NO_SCALE)
        self.assertIn("масштаб", self.context())

    def test_clean_project_has_no_violations_line(self):
        self.assertNotIn("Нарушения", self.context())

    def test_old_draft_commit_is_not_named(self):
        self.put("a.txt", "x\n")
        self.commit("wip")
        self.put("b.txt", "y\n")
        self.commit("Добавлен второй файл")
        self.assertNotIn("Нарушения", self.context())

    def test_outside_project_no_route_and_no_offer(self):
        text = self.context(cwd=self.elsewhere)
        self.assertIn("Проводник", text)
        self.assertNotIn("идёт работа по маршруту", text)
        self.assertNotIn("Оживление", text)

    def test_code_without_route_gets_revival_offer(self):
        self.put("requirements.txt", "requests\n", base=self.elsewhere)
        text = self.context(cwd=self.elsewhere)
        self.assertIn("Оживление", text)
        self.assertNotIn("идёт работа по маршруту", text)

    def test_missing_folder_gets_no_offer(self):
        self.assertNotIn("Оживление", self.context(cwd=os.path.join(self.elsewhere, "нет")))

    def test_folder_without_route_is_not_remembered(self):
        self.put("requirements.txt", "requests\n", base=self.elsewhere)
        self.context(cwd=self.elsewhere)
        try:
            with open(os.path.join(self.state, "projects.json")) as handle:
                known = json.load(handle)
        except OSError:
            known = []
        self.assertNotIn(self.elsewhere, known)

    def test_waiting_for_user_is_reported_and_project_remembered(self):
        self.put("ROUTE.md", CLEAN_ROUTE + "\n## Понадобится от тебя\n- [ ] ключ API\n- [x] домен\n")
        self.assertIn("Ждёт слова пользователя: 1", self.context())
        with open(os.path.join(self.state, "projects.json")) as handle:
            self.assertIn(self.p, json.load(handle))

    def test_nothing_waiting_no_line(self):
        self.assertNotIn("Ждёт слова", self.context())

    def test_broken_stdin_still_answers(self):
        self.assertIn("Проводник", self.context(raw="не json"))


class JournalTests(Stand):
    """Сбой хука за сутки виден в начале следующей сессии, старый — нет."""

    def write_journal(self, when, root=ROOT):
        with open(os.path.join(self.state, "hook-errors.log"), "w") as handle:
            handle.write(f"{when.isoformat(timespec='seconds')} stop_check: KeyError: 'x' @  [{root}]\n")

    def test_crash_of_another_copy_is_not_reported(self):
        """Опыт 2 (13.12): агентам в worktree пересказывали сбой основной папки."""
        self.write_journal(datetime.datetime.now() - datetime.timedelta(hours=1), root="/другая/копия")
        self.assertNotIn("падали", self.start())

    def start(self):
        return json.loads(self.run_hook(START, {"cwd": self.p, "hook_event_name": "SessionStart"}))[
            "hookSpecificOutput"]["additionalContext"]

    def test_fresh_crash_is_reported(self):
        # «сейчас», а не час назад: файл хука в свежей копии репозитория может быть моложе часа
        self.write_journal(datetime.datetime.now())
        text = self.start()
        self.assertIn("падали 1 раз", text)
        self.assertIn("KeyError", text)

    def test_old_crash_is_not_reported(self):
        self.write_journal(datetime.datetime.now() - datetime.timedelta(hours=25))
        self.assertNotIn("падали", self.start())

    def test_crash_of_hook_fixed_later_is_not_reported(self):
        """Файл хука изменён позже сбоя — сбой уже исправлен (guard 12.12 пугал после починки)."""
        sys.path.insert(0, HOOKS)
        import journal
        hooks = os.path.join(self.home, "hooks")
        os.makedirs(hooks)
        now = datetime.datetime.now()
        for name, edit in (("guard", 1), ("gate", 3)):  # файл правлен N часов назад
            path = self.put(name + ".py", "", base=hooks)
            stamp = (now - datetime.timedelta(hours=edit)).timestamp()
            os.utime(path, (stamp, stamp))
        with open(os.path.join(self.state, "hook-errors.log"), "w") as handle:
            # guard упал до правки (исправлен), gate — после, у trace_hook файла нет
            for name, crash in (("guard", 3), ("gate", 1), ("trace_hook", 2)):
                when = (now - datetime.timedelta(hours=crash)).isoformat(timespec="seconds")
                handle.write(f"{when} {name}: KeyError: 'x' @ \n")
        saved = journal.PATH
        journal.PATH = os.path.join(self.state, "hook-errors.log")
        try:
            count, last = journal.recent(root=None, hooks=hooks)  # строки без [копии]: смотрим все копии
        finally:
            journal.PATH = saved
        self.assertEqual(count, 2)
        self.assertIn(" trace_hook: ", last)

    def test_newer_hook_file_hides_crash_only_if_crash_line_is_gone(self):
        """git checkout/pull меняет время файла: строка сбоя на месте — сбой ещё виден, строки нет — спрятан."""
        sys.path.insert(0, HOOKS)
        import journal
        hooks = os.path.join(self.home, "hooks")
        os.makedirs(hooks, exist_ok=True)
        crash = (datetime.datetime.now() - datetime.timedelta(hours=2)).isoformat(timespec="seconds")
        line = f"{crash} guard: KeyError: 'x' @ value = data['x'] [/копия]"
        path = self.put("guard.py", "def f(data):\n    value = data['x']\n", base=hooks)  # файл новее сбоя
        self.assertFalse(journal.fixed(line, hooks))
        with open(path, "w") as handle:
            handle.write("def f(data):\n    value = data.get('x')\n")
        self.assertTrue(journal.fixed(line, hooks))

    def test_no_journal_no_line(self):
        self.assertNotIn("падали", self.start())

    def test_crash_on_fresh_install_is_still_written(self):
        shutil.rmtree(self.state)
        self.run_hook(STOP, raw="[]")
        self.assertIn("stop_check: AttributeError", self.journal())

    def test_crash_of_one_hook_reaches_next_session(self):
        self.run_hook(TRACE, raw="[]")
        self.assertIn("падали 1 раз", self.start())


class RoleOfTheRunnerTest(unittest.TestCase):
    """Ночь 14-9: набор, запущенный строителем или приёмщиком (роль и предел в окружении), даёт тот же исход."""

    def test_brief_and_laws_pass_under_a_role(self):
        from unittest import mock
        names = {"PROVODNIK_ROLE": "приёмщик", "PROVODNIK_BRIEF": "10"}
        cases = [c for c in globals().values() if isinstance(c, type) and issubclass(c, unittest.TestCase)
                 and c is not RoleOfTheRunnerTest]
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in cases)
        with mock.patch.dict(os.environ, names):
            result = unittest.TestResult()
            suite.run(result)
            self.assertEqual(os.environ["PROVODNIK_ROLE"], "приёмщик")  # роль вернулась после тестов
        self.assertTrue(result.testsRun > 5)
        self.assertEqual(result.failures + result.errors, [], [str(f[0]) for f in result.failures + result.errors])


if __name__ == "__main__":
    unittest.main()
