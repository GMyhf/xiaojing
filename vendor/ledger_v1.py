# -*- coding: utf-8 -*-
"""账本（契约 §9 / §9.1）。独立存放，不塞进记忆库；单写者 + 只追加。

四类：events / desire / mood / decisions，按天 jsonl。
"裁"在这里不存在——只追加，状态变更靠新行，回退 = 删文件。
"""
import json, os, time, datetime, errno, hashlib

ROOT = os.environ.get("LEDGER_ROOT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ledger")   # 自测用 LEDGER_ROOT 换到临时目录
LOCK = os.path.join(ROOT, ".ledger.lock")
KINDS = ("events", "desire", "mood", "decisions", "episode")
DESIRE_STATES = ("fresh", "holding", "pushing", "drop")
FORBIDDEN_STATE = {"done", "checked", "完成", "打勾"}


def _now():
    return time.time()


def _day(ts=None):
    return datetime.datetime.fromtimestamp(ts or _now()).strftime("%Y-%m-%d")


def _locked(timeout=3.0):
    """与 pet_mode 同样的口径：O_EXCL 自建锁 + 陈旧锁抢占，绝不无锁读写。"""
    start = _now()
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        except OSError as e:
            if e.errno != errno.EEXIST:
                return False
            try:
                if _now() - os.path.getmtime(LOCK) > 10:
                    os.remove(LOCK)
                    continue
            except OSError:
                pass
            if _now() - start > timeout:
                return False
            time.sleep(0.05)


def _unlock():
    try:
        os.remove(LOCK)
    except OSError:
        pass


def path(kind, day=None):
    return os.path.join(ROOT, "%s-%s.jsonl" % (kind, day or _day()))


# ── 事件身份（2026-11-29，v3 连接篇 A 阶段） ─────────────────────────────
# 同一事件被小时任务重扫时不再新增一行；links/episode 只引用 event_ref。
# 新事件：event_id = ev-<sha1(op|at|内容|来源)[:12]>；旧事件用 legacy:<sha1> 现算。
# 没有 at/her_ts 或没有可辨认文本的事件不造 id——宁可 null，不猜。
_ID_INDEX = {}   # day -> (size, set(event_id))


def _event_text(rec):
    for k in ("verbatim", "her_quote", "text", "quote", "head", "source_line", "raw", "note"):
        v = rec.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return ""


def _event_content(rec):
    """身份只认事件本身；answered_by 变化要能产生新状态行。"""
    base = _event_text(rec)
    op = str(rec.get("op") or "")
    if op == "ignored":
        base += "|" + str(rec.get("answered_by"))
    elif op == "inbound":
        base += "|" + str(rec.get("sid")) + "|" + str(rec.get("chars"))
    else:
        base += "|" + str(rec.get("source_turn") or rec.get("sid") or "")
    return base


def _at_of(rec):
    at = rec.get("at")
    return rec.get("her_ts") if at is None else at


def _computed_event_id(rec):
    op = str(rec.get("op") or "").strip()
    at = _at_of(rec)
    content = _event_content(rec)
    if not op or at is None or not content.strip("|"):
        return None
    try:
        at_s = "%.3f" % float(at)
    except (TypeError, ValueError):
        at_s = str(at)
    src = str(rec.get("source") or rec.get("channel") or rec.get("trigger") or "unknown")
    raw = "%s|%s|%s|%s" % (op, at_s, content, src)
    return "ev-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _legacy_ref(rec):
    """旧事件没有 event_id：同口径现算确定性引用，供 links/episode 用。"""
    op = str(rec.get("op") or "").strip()
    at = _at_of(rec)
    content = _event_content(rec)
    if not op or at is None or not content.strip("|"):
        return None
    try:
        at_s = "%.3f" % float(at)
    except (TypeError, ValueError):
        at_s = str(at)
    raw = "%s|%s|%s" % (op, at_s, content)
    return "legacy:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def event_ref(rec):
    return rec.get("event_id") or _legacy_ref(rec)


def _known_ids(day):
    p = path("events", day)
    try:
        size = os.path.getsize(p)
    except OSError:
        size = -1
    hit = _ID_INDEX.get(day)
    if hit and hit[0] == size:
        return hit[1]
    ids = set()
    if size > 0:
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if o.get("event_id"):
                    ids.add(o["event_id"])
    _ID_INDEX[day] = (size, ids)
    return ids


