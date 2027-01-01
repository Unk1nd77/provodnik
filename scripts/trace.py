#!/usr/bin/env python3
"""Наблюдение за работой Проводника: счёт, оценки, цена, выжимка для наблюдателя.

  trace.py load <папка записей или файл .jsonl> [--run метка]   # разобрать и отправить в Langfuse
  trace.py counts <файл .jsonl>                                 # только посчитать, никуда не слать
  trace.py digest <файл .jsonl> [--max 150000]                   # сжатый ход разговора для наблюдателя
  trace.py verdict <файл .jsonl> <ответы.json> [--run метка]    # записать ответы наблюдателя оценками
  trace.py tasks <tasks.json>                                   # учебные задачи -> датасет Langfuse

Источник правды — записи разговоров Claude Code на диске (`~/.claude/projects/...`).
Langfuse — необязательное зеркало: если нет `~/.claude/provodnik/langfuse.env`
(LANGFUSE_BASE_URL, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY) или сервер не отвечает,
всё считается локально и печатается. Ключи вида sk-… в тексте затираются.
"""
import base64
import collections
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.expanduser("~/.claude/provodnik")
MAX = 6000
# ключ — с цифрами; адрес вида pk-xbox-series-… ключом не считается
SECRET = re.compile(r"\b((?:sk|pk|rk|xi|ghp|gho)[-_](?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{4})[A-Za-z0-9_-]{16,}")
CYR = re.compile(r"[а-яё]", re.I)
FETCH = re.compile(r"\b(?:git clone|curl|wget|yt-dlp)\b[^|;&]*?(https?://[^\s'\"]+)")
WEB = {"WebFetch", "WebSearch"}
ACCEPT = (("принято", re.compile(r"^\s*(веха принята|утверждаю|принимаю)", re.I)),
          ("замечания", re.compile(r"^\s*есть замечания", re.I)))


# ---------- настройки и сеть ----------

NOTES = []    # что пошло не так по дороге: печатается в конце, чтобы сбой не выглядел успехом


def note(text):
    if text not in NOTES:
        NOTES.append(text)


def config():
    """Настройки Langfuse. Нет файла — None (не настроен). Файл есть, но негоден — None и заметка почему."""
    path = os.path.join(HOME, "langfuse.env")
    try:
        with open(path) as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    env = {}
    for line in lines:
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip().strip("\"'")
    missing = [k for k in ("LANGFUSE_BASE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY") if not env.get(k)]
    if missing:
        note(f"Langfuse: файл настроек {path} есть, но в нём нет {', '.join(missing)} — отправка выключена")
        return None
    pair = env["LANGFUSE_PUBLIC_KEY"] + ":" + env["LANGFUSE_SECRET_KEY"]
    return {"url": env["LANGFUSE_BASE_URL"].rstrip("/"),
            "auth": "Basic " + base64.b64encode(pair.encode()).decode()}


