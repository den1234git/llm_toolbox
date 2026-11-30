# -*- coding: utf-8 -*-
"""
adapter.py — モデルの言葉を道具の呼び出しに変える配線。

モデルは道具を直接触らない。モデルが決まった形の JSON を書いたら、ここで拾って
registry.call_tool に渡し、結果を短い文にして返す。
"""
from __future__ import annotations

import json
import re
from typing import Callable

from .registry import call_tool, tools

RESULT_LIMIT = 2000

FORMAT_HINT = (
    "道具を使いたい時は、他の文を書かずに、次の形のJSONだけを書いてください。\n"
    '{"tool": "道具の名前", "args": {引数}}'
)


def tools_text() -> str:
    lines = ["使える道具："]
    for name, t in tools().items():
        lines.append(f"- {name}：{t['description']}")
    lines += ["", FORMAT_HINT]
    return "\n".join(lines)


def extract_tool_request(text: str):
    """文の中から {"tool": ..., "args": {...}} を1つ探す。無ければ None。"""
    if not text:
        return None
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    for cand in blocks + [text]:
        start = cand.find("{")
        while start != -1:
            try:
                obj, _ = json.JSONDecoder().raw_decode(cand[start:])
                if isinstance(obj, dict) and "tool" in obj:
                    args = obj.get("args") or {}
                    return str(obj["tool"]), (args if isinstance(args, dict) else {})
            except Exception:
                pass
            start = cand.find("{", start + 1)
    return None


def run_tool_request(caller: str, text: str):
    req = extract_tool_request(text)
    if req is None:
        return None
    tool, args = req
    r = call_tool(caller, tool, args)
    if r.get("ok"):
        out = f"道具 {tool} の結果：\n" + json.dumps(r["result"], ensure_ascii=False)
    else:
        out = f"道具 {tool} は使えませんでした。\nエラー：" + str(r.get("error"))
    if len(out) > RESULT_LIMIT:
        out = out[:RESULT_LIMIT] + "\n（結果が長いので途中まで）"
    return out


def chat_with_tools(caller: str, ask_func: Callable[[str], str], prompt: str, max_rounds: int = 3) -> str:
    """ask_func(文) -> 返事 を使って、道具の結果を返しながら最大 max_rounds 回まで続ける。"""
    current = prompt + "\n\n" + tools_text()
    last = ""
    for _ in range(max_rounds + 1):
        last = ask_func(current)
        result_text = run_tool_request(caller, last)
        if result_text is None:
            return last
        current = ("道具の結果が返ってきました。\n" + result_text + "\n\n"
                   "この結果を踏まえて、続けてください。まだ道具が必要なら同じ形のJSONだけを、"
                   "終わりなら最終的な答えを書いてください。")
    return last
