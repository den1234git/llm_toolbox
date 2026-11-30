# -*- coding: utf-8 -*-
"""
text.py — 整える・変える・抜き出す・比べる道具（依存なし。ファイルではなく文を受け取る）。

  text_format   空白・改行・全角半角・重複行・並べ替えを整える
  convert       JSON ⇄ CSV ⇄ 表（Markdown）を変える
  text_extract  行の範囲・区切り・正規表現で抜き出す
  text_diff     2つの文の差を出す（unified diff と、足した行・消した行の数）
"""
from __future__ import annotations

import csv
import difflib
import io
import json
import re
import unicodedata

MAX_CHARS = 200_000


def _text(args, key="text") -> str:
    t = args.get(key)
    if not isinstance(t, str):
        raise ValueError(f"{key} を文字列で渡してください")
    if len(t) > MAX_CHARS:
        raise ValueError(f"{key} が長すぎます（上限 {MAX_CHARS} 文字）")
    return t


OPS = ("strip", "nfkc", "collapse_spaces", "drop_blank_lines", "squeeze_blank_lines",
       "dedupe_lines", "sort_lines", "lower", "upper", "crlf_to_lf")


def text_format(args):
    t = _text(args)
    ops = args.get("ops") or ["strip", "squeeze_blank_lines"]
    if isinstance(ops, str):
        ops = [ops]
    bad = [o for o in ops if o not in OPS]
    if bad:
        raise ValueError(f"知らない ops: {bad}（使えるもの: {', '.join(OPS)}）")
    for o in ops:
        if o == "crlf_to_lf":
            t = t.replace("\r\n", "\n").replace("\r", "\n")
        elif o == "nfkc":
            t = unicodedata.normalize("NFKC", t)        # 全角英数→半角、半角カナ→全角
        elif o == "strip":
            t = "\n".join(x.strip() for x in t.split("\n")).strip()
        elif o == "collapse_spaces":
            t = re.sub(r"[ \t\u3000]+", " ", t)
        elif o == "drop_blank_lines":
            t = "\n".join(x for x in t.split("\n") if x.strip())
        elif o == "squeeze_blank_lines":
            t = re.sub(r"\n\s*\n(\s*\n)+", "\n\n", t)
        elif o == "dedupe_lines":
            seen, out = set(), []
            for x in t.split("\n"):
                if x not in seen:
                    seen.add(x)
                    out.append(x)
            t = "\n".join(out)
        elif o == "sort_lines":
            t = "\n".join(sorted(t.split("\n")))
        elif o == "lower":
            t = t.lower()
        elif o == "upper":
            t = t.upper()
    return {"text": t, "ops": ops, "chars": len(t)}


# ── 変える ─────────────────────────────────────────────

def _rows_from(data, fmt: str) -> list[dict]:
    if fmt == "json":
        obj = json.loads(data) if isinstance(data, str) else data
        if isinstance(obj, dict):
            obj = [obj]
        if not isinstance(obj, list) or not all(isinstance(x, dict) for x in obj):
            raise ValueError("JSON はオブジェクトの並び（[{...}, {...}]）にしてください")
        return obj
    if fmt == "csv" or fmt == "tsv":
        rd = csv.DictReader(io.StringIO(data), delimiter="\t" if fmt == "tsv" else ",")
        return [dict(r) for r in rd]
    if fmt == "markdown":
        lines = [x.strip() for x in data.strip().splitlines() if x.strip().startswith("|")]
        if len(lines) < 2:
            raise ValueError("Markdown の表が見つかりません")
        cells = lambda x: [c.strip() for c in x.strip("|").split("|")]   # noqa: E731
        head = cells(lines[0])
        body = [cells(x) for x in lines[1:] if not re.fullmatch(r"\|?[\s:\-|]+\|?", x)]
        return [dict(zip(head, r)) for r in body]
    raise ValueError(f"知らない形式です: {fmt}（json / csv / tsv / markdown）")