def call(cfg, method, path, body=None, timeout=30):
    """Один запрос к Langfuse. Сбой не роняет работу, но и не молчит: None и заметка с причиной."""
    if not cfg:
        return None
    req = urllib.request.Request(cfg["url"] + "/api/public/" + path,
                                 json.dumps(body).encode() if body is not None else None,
                                 {"Authorization": cfg["auth"], "Content-Type": "application/json",
                                  "x-langfuse-ingestion-version": "4"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
        return json.loads(raw) if raw.strip() else {}
    except Exception as error:  # noqa: BLE001
        detail = ""
        try:
            detail = error.read().decode(errors="ignore")[:160]
        except Exception:  # noqa: BLE001
            pass
        note(f"Langfuse не принял {method} {path.split('?')[0]}: {str(error)[:120]} {detail}".strip())
        return None


def prices(cfg):
    """Цены моделей за токен. Берутся из Langfuse и запоминаются на диске на сутки."""
    path = os.path.join(HOME, "prices.json")
    try:
        if datetime.datetime.now().timestamp() - os.path.getmtime(path) < 86400:
            return load_json(path)
    except (OSError, ValueError):
        pass
    table, page, whole = {}, 1, False
    while cfg:
        got = call(cfg, "GET", f"models?limit=100&page={page}")
        if not got or not got.get("data"):
            break
        for model in got["data"]:
            p = model.get("prices") or {}
            table[model["modelName"]] = {k: (p.get(k) or {}).get("price") or 0 for k in
                                         ("input", "output", "input_cache_read", "input_cache_creation")}
        if page >= (got.get("meta") or {}).get("totalPages", 1):
            whole = True
            break
        page += 1
    if table and whole:  # обрезанную таблицу не запоминаем: цена молча занизится на сутки
        os.makedirs(HOME, exist_ok=True)
        with open(path, "w") as handle:
            json.dump(table, handle)
        return table
    for fallback in (path, os.path.join(ROOT, "etalon", "prices.json")):  # старый кэш, затем снимок из оболочки
        try:
            data = load_json(fallback)
            return data.get("models", data)
        except (OSError, ValueError):
            continue
    return {}


def answer_cost(usage, price):
    """Цена одного ответа по ценам API. Запись в кэш на час стоит вдвое дороже ввода, а не как пятиминутная
    (таблица цен знает только пятиминутную): сверено с total_cost_usd у claude -p 12.12.2026, расхождение 0 %."""
    hour = min(usage.get("input_cache_creation_1h", 0), usage.get("input_cache_creation", 0))
    return (usage.get("input", 0) * price.get("input", 0)
            + usage.get("output", 0) * price.get("output", 0)
            + usage.get("input_cache_read", 0) * price.get("input_cache_read", 0)
            + (usage.get("input_cache_creation", 0) - hour) * price.get("input_cache_creation", 0)
            + hour * 2 * price.get("input", 0))


# ---------- разбор записи разговора ----------

def uid(*parts):
    return hashlib.md5("|".join(parts).encode()).hexdigest()


def cut(value, limit=MAX):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = SECRET.sub(r"\1…скрыто", text)
    return text if len(text) <= limit else text[:limit] + f"… [ещё {len(text) - limit} знаков]"


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def stamp(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def shell_commit(ts):
    """Какой коммит оболочки действовал в этот момент."""
    try:
        out = subprocess.run(["git", "-C", ROOT, "rev-list", "-1", "--abbrev-commit", f"--before={ts}", "HEAD"],
                             capture_output=True, text=True, timeout=10)
        if out.returncode != 0:  # копия оболочки без истории git: версию узнать нельзя
            return "неизвестно"
        return out.stdout.strip() or "до-истории"
    except (OSError, subprocess.SubprocessError):
        return "неизвестно"


BROKEN = {}   # сколько строк записи не разобрано, по файлам


def load_json(path):
    with open(path) as handle:
        return json.load(handle)


def message_of(row):
    """Поле message записи; не словарь (новый тип записи) — пустое, разбор не падает."""
    message = row.get("message")
    return message if isinstance(message, dict) else {}


def is_prompt(row, content):
    """Строка — запрос человека: запись user, не isMeta, текст или список без tool_result (иначе это ответ инструмента)."""
    return bool(row.get("type") == "user" and not row.get("isMeta")
                and (isinstance(content, str) or (isinstance(content, list) and not any(
                    isinstance(b, dict) and b.get("type") == "tool_result" for b in content))))


def rows_of(path, broken=None):
    """Строки записи по одной, не читая файл целиком: записи бывают по сотне мегабайт и больше.
    broken — список: в него кладётся число испорченных строк, когда чтение дошло до конца."""
    bad = 0
    with open(path, errors="ignore") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if isinstance(row, dict):
                yield row
            else:
                bad += 1
    if broken is not None:
        broken.append(bad)


def parse(path):
    """Запись разговора -> список ходов. Ход: запрос человека, ответы модели, вызовы инструментов.
    Два прохода по строке: все строки разом в памяти не держатся (В1: записи по 400 МБ на 8 ГБ ОЗУ
    уводили машину в своп)."""
    results, broken = {}, []
    for row in rows_of(path, broken):
        content = message_of(row).get("content")
        if row.get("type") == "user" and isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    results[block.get("tool_use_id")] = (block.get("content"), row.get("timestamp"),
                                                         bool(block.get("is_error")))
    BROKEN[path] = broken[0] if broken else 0
    turns, seen, cur = [], {}, None
    for row in rows_of(path):
        ts, message = row.get("timestamp"), message_of(row)
        if not ts:
            continue
        content = message.get("content")
        prompt = is_prompt(row, content)
        if cur is None and not prompt and row.get("type") != "assistant":
            continue  # служебные строки до первого запроса (queue-operation и др.) ходом не являются
        if prompt or cur is None:
            cur = {"n": len(turns) + 1, "start": ts, "end": ts, "prompt": text_of(content) if prompt else "",
                   "cwd": row.get("cwd"), "answers": [], "tools": [], "said": ""}
            turns.append(cur)
        cur["end"] = max(cur["end"], ts)
        if row.get("type") != "assistant" or not isinstance(content, list):
            continue
        ident = message.get("id") or row.get("uuid")
        text = text_of(content)
        if ident not in seen:
            usage = message.get("usage") or {}
            seen[ident] = {"id": ident, "ts": ts, "model": message.get("model"), "text": text, "usage": {
                "input": usage.get("input_tokens", 0), "output": usage.get("output_tokens", 0),
                "input_cache_read": usage.get("cache_read_input_tokens", 0),
                "input_cache_creation": usage.get("cache_creation_input_tokens", 0),
                "input_cache_creation_1h": (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)}}
            cur["answers"].append(seen[ident])
        elif text:
            seen[ident]["text"] = (seen[ident]["text"] + "\n" + text).strip()
        if text:
            cur["said"] = text
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                tool_id = block.get("id") or uid(path, ident or "", str(len(cur["tools"])))
                given = block.get("input")
                given = given if isinstance(given, dict) else {"значение": given} if given else {}
                out, end, bad = results.get(tool_id, (None, ts, False))
                cur["end"] = max(cur["end"], end or ts)
                cur["tools"].append({"id": tool_id, "answer": ident, "name": block.get("name") or "tool",
                                     "input": given, "output": out, "start": ts,
                                     "end": end or ts, "error": bad})
    return turns


def subagents(path):
    """Записи субагентов этого разговора: [(тип, путь)]."""
    found = []
    for sub in sorted(glob.glob(path[:-6] + "/subagents/*.jsonl")):
        kind = ""
        try:
            kind = load_json(sub[:-6] + ".meta.json").get("agentType", "")
        except (OSError, ValueError, AttributeError):
            pass
        found.append((kind or "agent", sub))
    return found


def project_of(turns):
    """Папка проекта Проводника, в которой шла работа (разговор мог быть открыт в другой)."""
    votes = collections.Counter()
    for turn in turns:
        for tool in turn["tools"]:
            if tool["name"] not in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
                continue  # читать чужой проект — не значит в нём работать
            folder = os.path.dirname(tool["input"].get("file_path") or "")
            while folder and folder != "/":
                if os.path.exists(os.path.join(folder, "ROUTE.md")):
                    votes[folder] += 1
                    break
                folder = os.path.dirname(folder)
    if votes and votes.most_common(1)[0][1] >= 3:
        return votes.most_common(1)[0][0]
    cwd = next((t["cwd"] for t in turns if t.get("cwd")), "")
    return cwd if cwd and os.path.exists(os.path.join(cwd, "ROUTE.md")) else ""


# ---------- счёт ----------

def talk_of(path):
    """Ходы разговора; файл без единого хода — не запись разговора, это отказ, а не пустой результат."""
    turns = parse(path)
    if not any(turn["answers"] or turn["prompt"] for turn in turns):
        raise ValueError(f"{path}: это не запись разговора Claude Code — ходов не найдено"
                         + (f", строк не разобрано: {BROKEN.get(path, 0)}" if BROKEN.get(path) else ""))
    return turns


def counts(path, table=None):
    """Всё, что можно посчитать по записи без чтения смысла."""
    turns, subs = talk_of(path), subagents(path)
    table = table or {}
    unpriced = set()
    c = collections.Counter()
    spoken = leaked = 0
    fetched = collections.Counter()
    everything = [("main", turns)] + [(kind, parse(sub)) for kind, sub in subs]
    web = []
    for kind, part in everything:
        if "scout" in kind:
            web.append(0)
        for turn in part:
            if kind == "main":
                marks = sorted([turn["start"]] + [a["ts"] for a in turn["answers"]] + [t["end"] for t in turn["tools"]])
                busy = sum(min((stamp(b) - stamp(a)).total_seconds(), 300) for a, b in zip(marks, marks[1:])) / 60
                c["работа агента, мин"] += busy  # паузы длиннее 5 минут — ожидание человека, не работа
                c["самый долгий ход, мин"] = max(c["самый долгий ход, мин"], busy)
                if len(turn["said"]) > 80:
                    spoken += 1
                    c["ответы не по-русски"] += 0 if len(CYR.findall(turn["said"])) > len(turn["said"]) * 0.2 else 1
            for answer in turn["answers"]:
                c["ответы модели"] += 1
                c["вывод, токены"] += answer["usage"]["output"]
                price = table.get(answer["model"] or "")
                if price is None:
                    if answer["model"] and answer["model"] != "<synthetic>":
                        unpriced.add(answer["model"])
                    price = {}
                c["цена"] += answer_cost(answer["usage"], price)
            for tool in turn["tools"]:
                c["вызовы инструментов"] += 1
                c["ошибки инструментов"] += tool["error"]
                if tool["name"] in WEB and "scout" in kind:
                    web[-1] += 1
                command = str(tool["input"].get("command", ""))
                if ROOT + "/scripts/" in command or "provodnik/scripts/" in command:  # инструменты самой оболочки
                    c["скрипты оболочки: с ошибкой"] += tool["error"]
                    c["скрипты оболочки: дольше 30 с"] += (stamp(tool["end"]) - stamp(tool["start"])).total_seconds() > 30
                for url in FETCH.findall(command):
                    fetched[url.rstrip("/.")] += 1
                if tool["output"] is not None and SECRET.search(
                        tool["output"] if isinstance(tool["output"], str) else json.dumps(tool["output"])):
                    leaked += 1
    accepted = sum(1 for turn in turns if ACCEPT[0][1].search(turn["prompt"] or ""))
    accepted += sum(1 for turn in turns for tool in turn["tools"]  # приёмка кнопкой приходит ответом на вопрос
                    if tool["name"] == "AskUserQuestion" and re.search(r"=\s*\"?(веха принята|утверждаю)", str(tool["output"]), re.I))
    checkers = sorted({f"{kind.split(':')[-1]}: {answer['model']}" for kind, part in everything
                       if any(word in kind for word in ("review", "audit", "critic", "observer"))
                       for turn in part for answer in turn["answers"] if answer["model"]})
    scouts = sum(1 for kind, _ in subs if "scout" in kind)
    out = {k: (round(v, 2) if k == "цена" else round(v)) for k, v in c.items()}
    out.update({"ходов": len(turns), "субагентов": len(subs), "разведчиков": scouts,
                "повторные скачивания": sum(n - 1 for n in fetched.values() if n > 1),
                "ключи в выводе": leaked})
    for key in ("ответы не по-русски", "ошибки инструментов", "цена", "скрипты оболочки: с ошибкой",
                "скрипты оболочки: дольше 30 с"):
        out.setdefault(key, 0)
    out["принято вех в этом разговоре"] = accepted  # больше одной — следующую веху начали не в новом разговоре
    if checkers:
        out["модели проверяющих"] = checkers
    if unpriced:  # цена без этих моделей — нижняя граница, а не итог
        out["цена не посчитана для моделей"] = sorted(unpriced)
    if BROKEN.get(path):
        out["строк не разобрано"] = BROKEN[path]
    if web:  # худший разведчик: сколько раз он сходил в сеть
        out["разведчик: меньше всего страниц и поисков"] = min(web)
    return out, turns, subs


def laws(project):
    """Результат проверялки законов по проекту: (пройдено, всего, что не пройдено)."""
    if not project:
        return None
    try:
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check.py"), project],
                             capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"Пройдено (\d+) из (\d+)", out)
    if not found:
        return None
    failed = re.search(r"Не пройдено: (.*)", out)
    return int(found.group(1)), int(found.group(2)), failed.group(1) if failed else ""


# ---------- отправка ----------

def ns(ts):
    return str(int(stamp(ts).timestamp() * 1e9))


def attrs(data):
    out = []
    for key, value in data.items():
        if value in (None, "", []):
            continue
        out.append({"key": key, "value": {"stringValue": value} if isinstance(value, str) else
                    {"arrayValue": {"values": [{"stringValue": v} for v in value]}}})
    return out


class Sender:
    def __init__(self, cfg):
        self.cfg, self.batch, self.sent, self.failed = cfg, [], 0, 0

    def span(self, trace, ident, parent, name, start, end, data):
        if ns(end) < ns(start):
            end = start
        item = {"traceId": trace, "spanId": ident, "name": name, "kind": 1, "startTimeUnixNano": ns(start),
                "endTimeUnixNano": ns(end), "attributes": attrs(data)}
        if parent:
            item["parentSpanId"] = parent
        self.batch.append(item)
        if len(self.batch) >= 100:
            self.flush()

    def flush(self):
        if not self.batch:
            return
        body = {"resourceSpans": [{"resource": {"attributes": attrs({"service.name": "provodnik"})},
                                   "scopeSpans": [{"scope": {"name": "provodnik-trace"}, "spans": self.batch}]}]}
        ok = call(self.cfg, "POST", "otel/v1/traces", body, timeout=120) is not None
        self.sent += len(self.batch) if ok else 0
        self.failed += 0 if ok else len(self.batch)
        self.batch = []


def send_turns(sender, path, turns, session, run, agent=None, first=1):
    for turn in turns:
        if turn["n"] < first:
            continue
        trace, root = uid(path, str(turn["n"])), uid(path, "r", str(turn["n"]))[:16]
        name = (f"агент {agent}" if agent else "ход") + f" {turn['n']}"
        common = {"langfuse.trace.name": name, "langfuse.session.id": session,
                  "langfuse.trace.tags": [run] + (["субагент"] if agent else []),
                  "langfuse.trace.metadata.run": run, "langfuse.release": shell_commit(turn["start"]),
                  "langfuse.version": shell_commit(turn["start"])}
        sender.span(trace, root, None, name, turn["start"], turn["end"], {
            **common, "langfuse.observation.input": cut(turn["prompt"]) if turn["prompt"] else None,
            "langfuse.observation.output": cut(turn["said"]) if turn["said"] else None,
            "langfuse.trace.metadata.cwd": turn.get("cwd")})
        for answer in turn["answers"]:
            sender.span(trace, uid(path, answer["id"])[:16], root, "ответ модели", answer["ts"], answer["ts"], {
                **common, "langfuse.observation.type": "generation",
                "langfuse.observation.model.name": answer["model"],
                "langfuse.observation.output": cut(answer["text"]) if answer["text"] else None,
                "langfuse.observation.usage_details": json.dumps(answer["usage"])})
        for tool in turn["tools"]:
            sender.span(trace, uid(path, tool["id"])[:16], uid(path, tool["answer"])[:16], tool["name"],
                        tool["start"], tool["end"], {
                            **common, "langfuse.observation.type": "tool",
                            "langfuse.observation.input": cut(tool["input"]),
                            "langfuse.observation.output": cut(tool["output"]) if tool["output"] is not None else None,
                            "langfuse.observation.level": "ERROR" if tool["error"] else None})


SCORES = collections.Counter()   # True — оценка принята сервером, False — нет


def score(cfg, session, name, value, comment="", trace=None, kind=None):
    body = {"id": uid(session, trace or "", name), "name": name, "value": value, "comment": comment or None,
            "dataType": kind or ("CATEGORICAL" if isinstance(value, str) else "NUMERIC")}
    body.update({"traceId": trace} if trace else {"sessionId": session})
    if not cfg:
        return False  # зеркала нет: это не сбой, считать нечего
    ok = call(cfg, "POST", "scores", body) is not None
    SCORES[ok] += 1
    return ok


def session_of(path, run):
    return f"{run}-{os.path.basename(path)[:8]}"


def load_file(cfg, path, run, table, first=1, quiet=False):
    """Один разговор: записи, счёт и оценки. Возвращает счёт."""
    session = session_of(path, run)
    numbers, turns, subs = counts(path, table)
    project = project_of(turns)
    sender = Sender(cfg)
    if cfg:
        send_turns(sender, path, turns, session, run, first=first)
        for kind, sub in subs:
            send_turns(sender, sub, parse(sub), session, run, agent=kind)
        sender.flush()
        for name, value in numbers.items():
            if isinstance(value, (int, float)):
                score(cfg, session, name, value)
        for turn in turns:
            for label, pattern in ACCEPT:
                if pattern.search(turn["prompt"] or ""):
                    score(cfg, session, "приёмка", label, cut(turn["prompt"], 200), trace=uid(path, str(turn["n"])))
        verdict = laws(project)
        if project and not verdict:
            note(f"законы по проекту {project} не проверены: check.py не ответил — оценки законов не обновлены")
        if verdict:
            score(cfg, session, "законы: пройдено из " + str(verdict[1]), verdict[0], verdict[2])
            score(cfg, session, "законы: нарушений", verdict[1] - verdict[0], verdict[2])
    numbers["проект"] = project
    lost = sender.failed + SCORES[False]
    if not quiet:
        tail = (f"записей отправлено {sender.sent}, не дошло {sender.failed}; "
                f"оценок принято {SCORES[True]}, не принято {SCORES[False]}") if cfg else "в Langfuse не отправлено, только счёт"
        SCORES.clear()
        if sender.failed:
            note(f"{session}: {sender.failed} записей не дошло до Langfuse")
        print(f"{session}: {json.dumps(numbers, ensure_ascii=False)} | {tail}")
    numbers["не доставлено"] = lost
    return numbers


# ---------- выжимка для наблюдателя ----------

def digest(path, limit):
    """Сжатый ход разговора: что просил человек, что делал агент, чем кончилось. Без значений ключей."""
    lines = []
    for kind, part in [("", talk_of(path))] + [(k, parse(s)) for k, s in subagents(path)]:
        if kind:
            lines.append(f"\n===== субагент {kind} =====")
        for turn in part:
            local = stamp(turn["start"]).astimezone().strftime("%d.%m %H:%M")
            if turn["prompt"]:
                lines.append(f"\n[{local}] ЧЕЛОВЕК: {cut(turn['prompt'], 700)}")
            answers = {a["id"]: a for a in turn["answers"]}
            done = set()
            for tool in turn["tools"]:
                said = answers.get(tool["answer"])
                if said and said["id"] not in done and said["text"]:
                    done.add(said["id"])
                    lines.append(f"  агент: {cut(said['text'], 400)}")
                brief = tool["input"].get("command") or tool["input"].get("file_path") or tool["input"].get(
                    "url") or tool["input"].get("query") or tool["input"].get("description") or tool["input"]
                mark = " !ОШИБКА" if tool["error"] else ""
                lines.append(f"    {tool['name']}{mark}: {cut(brief, 220)}")
                if tool["error"] or tool["name"] in ("AskUserQuestion",):
                    lines.append(f"      -> {cut(tool['output'], 300)}")
            if turn["said"]:
                lines.append(f"  ИТОГ ХОДА: {cut(turn['said'], 1500)}")
    text = "\n".join(lines)
    if len(text) > limit:  # середину режем: начало и конец важнее
        half = limit // 2
        text = text[:half] + f"\n\n… [вырезано {len(text) - limit} знаков из середины] …\n\n" + text[-half:]
    return text


def verdict(cfg, path, answers_path, run):
    """Ответы наблюдателя (JSON: [{вопрос, ответ: да/нет/не видно, где, почему}]) -> оценки. Код 0 — всё записано."""
    answers = load_json(answers_path)
    if not isinstance(answers, list) or not answers:
        raise ValueError(f"{answers_path}: нужен непустой список ответов")
    session = session_of(path, run)
    bad, unclear, seen = 0, [], set()
    for number, item in enumerate(answers, 1):
        raw = str(item.get("ответ", "")).strip().lower().strip(".!")
        answer = next((a for a in ("не видно", "да", "нет") if raw.startswith(a)), None)
        question = str(item.get("вопрос") or f"вопрос {number}")[:60]
        if question in seen:  # одинаковые названия затёрли бы друг друга
            question = f"{question[:50]} ({number})"
        seen.add(question)
        if answer is None:
            unclear.append(f"«{question}»: «{raw[:30]}»")
            answer = "не видно"
        bad += answer == "да"
        note_text = " | ".join(str(item[k]) for k in ("где", "почему") if item.get(k))
        score(cfg, session, "наблюдатель: " + question, answer, cut(note_text, 900))
    score(cfg, session, "наблюдатель: замечаний", bad)
    keep = os.path.join(HOME, "verdicts", session + ".json")  # копия на диске: без Langfuse ответы не пропадают
    os.makedirs(os.path.dirname(keep), exist_ok=True)
    with open(keep, "w") as handle:
        json.dump({"запись": path, "замечаний": bad, "ответы": answers}, handle, ensure_ascii=False, indent=1)
    if unclear:
        note("ответ наблюдателя не «да / нет / не видно», записан как «не видно»: " + "; ".join(unclear))
    where = (f"оценок принято {SCORES[True]}, не принято {SCORES[False]}" if cfg else "в Langfuse не отправлено")
    print(f"{session}: вопросов {len(answers)}, замечаний {bad} | {where} | копия: {keep}")
    return 1 if (SCORES[False] or unclear) else 0


def tasks(cfg, path):
    """Учебные задачи -> датасет; сыгранные прогоны привязываются к задачам как запуски. Код 0 — всё записано."""
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ValueError(f"{path}: нужен объект со списком tasks")
    name = data.get("dataset", "учебные задачи Проводника")
    lost = call(cfg, "POST", "v2/datasets", {"name": name, "description": data.get("description")}) is None
    for task in data["tasks"]:
        lost += call(cfg, "POST", "dataset-items", {"datasetName": name, "id": task["id"], "input": {
            "задача": task["task"], "режим": task.get("mode")}, "expectedOutput": task.get("done"),
            "metadata": {"заметка": task.get("note")}}) is None
        for played in task.get("runs", []):
            source = os.path.expanduser(played["file"])
            if not os.path.exists(source):
                note(f"{task['id']}: записи прогона нет на диске — {source}")
                lost += 1
                continue
            turns = parse(source)
            played.setdefault("shell", "оболочка " + (shell_commit(turns[0]["start"]) if turns else "неизвестно"))
            got = call(cfg, "POST", "dataset-run-items", {"runName": played["shell"], "datasetItemId": task["id"],
                                                          "traceId": uid(source, "1"),
                                                          "metadata": {"run": played.get("run")}})
            lost += got is None
            print(f"{task['id']} <- {played['shell']}: {'привязан' if got is not None else 'НЕ привязан'}")
    if not cfg:
        print(f"датасет «{name}»: задач в файле {len(data['tasks'])}, в Langfuse не отправлено")
        return 1
    print(f"датасет «{name}»: задач {len(data['tasks'])}, не записано запросов: {lost}")
    return 1 if lost else 0


def options(argv):
    """Разбор командной строки: опции со значением (--run x, --max n) могут стоять где угодно."""
    args, opt, i = [], {}, 0
    while i < len(argv):
        if argv[i].startswith("--"):
            if i + 1 >= len(argv):
                raise ValueError(f"у опции {argv[i]} нет значения")
            opt[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            args.append(argv[i])
            i += 1
    return args, opt


def run_label(path, given):
    """Метка прогона: названная, иначе имя папки проекта — так же, как её ставит хук."""
    if given:
        return given
    project = project_of(parse(path))
    if not project:
        raise ValueError("не понял, к какому проекту относится разговор — назови метку: --run <имя>")
    return os.path.basename(project)


def main():
    if {"--help", "-h"} & set(sys.argv[1:]):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    try:
        args, opt = options(sys.argv[1:])
        if len(args) < 2:
            print(__doc__)
            return 1
        code = work(args, opt)
    except (ValueError, OSError) as error:
        print(f"Не сделано: {error}")
        code = 1
    for text in NOTES:
        print("! " + text)
    return code


def work(args, opt):
    mode, target = args[0], os.path.expanduser(args[1])
    cfg = config()
    if mode == "load":
        files = [target] if target.endswith(".jsonl") else sorted(glob.glob(os.path.join(target, "*.jsonl")),
                                                                  key=os.path.getmtime)
        files = [f for f in files if os.path.exists(f)]
        if not files:
            raise ValueError(f"записей разговоров (.jsonl) не найдено: {target}")
        table, lost = prices(cfg), 0
        for path in files:
            run = opt.get("run") or os.path.basename(os.path.dirname(path))[-24:]
            lost += load_file(cfg, path, run, table)["не доставлено"]
        return 1 if lost else 0
    if mode == "counts":  # только диск: в сеть не ходим даже за ценами
        numbers, turns, _ = counts(target, prices(None))
        numbers["проект"] = project_of(turns)
        print(json.dumps(numbers, ensure_ascii=False, indent=1))
        return 0
    if mode == "digest":
        try:
            limit = int(opt.get("max", 150000))
        except ValueError:
            print("--max ждёт число")
            return 2
        print(digest(target, limit))
        return 0
    if mode == "verdict" and len(args) > 2:
        return verdict(cfg, target, os.path.expanduser(args[2]), run_label(target, opt.get("run")))
    if mode == "tasks":
        return tasks(cfg, target)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
