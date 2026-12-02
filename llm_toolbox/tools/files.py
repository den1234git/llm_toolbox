# -*- coding: utf-8 -*-
"""
files.py — 読む・探す・書く・ファイル操作の道具（依存なし）。

触れるのは設定の files.roots の中だけ（_paths.py）。どの道具も上限つき。
  file_read    テキストを読む（行の範囲・文字数の上限）
  dir_list     フォルダの中身（パターン・下の階層まで・件数の上限）
  text_search  ファイルの中を文字列か正規表現で探す（行番号つき）
  file_write   テキストを書く（既にあるファイルは overwrite: true のときだけ上書き）
  file_copy / file_move   コピー・移動（行き先が既にあれば止まる）
  file_delete  消す。2段階: 1回目は確認の札を返すだけ。2回目に札を渡すと、ごみ箱（data_dir/trash）へ移す
               （札が返ったら聞き直さず、同じ path で続けて呼ぶのが通常の使い方。説明文と1回目の戻り値でそう案内する）
  file_trash   1回でごみ箱へ移す（元に戻せる）。小さいモデル向けの普通の「消して」。結果に「実際に消えたか」を入れる
  zip_make / zip_list / zip_extract   ZIP（外へ出るパス・大きすぎる中身は弾く）
  file_hash    SHA-256 などを計算し、expected を渡せば照合する
"""
from __future__ import annotations

import datetime
import fnmatch
import hashlib
import re
import secrets
import shutil
import time
import zipfile
from pathlib import Path

from .. import config
import json

from ._paths import inside_roots, limits, resolve, roots, show

TEXT_ENCODINGS = ("utf-8-sig", "cp932", "utf-16")


def _read_text(p: Path) -> tuple[str, str]:
    data = p.read_bytes()
    if b"\x00" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValueError("テキストではないファイルのようです")
    for enc in TEXT_ENCODINGS:
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8(壊れた文字を置き換え)"


def file_read(args):
    p = resolve(args.get("path", ""), must_exist=True)
    if not p.is_file():
        raise IsADirectoryError(f"ファイルではありません: {show(p)}")
    text, enc = _read_text(p)
    lines = text.splitlines()
    start = max(1, int(args.get("start_line", 1)))
    end = int(args.get("end_line", len(lines)) or len(lines))
    part = "\n".join(lines[start - 1:end])
    lim = min(int(args.get("max_chars", limits()["max_read_chars"])), limits()["max_read_chars"])
    cut = len(part) > lim
    return {"path": show(p), "encoding": enc, "total_lines": len(lines), "start_line": start,
            "end_line": min(end, len(lines)), "text": part[:lim], "truncated": cut,
            **({"note": f"{lim}文字で切りました。start_line を進めて続きを読めます"} if cut else {})}


