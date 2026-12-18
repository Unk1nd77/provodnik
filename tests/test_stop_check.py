"""Хук конца хода stop_check.py: измеримые законы и краткость итога (вынесено из test_turn_hooks 18.12).

Отдельный модуль — чтобы замер мутантов stop_check не гонял тесты остальных четырёх хуков (около минуты на
мутанта: test_turn_hooks плюс его повтор под ролью). Стенд, константы и форма ответа — из test_turn_hooks.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_turn_hooks import CLEAN_ROUTE, NO_SCALE, STOP, Stand  # noqa: E402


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


class RoleOfTheRunnerTest(unittest.TestCase):
    """Ночь 14-9: набор, запущенный строителем или приёмщиком (роль и предел в окружении), даёт тот же исход."""

    def test_brief_and_laws_pass_under_a_role(self):
        from unittest import mock
        names = {"PROVODNIK_ROLE": "приёмщик", "PROVODNIK_BRIEF": "10"}
        cases = [c for c in globals().values() if isinstance(c, type) and issubclass(c, unittest.TestCase)
                 and c not in (RoleOfTheRunnerTest, Stand)]
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in cases)
        with mock.patch.dict(os.environ, names):
            result = unittest.TestResult()
            suite.run(result)
            self.assertEqual(os.environ["PROVODNIK_ROLE"], "приёмщик")  # роль вернулась после тестов
        self.assertTrue(result.testsRun > 40)
        self.assertEqual(result.failures + result.errors, [], [str(f[0]) for f in result.failures + result.errors])


if __name__ == "__main__":
    unittest.main()
