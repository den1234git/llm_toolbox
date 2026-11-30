# -*- coding: utf-8 -*-
"""
loop.py — 「作る → 自分で確認する → 自分で直す」を回す枠。

道具（翻訳・絵・3D など）の中身には依存しない。make / check / fix の3つの関数を渡すだけ。
  1. make(task)                    作る
  2. check(artifact, task)         確認する。{"ok": bool, "problems": [str], "notes": str} を返す
  3. fix(artifact, problems, task) 確認で見つかった点だけを直す
  4. 通るか、回数の上限（既定3、最大5）か、時間の上限で止まる
  5. 経過（各回の成果物・見つかった点）を dict で返し、data_dir/loop_logs/ に残す

安全のための決まり:
  - 書き込み先は data_dir/loop_logs/ の中だけ（呼ぶ側が任意のパスを渡す口は無い）
  - 回数・1回の呼び出し・全体の時間に上限がある
  - make/check/fix が例外を出しても止まらず、その回の問題として記録して終わる
  - 直らなかったときは「直らなかった」と status に書いて返す（できたふりをしない）
"""
from __future__ import annotations

import datetime
import json
import re
import sys
import time
from pathlib import Path
from typing import Callable

from . import config, llm


def _cfg() -> dict:
    return config.load()["loop"]


def log_dir() -> Path:
    return config.data_dir("loop_logs")


def result_dir() -> Path:
    return log_dir() / "results"


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _log(msg: str) -> None:
    print(f"[loop] {msg}", file=sys.stderr, flush=True)    # stdout は結果の JSON だけにする
    try:
        d = log_dir()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"{datetime.datetime.now():%Y%m%d}.log", "a", encoding="utf-8") as f:
            f.write(f"{_now()} {msg}\n")
    except Exception:
        pass


def _short(x, n: int | None = None):
    n = n or int(_cfg()["artifact_keep"])
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f"…（{len(s)}文字のうち先頭{n}文字）"


def safe_name(name: str, fallback: str) -> str:
    return re.sub(r"[^0-9A-Za-z_\-ぁ-んァ-ン一-龥]", "_", str(name))[:40] or fallback


def _save_result(name: str, result: dict) -> str:
    try:
        d = result_dir()
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{safe_name(name, 'loop')}.json"
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)
    except Exception as e:
        _log(f"結果の保存に失敗: {type(e).__name__}: {e}")
        return ""


# ── 枠の本体（道具に依存しない） ───────────────────────────

def _norm_check(r) -> dict:
    """check の返り値を {"ok","problems","notes"} にそろえる。形が違えば「通っていない」と扱う。"""
    if isinstance(r, dict) and "ok" in r:
        probs = r.get("problems") or []
        if isinstance(probs, str):
            probs = [probs]
        return {"ok": bool(r["ok"]) and not probs, "problems": [str(p) for p in probs],
                "notes": str(r.get("notes", ""))}
    return {"ok": False, "problems": ["確認の返り値が想定の形ではありません"], "notes": _short(r, 200)}


def run_loop(task: str, make: Callable, check: Callable, fix: Callable, *,
             max_rounds: int | None = None, name: str = "loop",
             total_timeout: float | None = None, save: bool = True) -> dict:
    """作る→確認→直す を、通るか上限まで回す。結果の dict を返す。"""
    c = _cfg()
    cap = int(c["max_rounds_cap"])
    rounds_cap = max(1, min(int(max_rounds or c["default_rounds"]), cap))
    total_timeout = float(total_timeout or c["total_timeout"])
    started = time.time()
    history: list[dict] = []
    artifact = None
    status, reason = "gave_up", ""

    try:
        artifact = make(task)
    except Exception as e:
        reason = f"作る段で失敗: {type(e).__name__}: {str(e)[:200]}"
        history.append({"round": 0, "step": "make", "error": reason})
        _log(reason)
        return _finish(name, task, "failed", reason, artifact, history, started, rounds_cap, save)
    history.append({"round": 0, "step": "make", "artifact": _short(artifact)})

    for rnd in range(1, rounds_cap + 1):
        if time.time() - started > total_timeout:
            reason = f"全体の時間上限（{int(total_timeout)}秒）に達した"
            break
        try:
            chk = _norm_check(check(artifact, task))
        except Exception as e:
            chk = {"ok": False, "problems": [f"確認の段で失敗: {type(e).__name__}: {str(e)[:200]}"], "notes": ""}
        history.append({"round": rnd, "step": "check", **chk})
        _log(f"{name} 第{rnd}回 確認: {'通った' if chk['ok'] else '見つかった点 ' + str(len(chk['problems'])) + '件'}")
        if chk["ok"]:
            status = "passed"
            break
        if rnd == rounds_cap:
            reason = f"{rounds_cap}回直しても通らなかった"
            break
        try:
            new_artifact = fix(artifact, chk["problems"], task)
            if new_artifact is None or (isinstance(new_artifact, str) and not new_artifact.strip()):
                raise ValueError("直した結果が空です")
            artifact = new_artifact
            history.append({"round": rnd, "step": "fix", "artifact": _short(artifact)})
        except Exception as e:
            reason = f"直す段で失敗: {type(e).__name__}: {str(e)[:200]}"
            history.append({"round": rnd, "step": "fix", "error": reason})
            _log(reason)
            break

    return _finish(name, task, status, reason, artifact, history, started, rounds_cap, save)


