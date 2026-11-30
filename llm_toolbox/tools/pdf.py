# -*- coding: utf-8 -*-
"""
pdf.py — 記入できる PDF を作る・読む・埋める道具（acroforge を使う。任意の依存）。

  pip install acroforge     # Apache-2.0  https://github.com/san64777/acroforge

acroforge が入っていない家では、この道具は登録されない。
読むファイルはパスで渡す。書き出しは data_dir/pdf_out/ の中だけ（"out" は名前として扱う）。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from .. import config
from ..loop import safe_name


def _read(path: str) -> bytes:
    return Path(path).expanduser().read_bytes()


def _write(name: str, data: bytes) -> str:
    d = config.data_dir("pdf_out")
    d.mkdir(parents=True, exist_ok=True)
    stem = safe_name(Path(str(name)).stem, "out")
    p = d / f"{stem}.pdf"
    p.write_bytes(data)
    return str(p)


def pdf_detect(args):
    import acroforge as af
    m = af.detect(_read(args["pdf"]))
    out = [{"type": f.type.value, "name": f.name, "page": f.page,
            "rect": [round(v, 1) for v in f.rect], "confidence": f.confidence} for f in m.fields]
    return {"count": len(out), "fields": out}


def pdf_build(args):
    import acroforge as af
    from acroforge import FieldSpec, FieldType
    specs = [FieldSpec(type=FieldType(s["type"]), page=int(s.get("page", 0)),
                       rect=tuple(float(v) for v in s["rect"]), name=s["name"],
                       options=s.get("options"), maxlen=s.get("maxlen"),
                       export_value=s.get("export_value")) for s in args["fields"]]
    return {"out": _write(args["out"], af.build(_read(args["pdf"]), specs)), "fields": len(specs)}


def pdf_read_fields(args):
    import acroforge as af
    out = [{"type": s.type.value, "name": s.name, "page": s.page,
            "rect": [round(v, 1) for v in s.rect]} for s in af.read_fields(_read(args["pdf"]))]
    return {"count": len(out), "fields": out}


def pdf_fill(args):
    import acroforge as af
    return {"out": _write(args["out"], af.fill(_read(args["pdf"]), args["values"])),
            "values": len(args["values"])}


def pdf_flatten(args):
    import acroforge as af
    return {"out": _write(args["out"], af.flatten(_read(args["pdf"])))}


def available() -> bool:
    return importlib.util.find_spec("acroforge") is not None


def register(registry) -> None:
    setup = None if available() else "PDF の道具は acroforge が要ります。pip install \"llm_toolbox[pdf]\" で使えます。"
    r = lambda *a, **k: registry.register(*a, setup=setup, **k)  # noqa: E731
    r("pdf_detect", pdf_detect, "PDFの記入欄の候補を推測して返す（下書きレベル）。args: pdf",
      example={"pdf": "form.pdf"})
    r("pdf_build", pdf_build, "座標指定で本物の入力フィールドを注入する。args: pdf, fields, out(名前)",
      example={"pdf": "form.pdf", "out": "form_fillable",
               "fields": [{"type": "text", "page": 0, "rect": [100, 700, 300, 720], "name": "name"}]})
    r("pdf_read_fields", pdf_read_fields, "記入可能PDFのフィールド配置を読み取る。args: pdf",
      example={"pdf": "form_fillable.pdf"})
    r("pdf_fill", pdf_fill, "フィールドに名前で値を入れる。args: pdf, values, out(名前)",
      example={"pdf": "form_fillable.pdf", "values": {"name": "山田"}, "out": "form_filled"})
    r("pdf_flatten", pdf_flatten, "値を焼き込んで確定する。args: pdf, out(名前)",
      example={"pdf": "form_filled.pdf", "out": "form_final"})
