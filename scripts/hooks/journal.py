"""Журнал сбоев хуков Проводника. Хук не должен ломать работу, но и молча умирать не должен:
каждая проглоченная ошибка — строка в ~/.claude/provodnik/hook-errors.log."""
import datetime
import os
import re
import sys
import traceback

PATH = os.path.expanduser("~/.claude/provodnik/hook-errors.log")
# папка оболочки: копий бывает несколько (основная, worktree, облако) — сбой одной не выдаём за сбой другой
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIMIT = 1024 * 1024   # больше — журнал переезжает в hook-errors.log.1 (как fences.jsonl); хук начала сессии читает его целиком


def write(hook, what):
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        if os.path.exists(PATH) and os.path.getsize(PATH) > LIMIT:
            os.replace(PATH, PATH + ".1")
        with open(PATH, "a") as handle:
            handle.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {hook}: {what} [{ROOT}]\n")
    except OSError:
        pass


def crashed(hook):
    """Вызывать из except: записывает последнюю ошибку одной строкой. Место сбоя — строка из файла хука:
    fixed() ищет её там, поэтому кадры библиотек (json/decoder.py и подобные) не годятся."""
    error = sys.exc_info()[2]
    frames = [f for f in traceback.extract_tb(error)
              if os.path.dirname(os.path.realpath(f.filename)) == os.path.realpath(HOOKS)]
    place = (frames[-1].line or "")[:120] if frames else ""
    write(hook, traceback.format_exc().strip().splitlines()[-1][:300] + " @ " + place)


HOOKS = os.path.dirname(os.path.abspath(__file__))


_TEXTS = {}   # (путь, время, размер) -> (текст файла хука, найденные места): файл читаем один раз


def _has(path, stat, place):
    """Есть ли строка в файле хука. Ответ помним: одно и то же место сбоя в журнале повторяется много раз."""
    key = (path, stat.st_mtime_ns, stat.st_size)
    if key not in _TEXTS:
        with open(path, encoding="utf-8") as handle:
            _TEXTS[key] = (handle.read(), {})
    text, found = _TEXTS[key]
    if place not in found:
        found[place] = place in text
    return found[place]


def fixed(line, hooks=HOOKS):
    """Файл упавшего хука изменён позже сбоя — сбой, скорее всего, уже исправлен, пугать им незачем.
    Время в журнале — до секунды, поэтому «позже» — больше чем на секунду. Время файла меняют и git checkout/pull,
    поэтому одного времени мало: если в журнале записано место сбоя (текст после « @ ») и эта строка
    в файле хука всё ещё есть — сбой не починен, прятать его нельзя."""
    try:
        when = datetime.datetime.fromisoformat(line[:19])
        hook = line[20:].split(":", 1)[0].strip()
        path = os.path.join(hooks, hook + ".py")
        stat = os.stat(path)
        changed = stat.st_mtime
        if datetime.datetime.fromtimestamp(changed) <= when + datetime.timedelta(seconds=1):
            return False
        place = line.split(" @ ", 1)[1] if " @ " in line else ""
        place = re.sub(r"\s*\[[^\[\]]*\]$", "", place).strip()  # хвост « [папка копии]» — не место сбоя
        if place:
            return not _has(path, stat, place)
    except (ValueError, OSError):
        return False
    return True


def recent(hours=24, root=ROOT, hooks=HOOKS):
    """Сколько сбоев этой копии оболочки за последние часы и последний из них (опыт 2, 13.12: SessionStart
    пересказывал агентам сбой из другой копии). root=None — все копии. Сбои уже исправленных хуков не в счёт."""
    lines = []
    for name in (PATH + ".1", PATH):   # как fences.load: после переезда свежие сбои могут лежать в .1
        try:
            with open(name) as handle:
                lines += handle.read().splitlines()
        except OSError:
            continue
    if not lines:
        return 0, ""
    edge = (datetime.datetime.now() - datetime.timedelta(hours=hours)).isoformat(timespec="seconds")
    fresh = [line for line in lines if line[:19] >= edge and (root is None or line.endswith(f" [{root}]"))
             and not fixed(line, hooks)]
    return len(fresh), fresh[-1] if fresh else ""
