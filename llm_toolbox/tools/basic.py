# -*- coding: utf-8 -*-
"""
basic.py — どの家でも要る小さな道具（計算・数える）。依存なし。

小さいモデルが苦手な「計算」「日付」「数える」を、コードに任せるための道具。
  calc        四則演算・べき・剰余・丸め（式を安全に読む。eval は使わない）
  date_calc   日付の差、日付に日数を足す、曜日
  count_text  文字数・行数・単語数・バイト数
"""
from __future__ import annotations

import ast
import datetime
import math
import operator
import re

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"abs": abs, "round": round, "min": min, "max": max, "sqrt": math.sqrt,
          "floor": math.floor, "ceil": math.ceil}
_CONSTS = {"pi": math.pi, "e": math.e}
MAX_EXPR = 200
MAX_POW = 1000


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow):
            if abs(b) > MAX_POW:
                raise ValueError(f"べき乗の指数が大きすぎます（上限 {MAX_POW}）")
            if isinstance(a, int) and a.bit_length() * abs(b) > 100_000:
                raise ValueError("答えが大きくなりすぎます")
        return _BIN[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS
            and not node.keywords):
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError(f"使えない書き方です: {ast.dump(node)[:80]}")


def calc(args):
    expr = str(args.get("expr", "")).strip()
    if not expr:
        raise ValueError("expr が空です")
    if len(expr) > MAX_EXPR:
        raise ValueError(f"式が長すぎます（上限 {MAX_EXPR} 文字）")
    expr = expr.translate(str.maketrans("０１２３４５６７８９＋－×÷（）", "0123456789+-*/()"))
    expr = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", expr)     # 1,000 の区切りだけ外す（関数の引数の , は残す）
    v = _eval(ast.parse(expr, mode="eval"))
    if isinstance(v, float):
        v = round(v, 10)                   # 1280*37*1.1 = 52096.00000000001 のような端数を落とす
        if v.is_integer() and abs(v) < 1e15:
            v = int(v)
    return {"expr": expr, "value": v}


_WEEK_JA = "月火水木金土日"


def _date(s):
    s = str(s).strip()
    if s in ("today", "今日"):
        return datetime.date.today()
    m = re.fullmatch(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?", s)
    if not m:
        raise ValueError(f"日付は YYYY-MM-DD で渡してください: {s}")
    return datetime.date(int(m[1]), int(m[2]), int(m[3]))


def _info(d: datetime.date) -> dict:
    return {"date": d.isoformat(), "weekday": d.strftime("%A"), "weekday_ja": _WEEK_JA[d.weekday()]}


def date_calc(args):
    """{"from": "2026-11-30", "to": "2026-12-25"} → 差の日数 / {"from": ..., "add_days": 10} → その日。"""
    a = _date(args.get("from", "today"))
    if "to" in args:
        b = _date(args["to"])
        return {"from": _info(a), "to": _info(b), "days": (b - a).days}
    if "add_days" in args:
        return {"from": _info(a), "add_days": int(args["add_days"]),
                "result": _info(a + datetime.timedelta(days=int(args["add_days"])))}
    return _info(a)


def count_text(args):
    t = args.get("text")
    if not isinstance(t, str):
        raise ValueError("text を文字列で渡してください")
    return {"chars": len(t), "chars_no_space": len(re.sub(r"\s", "", t)),
            "lines": len(t.splitlines()) if t else 0, "words": len(t.split()),
            "bytes_utf8": len(t.encode("utf-8"))}


def register(registry) -> None:
    registry.register("calc", calc, "式を計算する（+ - * / // % ** と abs round min max sqrt floor ceil, pi e）。args: expr",
                      input_schema={"type": "object", "properties": {"expr": {"type": "string"}}, "required": ["expr"]},
                      example={"expr": "1280 * 37 * 1.1"})
    registry.register("date_calc", date_calc,
                      "日付の計算。args: from(YYYY-MM-DD/today), to(差を出す) か add_days(足す)。曜日も返す",
                      input_schema={"type": "object", "properties": {
                          "from": {"type": "string"}, "to": {"type": "string"}, "add_days": {"type": "integer"}}},
                      example={"from": "2026-11-30", "to": "2026-12-25"})
    registry.register("count_text", count_text, "文字数・行数・単語数・バイト数を数える。args: text",
                      input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
                      example={"text": "数えたい文"})
