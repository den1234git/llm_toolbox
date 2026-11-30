# -*- coding: utf-8 -*-
"""
config.py — 道具箱の設定を読む。

箱のコードには、家ごとの物（パス・モデル名・人格名・用語集）を書かない。
それらはすべて設定ファイル（JSON）に書き、ここで読む。

設定ファイルの探し方（先に見つかった物を使う）:
  1. 環境変数 TOOLBOX_CONFIG に書いたパス
  2. 今いるフォルダの toolbox.json
  3. どちらも無ければ既定値だけで動く

書き込み先は data_dir の中だけ（既定: 設定ファイルと同じフォルダの toolbox_data/）。
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

DEFAULTS: dict = {
    "data_dir": "toolbox_data",          # 記録・成果物の置き場（設定ファイルからの相対パス可）
    "include": [],                       # 拡張の設定ファイル（同じ形の JSON）。先に読み、この設定で上書きする
    "plugins": [],                       # 家の道具を足すモジュール名（register(registry) を持つ）
    "llm": {
        "backend": "ollama",             # ollama / openai（OpenAI 互換の口。llama-swap 等）/ python
        "url": "http://127.0.0.1:11434",
        "default_model": None,           # models のキー
        "models": {},                    # 呼び名 → 実際のモデル名
        "call": None,                    # backend=python のとき "モジュール:関数"（model, prompt, timeout）-> str
        "strip_think": True,             # <think>…</think> を取り除く
    },
    "loop": {
        "max_rounds_cap": 5,
        "default_rounds": 3,
        "call_timeout": 300,
        "total_timeout": 1200,
        "artifact_keep": 4000,
    },
    "translate": {
        "default_engine": None,          # 無ければ llm.default_model
        "fix_engine": None,              # 直す段に使う engine（無ければ作る段と同じ）
        "max_chars": 4000,
        "call_timeout": 180,
        "engines": {},                   # 名前 → {"kind": "llm"|"llm_plain"|"opus", ...}
    },
    "gpu": {
        "enabled": False,                # true のとき、gpu_mib を書いた道具は順番待ちに入る
        "config": None,                  # gpu_lock の設定ファイル（無ければ既定値）
    },
}

_cache: dict | None = None
_cache_key: tuple | None = None


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _read(p: Path) -> dict:
    d = json.loads(Path(p).read_text(encoding="utf-8-sig"))
    return {k: v for k, v in d.items() if not k.startswith("_")}   # "_説明" などの注記は読まない


def config_path() -> Path | None:
    env = os.environ.get("TOOLBOX_CONFIG")
    if env:
        return Path(env).expanduser().resolve()
    p = Path.cwd() / "toolbox.json"
    return p.resolve() if p.exists() else None


def load(reload: bool = False) -> dict:
    """設定を読む（結果は覚えておく。環境変数や場所が変われば読み直す）。"""
    global _cache, _cache_key
    p = config_path()
    key = (str(p), p.stat().st_mtime if p and p.exists() else None)
    if _cache is not None and not reload and key == _cache_key:
        return _cache
    user = {}
    base = p.parent if p else Path.cwd()
    cfg = copy.deepcopy(DEFAULTS)
    if p and p.exists():
        user = _read(p)
        for inc in user.get("include") or []:          # 拡張（examples/extensions など）を先に重ねる
            q = Path(inc).expanduser()
            cfg = _merge(cfg, _read(q if q.is_absolute() else base / q))
    cfg = _merge(cfg, user)
    d = Path(cfg["data_dir"]).expanduser()
    cfg["data_dir"] = str((d if d.is_absolute() else base / d).resolve())
    cfg["_base_dir"] = str(base)
    _cache, _cache_key = cfg, key
    return cfg


def data_dir(sub: str = "") -> Path:
    d = Path(load()["data_dir"])
    if sub:
        d = d / sub
    return d


def resolve_path(p: str | None) -> Path | None:
    """設定に書いたパスを、設定ファイルからの相対として解く。"""
    if not p:
        return None
    q = Path(p).expanduser()
    return q if q.is_absolute() else (Path(load()["_base_dir"]) / q).resolve()