def _rows_to(rows: list[dict], fmt: str) -> str:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    val = lambda v: "" if v is None else (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))  # noqa: E731
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=1)
    if fmt in ("csv", "tsv"):
        buf = io.StringIO()
        w = csv.writer(buf, delimiter="\t" if fmt == "tsv" else ",", lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([val(r.get(c)) for c in cols])
        return buf.getvalue()
    if fmt == "markdown":
        esc = lambda s: val(s).replace("|", "\\|").replace("\n", " ")  # noqa: E731
        out = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
        out += ["| " + " | ".join(esc(r.get(c)) for c in cols) + " |" for r in rows]
        return "\n".join(out)
    raise ValueError(f"知らない形式です: {fmt}（json / csv / tsv / markdown）")


def convert(args):
    src, dst = str(args.get("from", "")).lower(), str(args.get("to", "")).lower()
    data = args.get("data")
    if data is None and args.get("path"):
        from ._paths import resolve
        from .files import _read_text
        data, _ = _read_text(resolve(str(args["path"]), must_exist=True))
    if data is None:
        raise ValueError("data か path を渡してください")
    if isinstance(data, str) and len(data) > MAX_CHARS:
        raise ValueError(f"data が長すぎます（上限 {MAX_CHARS} 文字）")
    rows = _rows_from(data, src)
    return {"from": src, "to": dst, "rows": len(rows), "data": _rows_to(rows, dst)}


# ── 抜き出す・比べる ─────────────────────────────────────

def text_extract(args):
    t = _text(args)
    if "pattern" in args:
        rx = re.compile(str(args["pattern"]), re.M)
        found = [m.group(int(args.get("group", 0))) for m in rx.finditer(t)][:1000]
        return {"mode": "pattern", "count": len(found), "items": found}
    if "split" in args:
        parts = t.split(str(args["split"]) or "\n")
        return {"mode": "split", "count": len(parts), "items": parts[:1000]}
    lines = t.splitlines()
    a = max(1, int(args.get("start_line", 1)))
    b = int(args.get("end_line", len(lines)) or len(lines))
    return {"mode": "lines", "start_line": a, "end_line": min(b, len(lines)), "total_lines": len(lines),
            "text": "\n".join(lines[a - 1:b])}


def text_diff(args):
    a, b = _text(args, "a"), _text(args, "b")
    al, bl = a.splitlines(), b.splitlines()
    diff = list(difflib.unified_diff(al, bl, "a", "b", lineterm="", n=int(args.get("context", 2))))
    added = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
    return {"same": a == b, "added_lines": added, "removed_lines": removed,
            "ratio": round(difflib.SequenceMatcher(None, a, b).ratio(), 3), "diff": "\n".join(diff)[:20000]}


def register(registry) -> None:
    S = {"type": "string"}
    r = registry.register
    r("text_format", text_format, f"文を整える。args: text, ops(並び。{', '.join(OPS)})",
      input_schema={"type": "object", "properties": {"text": S, "ops": {"type": "array", "items": {"enum": list(OPS)}}},
                    "required": ["text"]},
      example={"text": "整えたい文", "ops": ["nfkc", "strip", "drop_blank_lines"]})
    r("convert", convert, "表の形式を変える。args: data か path(ファイル), from, to（json / csv / tsv / markdown）",
      input_schema={"type": "object", "properties": {"data": S, "path": S, "from": {"enum": ["json", "csv", "tsv", "markdown"]},
                                                     "to": {"enum": ["json", "csv", "tsv", "markdown"]}},
                    "required": ["from", "to"]},
      example={"path": "表.csv", "from": "csv", "to": "markdown"})
    r("text_extract", text_extract,
      "文から抜き出す。args: text と、pattern(正規表現) か split(区切り) か start_line/end_line のどれか",
      input_schema={"type": "object", "properties": {"text": S, "pattern": S, "group": {"type": "integer"}, "split": S,
                                                     "start_line": {"type": "integer"}, "end_line": {"type": "integer"}},
                    "required": ["text"]},
      example={"text": "電話 03-1234-5678", "pattern": r"\d{2,4}-\d{2,4}-\d{4}"})
    r("text_diff", text_diff, "2つの文の差を出す。args: a, b",
      input_schema={"type": "object", "properties": {"a": S, "b": S}, "required": ["a", "b"]},
      example={"a": "前の文", "b": "後の文"})