def _finish(name, task, status, reason, artifact, history, started, rounds_cap, save) -> dict:
    result = {
        "name": name, "task": task, "status": status,     # passed / gave_up / failed
        "reason": reason, "artifact": artifact,
        "rounds_used": sum(1 for h in history if h.get("step") == "check"),
        "rounds_cap": rounds_cap, "seconds": round(time.time() - started, 1),
        "finished_at": _now(), "history": history,
    }
    if save:
        result["saved_to"] = _save_result(name, result)
    return result


# ── モデル1つで回すための部品 ─────────────────────────────

def _call(model_name: str, prompt: str) -> str:
    return llm.call(model_name, prompt, timeout=int(_cfg()["call_timeout"]))


def llm_make(model_name: str, rule: str = "") -> Callable:
    def make(task: str) -> str:
        p = f"次のお題に答えてください。\n\nお題:\n{task}\n"
        if rule:
            p += f"\n守る条件:\n{rule}\n"
        return _call(model_name, p + "\n答えだけを書いてください。")
    return make


def _parse_check_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        return {"ok": False, "problems": ["確認の返事を読み取れませんでした"], "notes": _short(text, 200)}
    try:
        d = json.loads(m.group(0))
    except Exception:
        return {"ok": False, "problems": ["確認の返事がJSONになっていません"], "notes": _short(text, 200)}
    return {"ok": bool(d.get("ok")), "problems": d.get("problems") or [], "notes": str(d.get("notes", ""))}


def llm_check(model_name: str, rule: str = "", mechanical: list[Callable] | None = None) -> Callable:
    """機械の確認（mechanical: 問題の文字列リストを返す関数のリスト）を先にやり、そのあとモデル自身が見直す。"""
    def check(artifact, task: str) -> dict:
        problems: list[str] = []
        for fn in (mechanical or []):
            try:
                problems += [str(x) for x in (fn(artifact, task) or [])]
            except Exception as e:
                problems.append(f"機械の確認で失敗: {type(e).__name__}: {str(e)[:120]}")
        p = ("あなたは、自分が作ったものを見直します。多角的に（お題に答えているか、条件を守っているか、"
             "事実や数字に誤りがないか、読みやすいか）確認してください。\n\n"
             f"お題:\n{task}\n\n")
        if rule:
            p += f"守る条件:\n{rule}\n\n"
        p += (f"作ったもの:\n{artifact}\n\n"
              "次のJSONだけを返してください。直す必要がなければ ok を true、problems は空にします。\n"
              '{"ok": true か false, "problems": ["直すべき点を1つずつ"], "notes": "一言"}')
        try:
            r = _parse_check_json(_call(model_name, p))
        except Exception as e:
            r = {"ok": False, "problems": [f"見直しの呼び出しに失敗: {type(e).__name__}: {str(e)[:120]}"], "notes": ""}
        problems += [str(x) for x in r["problems"]]
        return {"ok": r["ok"] and not problems, "problems": problems, "notes": r["notes"]}
    return check


def llm_fix(model_name: str, rule: str = "") -> Callable:
    def fix(artifact, problems: list[str], task: str) -> str:
        plist = "\n".join(f"- {x}" for x in problems)
        p = f"お題:\n{task}\n\n"
        if rule:
            p += f"守る条件:\n{rule}\n\n"
        p += (f"前に作ったもの:\n{artifact}\n\n見つかった点:\n{plist}\n\n"
              "見つかった点だけを直した、全文を書いてください。直した全文だけを返してください。")
        return _call(model_name, p)
    return fix
