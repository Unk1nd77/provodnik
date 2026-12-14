"""Снимки ответов ворот и сторожа: полный текст каждого ответа хука в тестах test_hooks.py — как он был.

Замер мутантами 14.12: gate.py 63 % — выжили тексты отказов и форма ответа (тесты смотрят решение, а не текст).
Отказ — это инструкция агенту: подменённый текст («Взять: python3 …», путь patches.md) молча ломает работу. Здесь
те же сценарии test_hooks.py идут ещё раз, и сырой вывод хука сверяется со снимком tests/data/hook-snapshots.json.

Текст отказа поменяли намеренно — пересними: SNAPSHOT_WRITE=1 python3 -m unittest tests.test_hook_snapshots,
и посмотри diff снимка глазами перед коммитом.
"""
import json
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_hooks  # noqa: E402

SNAPSHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "hook-snapshots.json")
WRITE = os.environ.get("SNAPSHOT_WRITE") == "1"
try:
    with open(SNAPSHOTS, encoding="utf-8") as handle:
        STORED = json.load(handle)
except OSError:
    STORED = {}
FRESH = {}


def normalize(text, base):
    text = text.replace(test_hooks.ROOT, "<ROOT>").replace(base, "<TMP>")
    return re.sub(r"proj-[0-9a-f]{8}", "proj-<TAG>", text)


class Snapshot:
    """Вместо run_hook стенда: тот же вызов хука, плюс сверка сырого вывода со снимком."""

    def run_hook(self, hook, tool, data, role=None, raw=None):
        env = test_hooks.clean_env()
        env["HOME"] = self.home
        if role:
            env["PROVODNIK" + "_ROLE"] = role
        stdin = raw if raw is not None else json.dumps(
            {"tool_name": tool, "tool_input": data, "cwd": self.p, "hook_event_name": "PreToolUse"})
        out = subprocess.run([sys.executable, hook], input=stdin, capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(out.returncode, 0, f"хук упал: {out.stderr}")
        key = f"{type(self).__name__}.{self._testMethodName}"
        seen = FRESH.setdefault(key, [])
        shot = normalize(out.stdout, os.path.dirname(self.p))
        if not WRITE:
            stored = STORED.get(key, [])
            self.assertLess(len(seen), len(stored), f"{key}: вызова {len(seen) + 1} в снимке нет — пересними")
            self.assertEqual(shot, stored[len(seen)], f"{key}, вызов {len(seen) + 1}: ответ хука не как в снимке")
        seen.append(shot)
        if not out.stdout.strip():
            return "allow", ""
        answer = json.loads(out.stdout)["hookSpecificOutput"]
        if "permissionDecision" not in answer:
            return "allow", answer["additionalContext"]
        return answer["permissionDecision"], answer["permissionDecisionReason"]


def _classes():
    for name in sorted(dir(test_hooks)):
        cls = getattr(test_hooks, name)
        if isinstance(cls, type) and issubclass(cls, test_hooks.Hooks) and cls is not test_hooks.Hooks:
            yield name, type(name + "Snapshot", (Snapshot, cls), {"__module__": __name__})


for _name, _cls in _classes():
    globals()[_name + "Snapshot"] = _cls
del _name, _cls  # иначе загрузчик найдёт последний класс ещё раз под именем _cls


class ZZSnapshotFile(unittest.TestCase):
    """Последним: в режиме записи сохраняет снимок; в обычном — в снимке нет лишних сценариев."""

    def test_write_or_compare(self):
        if WRITE:
            with open(SNAPSHOTS, "w", encoding="utf-8") as handle:
                json.dump(dict(sorted(FRESH.items())), handle, ensure_ascii=False, indent=1)
                handle.write("\n")
            self.skipTest("снимок записан")
        if len(FRESH) == len(STORED):  # весь модуль прогнан
            self.assertEqual(sorted(FRESH), sorted(STORED), "в снимке сценарии, которых больше нет, — пересними")
            self.assertGreater(len(STORED), 50)


if __name__ == "__main__":
    unittest.main()
