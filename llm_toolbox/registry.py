# -*- coding: utf-8 -*-
"""
registry.py — 道具の登録と受け口（箱の芯）。

決まり:
  - 登録された道具だけが使える。任意のコードを実行する万能道具は入れない。
  - 道具は JSON（dict）を1つ受け取り、JSON にできる値を1つ返す。画面なし・1回呼び出し。
  - 呼び出しはすべて記録する（tool_log.jsonl）。本文は残さず、呼んだ者・道具名・引数の名前・成否・秒数だけ。
  - 道具の説明は MCP の tools/list に寄せた形（name / description / inputSchema）でも出せる。
  - gpu_mib を書いた道具は、設定の gpu.enabled が true なら GPU の順番（gpu_lock.exclusive）に入ってから動く。

家の道具の足し方（差し口）:
  設定の "plugins" にモジュール名を書く。そのモジュールに register(registry) を置き、
  その中で registry.register(...) を呼ぶ。箱のコードは書き換えない。

プログラムから:
  from llm_toolbox import call_tool
  r = call_tool("agent-a", "count_text", {"text": "こんにちは"})
  # r = {"ok": True, "result": ...} / {"ok": False, "error": "..."}
"""
from __future__ import annotations

import contextvars
import importlib
import json
import sys
import threading
import time
from typing import Callable

from . import config

_TOOLS: dict[str, dict] = {}
# 今の呼び出しの「呼んだ者」。記憶の道具などが、誰の物かを決めるのに使う。
current_caller: contextvars.ContextVar[str] = contextvars.ContextVar("current_caller", default="anonymous")
_loaded = False
_lock = threading.Lock()


def register(name: str, func: Callable[[dict], object], description: str, *,
             input_schema: dict | None = None, gpu_mib: int = 0, example: dict | None = None,
             keywords: list[str] | None = None, setup: str | None = None, replace: bool = False) -> None:
    """道具を1つ登録する。同じ名前は replace=True のときだけ上書きする。
    example は呼び方の見本の args（モデルに見せる）。無ければ input_schema から作る。
    keywords は問いから道具を絞るときの手がかりの言葉（picker.py）。
    setup に文を渡すと「未設定」の差し口として登録する。一覧には残るが、呼ぶと setup の文を返すだけで何もしない
    （重いエンジンは家が選んで足す。何を足せば使えるかを、モデルにも人にも文で伝える）。"""
    if not name or not isinstance(name, str):
        raise ValueError("道具の名前が空です")
    if name in _TOOLS and not replace:
        raise ValueError(f"同じ名前の道具がもうあります: {name}")
    _TOOLS[name] = {
        "name": name, "func": func, "description": description,
        "input_schema": input_schema or {"type": "object"},
        "gpu_mib": int(gpu_mib or 0),
        "example": example,
        "keywords": list(keywords or []),
        "setup": setup or None,
    }


def unregister(name: str) -> None:
    _TOOLS.pop(name, None)


def _ensure_loaded() -> None:
    global _loaded
    with _lock:
        if _loaded:
            return
        _loaded = True
        from .tools import register_builtin
        register_builtin(sys.modules[__name__])
        for mod in config.load().get("plugins") or []:
            m = importlib.import_module(mod)
            m.register(sys.modules[__name__])


def reload() -> None:
    """登録を空にして、設定（plugins）から読み直す。設定を変えたあとやテストで使う。"""
    global _loaded
    with _lock:
        _TOOLS.clear()
        _loaded = False


def tools() -> dict[str, dict]:
    _ensure_loaded()
    return dict(_TOOLS)


def usable_tools() -> dict[str, dict]:
    """すぐ使える道具だけ（未設定の差し口を除く）。モデルに見せる一覧はこちら。"""
    return {k: v for k, v in tools().items() if not v.get("setup")}


def list_tools(include_unconfigured: bool = True) -> list[dict]:
    """MCP の tools/list に寄せた形の一覧。未設定の差し口は説明の頭に【未設定】をつける。"""
    src = tools() if include_unconfigured else usable_tools()
    return [{"name": t["name"],
             "description": ("【未設定】" if t.get("setup") else "") + t["description"],
             "inputSchema": t["input_schema"]} for t in src.values()]


def _log(entry: dict) -> None:
    try:
        d = config.data_dir()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "tool_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _run(t: dict, caller: str, args: dict):
    token = current_caller.set(str(caller))
    try:
        return _run_inner(t, caller, args)
    finally:
        current_caller.reset(token)


def _run_inner(t: dict, caller: str, args: dict):
    if t["gpu_mib"] > 0 and config.load()["gpu"].get("enabled"):
        from . import gpu_lock
        with gpu_lock.exclusive(f"{caller}:{t['name']}", need_mib=t["gpu_mib"]):
            return t["func"](args)
    return t["func"](args)


def call_tool(caller: str, tool: str, args: dict) -> dict:
    """道具を1回呼ぶ。例外は外に出さず {"ok": False, "error": ...} にして返す。"""
    started = time.time()
    entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "caller": caller, "tool": tool,
             "args_keys": sorted(args.keys()) if isinstance(args, dict) else None}
    t = tools().get(tool)
    if t is None:
        entry.update(ok=False, error="unknown tool")
        _log(entry)
        return {"ok": False, "error": "unknown tool: " + str(tool)}
    if t.get("setup"):
        entry.update(ok=False, error="not configured")
        _log(entry)
        return {"ok": False, "error": f"未設定: {tool} はまだ使えません。{t['setup']}", "not_configured": True}
    if not isinstance(args, dict):
        entry.update(ok=False, error="args is not an object")
        _log(entry)
        return {"ok": False, "error": "args は JSON のオブジェクトにしてください"}
    try:
        result = _run(t, caller, args)
        entry.update(ok=True, seconds=round(time.time() - started, 2))
        _log(entry)
        return {"ok": True, "result": result}
    except Exception as e:
        entry.update(ok=False, error=type(e).__name__ + ": " + str(e)[:300],
                     seconds=round(time.time() - started, 2))
        _log(entry)
        return {"ok": False, "error": entry["error"]}
