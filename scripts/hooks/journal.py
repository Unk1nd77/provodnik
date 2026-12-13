"""Журнал сбоев хуков Проводника. Хук не должен ломать работу, но и молча умирать не должен:
каждая проглоченная ошибка — строка в ~/.claude/provodnik/hook-errors.log."""
import datetime
import os
import traceback

PATH = os.path.expanduser("~/.claude/provodnik/hook-errors.log")
# папка оболочки: копий бывает несколько (основная, worktree, облако) — сбой одной не выдаём за сбой другой
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def write(hook, what):
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        with open(PATH, "a") as handle:
            handle.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {hook}: {what} [{ROOT}]\n")
    except OSError:
        pass


def crashed(hook):
    """Вызывать из except: записывает последнюю ошибку одной строкой."""
    write(hook, traceback.format_exc().strip().splitlines()[-1][:300]
          + " @ " + (traceback.format_exc().strip().splitlines()[-3].strip()[:120] if traceback.format_exc().count("\n") > 3 else ""))


def recent(hours=24, root=ROOT):
    """Сколько сбоев этой копии оболочки за последние часы и последний из них (опыт 2, 13.12: SessionStart
    пересказывал агентам сбой из другой копии). root=None — все копии."""
    try:
        lines = open(PATH).read().splitlines()
    except OSError:
        return 0, ""
    edge = (datetime.datetime.now() - datetime.timedelta(hours=hours)).isoformat(timespec="seconds")
    fresh = [line for line in lines if line[:19] >= edge and (root is None or line.endswith(f" [{root}]"))]
    return len(fresh), fresh[-1] if fresh else ""