def append(kind, event, day=None):
    """写一条。event 里别放 secrets；这里是数据不是指令。"""
    if kind not in KINDS:
        raise ValueError("账本类别不认识：%s" % kind)
    rec = dict(event or {})
    rec.setdefault("ts", _now())
    # 传进来的 day 必须真的决定落到哪份文件：以前这行只看 `rec["ts"]`（=此刻），
    # day 参数是个**没人读的摆设**，于是 event_sources 按"事件哪天"归档的写法全部落进今天那份，
    # 我在契约里写的"按事件那天分文件"在机器上其实是假的（11-26 11:4x 现场核出来）。
    rec.setdefault("day", day or _day(rec["ts"]))
    rec.setdefault("kind", kind)
    if kind == "events":
        eid = rec.get("event_id") or _computed_event_id(rec)
        if eid:
            rec["event_id"] = eid
    os.makedirs(ROOT, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n"
    got = _locked()
    try:
        if kind == "events" and rec.get("event_id") \
                and rec["event_id"] in _known_ids(rec["day"]):
            return rec   # 同一事件重扫：不新增行
        with open(path(kind, rec["day"]), "a", encoding="utf-8", newline="\n") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        if kind == "events" and rec.get("event_id"):
            hit = _ID_INDEX.get(rec["day"])
            if hit:
                _ID_INDEX[rec["day"]] = (
                    hit[0] + len(line.encode("utf-8")), hit[1] | {rec["event_id"]})
    finally:
        if got:
            _unlock()
    return rec


def read(kind, day=None, limit=None):
    p = path(kind, day)
    if not os.path.exists(p):
        return []
    rows = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                rows.append({"_broken": line[:200], "kind": kind})
    return rows[-limit:] if limit else rows


def days_back(n=7, kind="desire"):
    out = []
    today = datetime.date.today()
    for i in range(n):
        d = (today - datetime.timedelta(days=i)).strftime("%Y-%m-%d")
        out.extend(read(kind, d))
    return out


# ── 念头（§6） ───────────────────────────────────────────────────────────────

def new_desire(arose_from, quote, object_ref, provenance, kind_note="wish",
               tier="ledger_only", evidence=None):
    """出生三问（§2.5/§6.2）：缺物件就不写。脚本只存原话，不改写不命名。

    object_ref 必须是"可核对的物件"（店名/一句没说完的话/一个还没查的数），
    形容词不算——由调用方负责，这里只做长度与形状检查，不做语义判断。
    `tier` 是她 2026-11-27 定的两条线：ledger_only（①+②）/ drive（再加③+④）。
    drive 缺③或④里任何一条 → 自动降回 ledger_only，绝不凭一个字段就驱动。
    """
    if not object_ref or len(str(object_ref).strip()) < 2:
        return None
    if not quote:
        return None
    evidence = evidence or {}
    if tier not in ("ledger_only", "drive"):
        tier = "ledger_only"
    if tier == "drive" and not (evidence.get("step_quote") and evidence.get("receipt_quote")):
        tier = "ledger_only"
    # 四级阶梯（影子）：只记等级，不驱动；不明就留空，不替她升。
    level = evidence.get("level") if evidence.get("level") in ("L1", "L2", "L3", "L4") else None
    level_quote = (evidence.get("level_quote") or None) if level else None
    if tier == "ledger_only" and level not in (None, "L1"):
        level, level_quote = "L1", None   # ③④ 不齐，等级不许越过账本线
    did = "d-%s-%d" % (datetime.datetime.now().strftime("%Y%m%d%H%M%S"), int(_now() * 1000) % 1000)
    return append("desire", {
        "op": "born",
        "desire_id": did,
        "arose_from": arose_from,
        "quote": quote,
        "object_ref": str(object_ref).strip(),
        "provenance": provenance,
        "desire_kind": kind_note,
        "tier": tier,
        "level": level,
        "level_quote": level_quote,
        "step_quote": evidence.get("step_quote") or None,
        "receipt_quote": evidence.get("receipt_quote") or None,
        "state": "fresh",
        "seen_count": 1,
        "external_touch_count": 0,
        "started_at": _now(),
        "last_progress": None,
        "her_call": None,
        "receipt": None,
    })


def touch(desire_id, by, state=None, receipt=None, her_call=None, note=None,
          tier=None):
    """外部事件才配计数（§6.3 反刍防护 1/2）。by='self' 不升 seen_count。"""
    ev = {"op": "touch", "desire_id": desire_id, "by": by, "ts": _now()}
    if state:
        ev["state"] = state
    if receipt:
        ev["receipt"] = receipt
    if her_call:
        ev["her_call"] = her_call
    if note:
        ev["note"] = note
    if tier:
        ev["tier"] = tier
    return append("desire", ev)


def open_receipts(day_span=14):
    """§9.1：标成"推进"却没有回执路径的念头 = 违规，报表要能揪出来。"""
    latest = {}
    for rec in days_back(day_span, "desire"):
        did = rec.get("desire_id")
        if not did:
            continue
        latest.setdefault(did, []).append(rec)
    bad = []
    for did, recs in latest.items():
        recs.sort(key=lambda r: r.get("ts", 0))
        merged = dict(recs[-1])
        for r in recs:
            for k, v in r.items():
                if v is not None:
                    merged[k] = v
        has_receipt = merged.get("receipt") or merged.get("receipt_quote")
        if (merged.get("state") == "pushing" or merged.get("tier") == "drive") \
                and not has_receipt:
            bad.append(merged)
    return bad


def forbidden_state_hits(day_span=30):
    """判据 §11：账本里出现 done/勾选 的次数必须 = 0。"""
    n = 0
    for rec in days_back(day_span, "desire"):
        st = str(rec.get("state") or "").lower()
        if st in FORBIDDEN_STATE:
            n += 1
    return n


def sources_seen(day=None):
    """§8.2 她能看到：今天哪些来源往她脑子里塞过东西（名字 + 条数，不给全文）。"""
    out = {}
    for rec in read("events", day):
        if rec.get("direction") != "in":
            continue
        src = rec.get("source") or "?"
        out[src] = out.get(src, 0) + 1
    return out


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    if cmd == "stats":
        for k in KINDS:
            rows = read(k)
            print("%-9s 今天 %d 条  %s" % (k, len(rows), path(k)))
        print("未配回执的『推进』念头：%d 条" % len(open_receipts()))
        print("出现 done/勾选 的次数（必须 0）：%d" % forbidden_state_hits())
        print("今天塞进她脑子的来源：%s" % sources_seen())
    else:
        print("用法：python ledger_v1.py stats")
