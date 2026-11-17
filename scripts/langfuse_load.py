"""Перекладывает записи разговоров Claude Code (jsonl) в локальный Langfuse.
   python3 load.py <папка проекта в ~/.claude/projects> <метка прогона>"""
import base64, glob, json, os, re, sys, urllib.request, uuid, hashlib
env = dict(l.strip().split("=", 1) for l in open(os.path.expanduser("~/Downloads/langfuse-proba/.env")) if "=" in l)
AUTH = base64.b64encode(f"{env['LANGFUSE_INIT_PROJECT_PUBLIC_KEY']}:{env['LANGFUSE_INIT_PROJECT_SECRET_KEY']}".encode()).decode()
URL = "http://localhost:3000/api/public/ingestion"
MAX = 6000
SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{4})[A-Za-z0-9_-]{16,}")
def cut(v):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = SECRET.sub(r"\1…скрыто", s)
    return s if len(s) <= MAX else s[:MAX] + f"… [ещё {len(s)-MAX} знаков]"
def uid(*p): return hashlib.md5("|".join(p).encode()).hexdigest()
import datetime
URL = "http://localhost:3000/api/public/otel/v1/traces"
batch, sent, errs = [], 0, 0
def ns(ts): return str(int(datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1e9))
def attr(d): return [{"key": k, "value": ({"stringValue": v} if isinstance(v, str) else {"arrayValue": {"values": [{"stringValue": x} for x in v]}})} for k, v in d.items() if v not in (None, "", [])]
CTX = {}
def span(trace, sid, parent, name, start, end, attrs):
    global batch
    attrs = {**CTX, **attrs}
    if ns(end) < ns(start): end = start
    batch.append({"traceId": trace, "spanId": sid, **({"parentSpanId": parent} if parent else {}), "name": name, "kind": 1,
                  "startTimeUnixNano": ns(start), "endTimeUnixNano": ns(end), "attributes": attr(attrs)})
    if len(batch) >= 100: flush()
def flush():
    global batch, sent, errs
    if not batch: return
    body = {"resourceSpans": [{"resource": {"attributes": attr({"service.name": "provodnik"})}, "scopeSpans": [{"scope": {"name": "provodnik-loader"}, "spans": batch}]}]}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Authorization": "Basic " + AUTH, "Content-Type": "application/json", "x-langfuse-ingestion-version": "4"})
    try:
        urllib.request.urlopen(req, timeout=120).read(); sent += len(batch)
    except Exception as e:
        errs += len(batch); print("сбой:", str(e)[:200], getattr(e, "read", lambda: b"")()[:300])
    batch = []
def text_of(content):
    if isinstance(content, str): return content
    return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
def load(path, session, run, agent=None):
    rows = []
    for line in open(path):
        try: rows.append(json.loads(line))
        except ValueError: pass
    results = {}
    for d in rows:
        c = (d.get("message") or {}).get("content")
        if d.get("type") == "user" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    results[b.get("tool_use_id")] = (b.get("content"), d.get("timestamp"), b.get("is_error"))
    turn, seen, cur = 0, set(), None
    def close():
        if cur: span(cur["t"], cur["root"], None, cur["name"], cur["start"], cur["end"], cur["a"])
    for d in rows:
        ts, m = d.get("timestamp"), d.get("message") or {}
        if not ts: continue
        c = m.get("content")
        is_prompt = d.get("type") == "user" and not d.get("isMeta") and (isinstance(c, str) or (isinstance(c, list) and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)))
        if is_prompt or cur is None:
            close(); turn += 1
            name = (f"агент {agent}" if agent else "ход") + f" {turn}"
            cur = {"t": uid(path, str(turn)), "root": uid(path, "r", str(turn))[:16], "name": name, "start": ts, "end": ts, "out": "",
                   "a": {"langfuse.trace.name": name, "langfuse.session.id": session, "langfuse.trace.tags": [run] + (["субагент"] if agent else []),
                         "langfuse.observation.input": cut(text_of(c)) if is_prompt else None,
                         "langfuse.trace.metadata.run": run, "langfuse.trace.metadata.cwd": d.get("cwd"), "langfuse.trace.metadata.branch": d.get("gitBranch"),
                         "langfuse.version": d.get("version")}}
        CTX.clear(); CTX.update({k: cur["a"][k] for k in ("langfuse.trace.name", "langfuse.session.id", "langfuse.trace.tags", "langfuse.trace.metadata.run")})
        cur["end"] = max(cur["end"], ts)
        if d.get("type") != "assistant" or not isinstance(c, list): continue
        mid = m.get("id") or d.get("uuid")
        gen = uid(path, mid)[:16]
        u = m.get("usage") or {}
        t = text_of(c)
        if t: cur["a"]["langfuse.observation.output"] = cut(t)
        if mid not in seen:
            seen.add(mid)
            span(cur["t"], gen, cur["root"], "ответ модели", ts, ts, {"langfuse.observation.type": "generation",
                 "langfuse.observation.model.name": m.get("model"), "langfuse.observation.output": cut(t) if t else None,
                 "langfuse.observation.usage_details": json.dumps({"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                     "input_cache_read": u.get("cache_read_input_tokens", 0), "input_cache_creation": u.get("cache_creation_input_tokens", 0)})})
        for b in c:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                out, end, bad = results.get(b["id"], (None, ts, None))
                cur["end"] = max(cur["end"], end or ts)
                span(cur["t"], uid(path, b["id"])[:16], gen, b.get("name") or "tool", ts, end or ts, {"langfuse.observation.type": "tool",
                     "langfuse.observation.input": cut(b.get("input")), "langfuse.observation.output": cut(out) if out is not None else None,
                     "langfuse.observation.level": "ERROR" if bad else None})
    close()
    return turn
proj, run = sys.argv[1], sys.argv[2]
for f in sorted(glob.glob(os.path.join(proj, "*.jsonl")), key=os.path.getmtime):
    sid = run + "-" + os.path.basename(f)[:8]
    n = load(f, sid, run)
    subs = glob.glob(f[:-6] + "/subagents/*.jsonl")
    for s in subs:
        meta = s[:-6] + ".meta.json"
        kind = json.load(open(meta)).get("agentType", "") if os.path.exists(meta) else ""
        load(s, sid, run, kind or os.path.basename(s)[6:14])
    print(sid, "ходов", n, "субагентов", len(subs))
flush(); print("отправлено", sent, "ошибок", errs)
