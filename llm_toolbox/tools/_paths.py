# -*- coding: utf-8 -*-
"""
_paths.py — ファイルの道具が触ってよい場所の決まり。

  設定の files.roots に書いたフォルダの中だけを読み書きできる（既定: data_dir/workspace だけ）。
  モデルが渡すパスは「根の名前:中のパス」か、根が1つならその中の相対パス。絶対パスも、根の中なら通す。
  .. やシンボリックリンクで外に出ようとしたら弾く。
"""
from __future__ import annotations

from pathlib import Path

from .. import config


def roots() -> dict[str, Path]:
    c = config.load().get("files") or {}
    r = c.get("roots")
    out: dict[str, Path] = {}
    if not r:
        out["workspace"] = config.data_dir("workspace")
    elif isinstance(r, dict):
        for name, p in r.items():
            out[str(name)] = config.resolve_path(p)
    else:
        for p in r:
            q = config.resolve_path(p)
            name, i = q.name or "root", 2
            while name in out:
                name, i = f"{q.name or 'root'}{i}", i + 1
            out[name] = q
    for p in out.values():
        p.mkdir(parents=True, exist_ok=True)
    return {k: v.resolve() for k, v in out.items()}


def _inside(p: Path, root: Path) -> bool:
    return p == root or root in p.parents


def resolve(path: str, must_exist: bool = False) -> Path:
    """モデルが渡したパスを、根の中の本当のパスにする。外なら PermissionError。"""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path が空です")
    rs = roots()
    s = path.strip().replace("\\", "/")
    name, sep, rest = s.partition(":")
    if sep and name in rs:
        base, rel = rs[name], rest.lstrip("/")
        cand = (base / rel).resolve()
    elif Path(path).is_absolute():
        cand = Path(path).resolve()
        base = next((r for r in rs.values() if _inside(cand, r)), None)
        if base is None:
            raise PermissionError(f"使える場所の外です: {path}（使える場所: {', '.join(rs)}）")
    elif len(rs) == 1:
        base = next(iter(rs.values()))
        cand = (base / s).resolve()
    else:
        raise ValueError(f"根の名前をつけてください（例 {next(iter(rs))}:メモ.txt）。使える根: {', '.join(rs)}")
    if not _inside(cand, base):
        raise PermissionError(f"使える場所の外です: {path}")
    if must_exist and not cand.exists():
        raise FileNotFoundError(f"ありません: {path}")
    return cand


def inside_roots(p: Path) -> bool:
    """リンクをたどった先も根の中か（下の階層を探すときに、外へ向いたリンクを飛ばす）。"""
    try:
        q = p.resolve()
    except OSError:
        return False
    return any(_inside(q, r) for r in roots().values())


def show(p: Path) -> str:
    """結果に出すパス（根の名前:相対パス）。家の本当のパスをモデルに見せすぎない。"""
    p = p.resolve()
    for name, r in roots().items():
        if _inside(p, r):
            rel = p.relative_to(r).as_posix()
            return f"{name}:{rel}" if rel != "." else f"{name}:"
    return p.name


def limits() -> dict:
    c = config.load().get("files") or {}
    return {"max_read_chars": int(c.get("max_read_chars", 20000)),
            "max_write_chars": int(c.get("max_write_chars", 200000)),
            "max_list": int(c.get("max_list", 500)),
            "max_hits": int(c.get("max_hits", 200)),
            "max_zip_mb": float(c.get("max_zip_mb", 200))}