def dir_list(args):
    p = resolve(args.get("path") or _first_root(), must_exist=True)
    if not p.is_dir():
        raise NotADirectoryError(f"フォルダではありません: {show(p)}")
    pattern = str(args.get("pattern") or "*")
    it = p.rglob(pattern) if args.get("recursive") else p.glob(pattern)
    cap = limits()["max_list"]
    items, more = [], False
    for q in sorted(it):
        if not inside_roots(q):
            continue
        if len(items) >= cap:
            more = True
            break
        try:
            st = q.stat()
        except OSError:
            continue
        items.append({"path": show(q), "type": "dir" if q.is_dir() else "file",
                      "size": st.st_size if q.is_file() else None,
                      "modified": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")})
    return {"path": show(p), "count": len(items), "items": items, "more": more}


def _first_root() -> str:
    return next(iter(roots())) + ":"


def text_search(args):
    q = args.get("query")
    if not isinstance(q, str) or not q:
        raise ValueError("query が空です")
    rx = re.compile(q if args.get("regex") else re.escape(q), 0 if args.get("case_sensitive") else re.I)
    base = resolve(args.get("path") or _first_root(), must_exist=True)
    files = [base] if base.is_file() else sorted(x for x in base.rglob(str(args.get("glob") or "*"))
                                                  if x.is_file() and inside_roots(x))
    cap = min(int(args.get("max_hits", limits()["max_hits"])), limits()["max_hits"])
    hits, scanned, more = [], 0, False
    for f in files:
        if f.stat().st_size > 5_000_000:
            continue
        try:
            text, _ = _read_text(f)
        except Exception:
            continue
        scanned += 1
        for n, line in enumerate(text.splitlines(), 1):
            if rx.search(line):
                if len(hits) >= cap:
                    more = True
                    break
                hits.append({"path": show(f), "line": n, "text": line.strip()[:300]})
        if more:
            break
    return {"query": q, "files_scanned": scanned, "count": len(hits), "hits": hits, "more": more}


def file_write(args):
    p = resolve(args.get("path", ""))
    text = args.get("text")
    if not isinstance(text, str):
        raise ValueError("text を文字列で渡してください")
    if len(text) > limits()["max_write_chars"]:
        raise ValueError(f"text が長すぎます（上限 {limits()['max_write_chars']} 文字）")
    mode = "append" if args.get("append") else "write"
    if p.exists() and mode == "write" and not args.get("overwrite"):
        raise FileExistsError(f"もうあります: {show(p)}（上書きするなら overwrite: true、足すなら append: true）")
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a" if mode == "append" else "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return {"path": show(p), "mode": mode, "chars": len(text)}


def _two(args) -> tuple[Path, Path]:
    src = resolve(args.get("src", ""), must_exist=True)
    dst = resolve(args.get("dst", ""))
    if dst.exists() and dst.is_dir():
        dst = dst / src.name
    if dst.exists():
        raise FileExistsError(f"行き先にもうあります: {show(dst)}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    return src, dst


def file_copy(args):
    src, dst = _two(args)
    (shutil.copytree if src.is_dir() else shutil.copy2)(src, dst)
    return {"src": show(src), "dst": show(dst)}


def file_move(args):
    src, dst = _two(args)
    if any(src == r for r in roots().values()):
        raise PermissionError("根そのものは動かせません")
    shutil.move(str(src), str(dst))
    return {"src": show(src), "dst": show(dst)}


# 消すのは2段階。札は1つのパスにだけ、10分だけ、1回だけ効く。消した物はごみ箱へ（本当には消さない）。
# 札は data_dir に置く（コマンドで1回ずつ呼ばれても、2回目で照合できるように）。
CONFIRM_SEC = 600


def _pending_path() -> Path:
    return config.data_dir() / "delete_pending.json"


def _pending_load() -> dict:
    try:
        d = json.loads(_pending_path().read_text(encoding="utf-8"))
    except Exception:
        d = {}
    now = time.time()
    return {k: v for k, v in d.items() if now - v[1] <= CONFIRM_SEC}


def _pending_save(d: dict) -> None:
    _pending_path().parent.mkdir(parents=True, exist_ok=True)
    _pending_path().write_text(json.dumps(d), encoding="utf-8")


def file_delete(args):
    p = resolve(args.get("path", ""), must_exist=True)
    if any(p == r for r in roots().values()):
        raise PermissionError("根そのものは消せません")
    token = args.get("confirm")
    if not token:
        t = secrets.token_hex(4)
        d = _pending_load()
        d[t] = [str(p), time.time()]
        _pending_save(d)
        size = p.stat().st_size if p.is_file() else sum(x.stat().st_size for x in p.rglob("*") if x.is_file())
        return {"status": "needs_confirm", "path": show(p), "type": "dir" if p.is_dir() else "file",
                "bytes": size, "confirm": t,
                "next_call": {"tool": "file_delete", "args": {"path": show(p), "confirm": t}},
                "note": "まだ消えていません（1回目は確認の札を返しただけです）。"
                        f"次に、ユーザーに聞き直さず、同じ path に confirm: \"{t}\" を付けて、もう一度 file_delete を呼んでください"
                        f"（{CONFIRM_SEC // 60}分以内）。それがこの道具の通常の使い方で、2回目で初めて消えます。"
                        "next_call にそのまま呼べる形を入れてあります（写して呼ぶだけでよい）。"
                        "消した物はごみ箱に移り、元に戻せます"}
    d = _pending_load()
    want = d.pop(str(token), None)
    _pending_save(d)
    if not want or want[0] != str(p):
        raise PermissionError("確認の札が合いません（違うパス・期限切れ・使用済み）。confirm なしで呼び直してください")
    return _to_trash(p)


def _to_trash(p: Path) -> dict:
    """ごみ箱（data_dir/trash/日時/）へ移す。移した後に、元の場所から無くなったかを確かめて返す。"""
    trash = config.data_dir("trash") / datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    trash.mkdir(parents=True, exist_ok=True)
    dst = trash / p.name
    shutil.move(str(p), str(dst))
    return {"status": "moved_to_trash", "path": show(p), "trash": str(dst.relative_to(config.data_dir())),
            "verified_gone": (not p.exists()) and dst.exists()}


def file_trash(args):
    """1回でごみ箱へ移す。確認の札は要らない（ごみ箱から戻せるため）。根そのものは移せない。"""
    p = resolve(args.get("path", ""), must_exist=True)
    if any(p == r for r in roots().values()):
        raise PermissionError("根そのものは消せません")
    r_ = _to_trash(p)
    r_["note"] = "ごみ箱へ移しました。元の場所からは無くなっています（戻すときは trash の中から）。"
    return r_


def zip_make(args):
    srcs = args.get("paths") or ([args["path"]] if args.get("path") else [])
    if not srcs:
        raise ValueError("paths に入れる物を並べてください")
    out = resolve(args.get("out", ""))
    if out.suffix.lower() != ".zip":
        out = out.with_suffix(".zip")
    if out.exists():
        raise FileExistsError(f"もうあります: {show(out)}")
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for s in srcs:
            p = resolve(s, must_exist=True)
            files = [p] if p.is_file() else [x for x in p.rglob("*") if x.is_file() and inside_roots(x)]
            for f in files:
                z.write(f, (f.relative_to(p.parent)).as_posix())
                n += 1
    return {"out": show(out), "files": n, "bytes": out.stat().st_size}


def zip_list(args):
    p = resolve(args.get("path", ""), must_exist=True)
    with zipfile.ZipFile(p) as z:
        infos = z.infolist()
    cap = limits()["max_list"]
    return {"path": show(p), "count": len(infos), "more": len(infos) > cap,
            "items": [{"name": i.filename, "size": i.file_size} for i in infos[:cap]]}


def zip_extract(args):
    p = resolve(args.get("path", ""), must_exist=True)
    dest = resolve(args.get("dest", ""))
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"展開先が空ではありません: {show(dest)}")
    max_bytes = limits()["max_zip_mb"] * 1024 * 1024
    with zipfile.ZipFile(p) as z:
        infos = z.infolist()
        total = sum(i.file_size for i in infos)
        if total > max_bytes:
            raise ValueError(f"中身が大きすぎます（{total // 1048576}MB。上限 {limits()['max_zip_mb']}MB）")
        for i in infos:
            target = (dest / i.filename).resolve()
            if dest.resolve() not in target.parents and target != dest.resolve():
                raise PermissionError(f"外へ出る名前が入っています: {i.filename}")
        dest.mkdir(parents=True, exist_ok=True)
        z.extractall(dest)
    return {"path": show(p), "dest": show(dest), "files": len(infos), "bytes": total}


def file_hash(args):
    p = resolve(args.get("path", ""), must_exist=True)
    algo = str(args.get("algo") or "sha256").lower()
    if algo not in ("sha256", "sha1", "md5", "sha512"):
        raise ValueError("algo は sha256 / sha512 / sha1 / md5 のどれかです")
    h = hashlib.new(algo)
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    r = {"path": show(p), "algo": algo, "hash": h.hexdigest(), "bytes": p.stat().st_size}
    if args.get("expected"):
        r["match"] = h.hexdigest().lower() == str(args["expected"]).strip().lower()
    return r


def _schema(props: dict, req: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": req}


S = {"type": "string"}
I = {"type": "integer"}
B = {"type": "boolean"}


def register(registry) -> None:
    r = registry.register
    r("file_read", file_read, "テキストのファイルを読む。args: path, start_line(任意), end_line(任意)",
      input_schema=_schema({"path": S, "start_line": I, "end_line": I, "max_chars": I}, ["path"]),
      example={"path": "メモ.txt"})
    r("dir_list", dir_list, "フォルダの中身を並べる。args: path(任意), pattern(例 *.txt), recursive(任意)",
      input_schema=_schema({"path": S, "pattern": S, "recursive": B}, []), example={"path": "", "pattern": "*"})
    r("text_search", text_search, "ファイルの中を探す（行番号つき）。args: query, path(任意), glob(任意), regex(任意)",
      input_schema=_schema({"query": S, "path": S, "glob": S, "regex": B, "case_sensitive": B, "max_hits": I}, ["query"]),
      example={"query": "探したい言葉", "glob": "*.txt"})
    r("file_write", file_write, "テキストを書く。既にあれば overwrite か append が要る。args: path, text",
      input_schema=_schema({"path": S, "text": S, "overwrite": B, "append": B}, ["path", "text"]),
      example={"path": "out/結果.txt", "text": "書く中身"})
    r("file_copy", file_copy, "ファイルかフォルダをコピーする。args: src, dst",
      input_schema=_schema({"src": S, "dst": S}, ["src", "dst"]), example={"src": "a.txt", "dst": "backup/a.txt"})
    r("file_move", file_move, "ファイルかフォルダを移す・名前を変える。args: src, dst",
      input_schema=_schema({"src": S, "dst": S}, ["src", "dst"]), example={"src": "a.txt", "dst": "old/a.txt"})
    r("file_delete", file_delete,
      "消す。この道具は2段階で動く。1回目（confirm なし）はまだ何も消さず、確認の札(confirm)を返すだけ。"
      "札が返ってきたら、ユーザーに聞き直さず、すぐ同じ path にその札を confirm に入れてもう一度呼ぶ。"
      "それがこの道具の通常の使い方で、2回目で初めてごみ箱へ移る。args: path, confirm(2回目に1回目の札)",
      input_schema=_schema({"path": S, "confirm": S}, ["path"]), example={"path": "要らない.txt"})
    r("file_trash", file_trash,
      "消す・削除する・捨てる。1回呼ぶだけで、ファイルかフォルダをごみ箱へ移す（元に戻せる）。確認は要らない。args: path",
      input_schema=_schema({"path": S}, ["path"]), example={"path": "要らない.txt"})
    r("zip_make", zip_make, "ZIP を作る。args: paths(入れる物の並び), out",
      input_schema=_schema({"paths": {"type": "array", "items": S}, "out": S}, ["paths", "out"]),
      example={"paths": ["資料"], "out": "資料.zip"})
    r("zip_list", zip_list, "ZIP の中身を並べる。args: path",
      input_schema=_schema({"path": S}, ["path"]), example={"path": "資料.zip"})
    r("zip_extract", zip_extract, "ZIP を空のフォルダへ展開する。args: path, dest",
      input_schema=_schema({"path": S, "dest": S}, ["path", "dest"]), example={"path": "資料.zip", "dest": "展開"})
    r("file_hash", file_hash, "ハッシュを計算する。expected を渡すと照合する。args: path, algo(任意), expected(任意)",
      input_schema=_schema({"path": S, "algo": S, "expected": S}, ["path"]), example={"path": "model.gguf"})
