# -*- coding: utf-8 -*-
"""
python -m llm_toolbox <コマンド>

  list                                   道具の一覧
  list --mcp                             MCP の tools/list に寄せた形（JSON）
  call TOOL [--args JSON | --in FILE]    道具を1回呼ぶ（結果は JSON）
  loop "お題" [--model KEY] [--rounds N] [--rule "守る条件"] [--json] [--dry-run]
                                         作る→自分で確認→自分で直す をモデル1つで回す
  translate-loop [--args JSON | --in FILE] [--rounds N]
                                         翻訳を 作る→機械の確認→直す で回す
  config                                 読み込んだ設定を表示する

PowerShell 5.1 は外部コマンドへの引数から " を落とすので、JSON は --in でファイルから渡すのが確実。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _read_args(a) -> dict:
    if getattr(a, "infile", None):
        raw = Path(a.infile).read_text(encoding="utf-8-sig")
    elif getattr(a, "args", None) is not None:
        raw = a.args
    else:
        raw = sys.stdin.read() or "{}"
    return json.loads(raw)


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="python -m llm_toolbox")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("list")
    p.add_argument("--mcp", action="store_true")
    p = sub.add_parser("call")
    p.add_argument("tool")
    p.add_argument("--caller", default="cli")
    p.add_argument("--args")
    p.add_argument("--in", dest="infile")
    p = sub.add_parser("loop")
    p.add_argument("task")
    p.add_argument("--model")
    p.add_argument("--rounds", type=int)
    p.add_argument("--rule", default="")
    p.add_argument("--json", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("translate-loop")
    p.add_argument("--args")
    p.add_argument("--in", dest="infile")
    p.add_argument("--rounds", type=int, default=3)
    sub.add_parser("config")
    a = ap.parse_args(argv)

    if a.cmd == "list":
        from .registry import list_tools
        items = list_tools()
        if a.mcp:
            print(json.dumps({"tools": items}, ensure_ascii=False, indent=1))
        else:
            for t in items:
                print(f"{t['name']} - {t['description']}")
        return 0

    if a.cmd == "call":
        from .registry import call_tool
        try:
            args = _read_args(a)
        except Exception as e:
            print(json.dumps({"ok": False, "error": f"入力がJSONではありません: {e}"}, ensure_ascii=False))
            return 2
        r = call_tool(a.caller, a.tool, args)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1

    if a.cmd == "loop":
        from . import config, llm, loop
        try:
            model = llm.resolve_model(a.model)
        except ValueError as e:
            print(f"エラー: {e}", file=sys.stderr)
            return 2
        c = config.load()["loop"]
        rounds = max(1, min(a.rounds or c["default_rounds"], c["max_rounds_cap"]))
        if a.dry_run:
            print(f"お題: {a.task}\nモデル: {a.model or '(default)'} → {model}\n"
                  f"回数: 最大{rounds}回 / 全体{c['total_timeout']}秒\n保存先: {loop.result_dir()}\n"
                  "（モデルは呼んでいません）")
            return 0
        res = loop.run_loop(a.task, make=loop.llm_make(model, a.rule), check=loop.llm_check(model, a.rule),
                            fix=loop.llm_fix(model, a.rule), max_rounds=rounds, name="cli")
        if a.json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            print(f"\n状態: {res['status']}（確認{res['rounds_used']}回 / {res['seconds']}秒）")
            if res["reason"]:
                print(f"理由: {res['reason']}")
            print(f"保存: {res.get('saved_to', '')}\n\n--- 成果物 ---\n{res['artifact']}")
        return 0 if res["status"] == "passed" else 1

    if a.cmd == "translate-loop":
        from .tools.translate import run_translate_loop
        try:
            res = run_translate_loop(_read_args(a), a.rounds)
        except Exception as e:
            res = {"status": "failed", "reason": f"{type(e).__name__}: {e}"}
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("status") == "passed" else 1

    if a.cmd == "config":
        from . import config
        p = config.config_path()
        print(f"設定ファイル: {p or '(なし。既定値で動いています)'}")
        print(json.dumps(config.load(), ensure_ascii=False, indent=1))
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
