# -*- coding: utf-8 -*-
"""
adapter.py — モデルの言葉を道具の呼び出しに変える配線。

モデルは道具を直接触らない。モデルが決まった形の JSON を書いたら、ここで拾って
registry.call_tool に渡し、結果を短い文にして返す。

小さいモデルで試して分かったこと（2026-11-30）:
  - 道具の結果だけを返すと、元の問いを見失う → 続きの文には毎回、元の問いとこれまでの結果を入れる
  - 引数の形が見えないと、ありもしない引数を作る → 一覧に道具ごとの呼び方の見本を出す
  - 道具を使いすぎる → 「要らなければ道具を使わずに答える」を添える
"""
from __future__ import annotations

import json
import re
from typing import Callable

from .registry import call_tool, tools, usable_tools

RESULT_LIMIT = 2000

FORMAT_HINT = (
    "道具を使う時は、他の文を書かずに、上の見本と同じ形のJSONを1つだけ書いてください。\n"
    "計算・日付・曜日・文字数・ファイルの中身は、自分で数えたり思い出したりせず、必ず道具を使ってください。\n"
    "それ以外の、知っていること・考えれば分かることには、道具を使わずにそのまま答えてください。"
)


def _example_value(spec: dict):
    if "example" in spec:
        return spec["example"]
    if "enum" in spec:
        return spec["enum"][0]
    return {"string": "…", "integer": 1, "number": 1, "boolean": True,
            "array": [], "object": {}}.get(spec.get("type"), "…")


def example_call(t: dict) -> dict:
    """道具の呼び方の見本。登録の example が無ければ inputSchema から作る。"""
    if t.get("example") is not None:
        args = t["example"]
    else:
        schema = t.get("input_schema") or {}
        props = schema.get("properties") or {}
        req = schema.get("required") or list(props)
        args = {k: _example_value(props[k]) for k in props if k in req}
    return {"tool": t["name"], "args": args}


def _pick(only=None) -> dict:
    all_tools = usable_tools()
    if not only:
        return all_tools
    return {k: v for k, v in all_tools.items() if k in set(only)}


def tools_text(only=None) -> str:
    """道具の一覧と呼び方の見本。only に名前の並びを渡すと、その道具だけを見せる（小さいモデル向け）。"""
    lines = ["使える道具（見本の形のまま、値だけを入れ替えて使います）："]
    for name, t in _pick(only).items():
        lines.append(f"- {name}：{t['description']}")
        lines.append("  見本: " + json.dumps(example_call(t), ensure_ascii=False))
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


def run_tool_request(caller: str, text: str, only=None):
    req = extract_tool_request(text)
    if req is None:
        return None
    tool, args = req
    if only and tool not in set(only):
        return f"道具 {tool} は今は使えません。使える道具の名前：" + ", ".join(only)
    r = call_tool(caller, tool, args)
    if r.get("ok"):
        out = f"道具 {tool} の結果：\n" + json.dumps(r["result"], ensure_ascii=False)
    else:
        out = f"道具 {tool} は使えませんでした。\nエラー：" + str(r.get("error"))
        t = tools().get(tool)
        if t is not None:
            out += "\n正しい呼び方の見本：" + json.dumps(example_call(t), ensure_ascii=False)
        else:
            out += "\n使える道具の名前：" + ", ".join(tools())
    if len(out) > RESULT_LIMIT:
        out = out[:RESULT_LIMIT] + "\n（結果が長いので途中まで）"
    return out


def chat_with_tools(caller: str, ask_func: Callable[[str], str], prompt: str, max_rounds: int = 3,
                    only=None, require_tool: bool = False) -> str:
    """ask_func(文) -> 返事 を使って、道具の結果を返しながら最大 max_rounds 回まで続ける。
    - 続きの文には、毎回 元の問い と これまでの道具の結果 を入れる（小さいモデルが問いを見失わないように）
    - 同じ呼び出しを繰り返したら、道具は呼ばずに「結果はもう上にある」と返す
    - only に道具の名前の並びを渡すと、その道具だけを見せて使わせる
      only="auto" なら、問いの言葉から道具を絞る（picker.py）。1つも当たらなければ道具なしで答えさせる
    - require_tool=True なら、道具を1度も使わずに出した答えは受け取らず、1回だけ使うよう言い直す
      （試験で、3B のモデルが画面を開きもせずに「クリア」と答えた。できたふりを通さないため）"""
    if only == "auto":
        from .picker import pick
        only = pick(prompt)
        if not only:
            return ask_func(prompt)
    results: list[str] = []
    seen: dict[str, str] = {}
    current = prompt + "\n\n" + tools_text(only)
    last = ""
    nudged = False
    for _ in range(max_rounds + 1):
        last = ask_func(current)
        req = extract_tool_request(last)
        if req is None:
            if require_tool and not seen and not nudged:
                nudged = True
                current = (f"元の問い：\n{prompt}\n\nあなたはまだ道具を1度も使っていません。"
                           "この問いは、道具を使って確かめないと答えられません。"
                           "次の見本の形の JSON を1つだけ書いて、道具を使ってください。\n\n" + tools_text(only))
                continue
            return last
        sig = json.dumps(req, ensure_ascii=False, sort_keys=True)
        if sig in seen:
            note = (f"道具 {req[0]} を同じ引数でもう一度呼んでいます。結果はもう上にあります。"
                    "その結果を使って、元の問いへの答えを文で書いてください。")
            if note not in results:
                results.append(note)
        else:
            seen[sig] = run_tool_request(caller, last, only)
            results.append(seen[sig])
        current = (
            f"元の問い：\n{prompt}\n\n"
            "これまでに使った道具の結果：\n" + "\n\n".join(results) + "\n\n"
            "この結果を使って、元の問いに、問いと同じ言葉（日本語の問いなら日本語）で答えてください。"
            "結果の JSON を写すのではなく、問いに合わせた文で書いてください。\n"
            "まだ別の道具が要るときだけ、次の見本の形の JSON を1つだけ書いてください。\n\n" + tools_text(only)
        )
    return last
