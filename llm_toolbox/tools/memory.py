# -*- coding: utf-8 -*-
"""
memory.py — 長期メモと記録の検索（依存なし）。

メモは data_dir/memory/notes.jsonl に足していく（書き換えない。同じ key は新しい物が勝つ）。
メモは呼んだ者（caller）の物。shared: true で書いた物は全員が読める。
  memo_write   key と text を書く（tags 任意）。forget: true でその key を忘れる（記録は残る）
  memo_read    key で読む
  memo_search  言葉で探す（自分の物と共有の物。all: true で全員の物）
  log_search   道具の呼び出し記録（tool_log.jsonl）を、道具・呼んだ者・成否・日付で探す
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from .. import config
from ..registry import current_caller

MAX_TEXT = 20_000
SHARED = "_shared"


def _path() -> Path:
    d = config.data_dir("memory")
    d.mkdir(parents=True, exist_ok=True)
    return d / "notes.jsonl"


def _all() -> dict[tuple[str, str], dict]:
    latest: dict[tuple[str, str], dict] = {}
    p = _path()
    if p.exists():
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                latest[(e["owner"], e["key"])] = e
    return {k: v for k, v in latest.items() if not v.get("forgotten")}


def _key(args) -> str:
    k = args.get("key")
    if not isinstance(k, str) or not k.strip():
        raise ValueError("key が空です")
    return k.strip()[:200]


def memo_write(args):
    key = _key(args)
    owner = SHARED if args.get("shared") else current_caller.get()
    e = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "owner": owner, "key": key}
    if args.get("forget"):
        e["forgotten"] = True
    else:
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text が空です")
        if len(text) > MAX_TEXT:
            raise ValueError(f"text が長すぎます（上限 {MAX_TEXT} 文字）")
        tags = args.get("tags") or []
        e.update(text=text, tags=[str(t) for t in (tags if isinstance(tags, list) else [tags])][:20])
    with open(_path(), "a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return {"key": key, "owner": owner, "status": "forgotten" if e.get("forgotten") else "saved"}


def memo_read(args):
    key = _key(args)
    notes = _all()
    me = current_caller.get()
    e = notes.get((me, key)) or notes.get((SHARED, key))
    if not e:
        return {"key": key, "found": False}
    return {"key": key, "found": True, "owner": e["owner"], "time": e["time"], "text": e["text"], "tags": e.get("tags", [])}


def memo_search(args):
    q = str(args.get("query") or "").strip().lower()
    me = current_caller.get()
    tag = args.get("tag")
    hits = []
    for (owner, key), e in sorted(_all().items(), key=lambda kv: kv[1]["time"], reverse=True):
        if not args.get("all") and owner not in (me, SHARED):
            continue
        if tag and tag not in e.get("tags", []):
            continue
        hay = (key + "\n" + e.get("text", "") + "\n" + " ".join(e.get("tags", []))).lower()
        if q and q not in hay:
            continue
        hits.append({"key": key, "owner": owner, "time": e["time"], "tags": e.get("tags", []),
                     "text": e.get("text", "")[:300]})
        if len(hits) >= int(args.get("max_hits", 50)):
            break
    return {"query": q, "count": len(hits), "hits": hits}


def log_search(args):
    p = config.data_dir() / "tool_log.jsonl"
    rows = []
    if p.exists():
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    want = {k: args[k] for k in ("tool", "caller") if args.get(k)}
    if "ok" in args:
        want["ok"] = bool(args["ok"])
    since = str(args.get("since") or "")
    hits = [r for r in reversed(rows)
            if all(r.get(k) == v for k, v in want.items()) and (not since or r.get("time", "") >= since)]
    cap = int(args.get("max_hits", 50))
    return {"count": len(hits), "hits": hits[:cap], "more": len(hits) > cap}


def register(registry) -> None:
    S = {"type": "string"}
    B = {"type": "boolean"}
    r = registry.register
    r("memo_write", memo_write, "長期メモを書く（同じ key は上書き）。args: key, text, tags(任意), shared(任意), forget(任意)",
      input_schema={"type": "object", "properties": {"key": S, "text": S, "tags": {"type": "array", "items": S},
                                                     "shared": B, "forget": B}, "required": ["key"]},
      example={"key": "覚えたいこと", "text": "中身", "tags": ["仕事"]})
    r("memo_read", memo_read, "長期メモを key で読む。args: key",
      input_schema={"type": "object", "properties": {"key": S}, "required": ["key"]}, example={"key": "覚えたいこと"})
    r("memo_search", memo_search, "長期メモを言葉やタグで探す。args: query, tag(任意)",
      input_schema={"type": "object", "properties": {"query": S, "tag": S, "all": B}, "required": ["query"]},
      example={"query": "探したい言葉"})
    r("log_search", log_search, "道具の呼び出し記録を探す。args: tool(任意), caller(任意), ok(任意), since(任意 YYYY-MM-DD)",
      input_schema={"type": "object", "properties": {"tool": S, "caller": S, "ok": B, "since": S}},
      example={"tool": "calc", "since": "2026-11-30"})
