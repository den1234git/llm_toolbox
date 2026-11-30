# -*- coding: utf-8 -*-
"""
create.py — 絵・3D を作る道具の差し口（第3段）。エンジンは箱に入れず、設定のコマンドで差す。

  draw          文から絵（PNG）を作る（例: stable-diffusion.cpp の sd コマンド）
  image_to_3d   絵から 3D（GLB/OBJ）を作る（例: TripoSR）
  check_image   絵の機械の確認: 開けるか・形式・大きさ（loop の check に使える）

設定（toolbox.json）:
  "draw":  {"cmd": ["sd", "-m", "model.gguf", "-p", "{prompt}", "-W", "{width}", "-H", "{height}",
                    "--steps", "{steps}", "-o", "{out}"], "gpu_mib": 8000, "max_side": 1024, "steps": 4}
  "to3d":  {"cmd": ["python", "run_triposr.py", "{in}", "--output-dir", "{out_dir}"], "gpu_mib": 7000,
            "ext": ".glb"}

決まり:
  - コマンドは設定に書いた物だけ（シェルを通さない）。モデルが渡すのは文・大きさ・入力の絵だけ
  - 書き出しは data_dir/create/ の中だけ
  - gpu_mib を書くと、gpu.enabled のとき GPU の順番（exclusive）に入ってから動く（頭は足りない分だけおろす）
  - 絵や 3D のモデルのライセンスは、モデルごとに家の側で確かめる
"""
from __future__ import annotations

import datetime
import struct
import subprocess
from pathlib import Path

from .. import config
from ..loop import safe_name
from ._paths import resolve, show

TIMEOUT = 900


def _out_dir() -> Path:
    d = config.data_dir("create")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _run(cmd, values: dict) -> None:
    if not isinstance(cmd, list) or not cmd:
        raise ValueError("設定の cmd は引数の並び（リスト）で書いてください")
    argv = [str(a).format(**values) for a in cmd]
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT)
    if r.returncode != 0:
        raise RuntimeError(f"エンジンが失敗しました（終了コード {r.returncode}）: {(r.stderr or r.stdout)[-300:]}")


def image_info(p: Path) -> dict:
    """PNG / JPEG / WEBP / GIF の形式と大きさを、依存なしで読む。読めなければ ValueError。"""
    b = p.read_bytes()[:64 * 1024]
    if b.startswith(b"\x89PNG\r\n\x1a\n") and b[12:16] == b"IHDR":
        w, h = struct.unpack(">II", b[16:24])
        return {"format": "png", "width": w, "height": h}
    if b[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", b[6:10])
        return {"format": "gif", "width": w, "height": h}
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        if b[12:16] == b"VP8X":
            w = int.from_bytes(b[24:27], "little") + 1
            h = int.from_bytes(b[27:30], "little") + 1
            return {"format": "webp", "width": w, "height": h}
        return {"format": "webp", "width": None, "height": None}
    if b[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                i += 1
                continue
            marker = b[i + 1]
            seg = struct.unpack(">H", b[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", b[i + 5:i + 9])
                return {"format": "jpeg", "width": w, "height": h}
            i += 2 + seg
        return {"format": "jpeg", "width": None, "height": None}
    raise ValueError("絵のファイルとして読めません")


def image_problems(p: Path, width: int | None = None, height: int | None = None, fmt: str | None = None) -> list[str]:
    """機械の確認。問題の文字列の並び（空なら通った）。"""
    if not p.exists() or p.stat().st_size == 0:
        return ["絵のファイルがない、または空です"]
    try:
        info = image_info(p)
    except ValueError as e:
        return [str(e)]
    probs = []
    if fmt and info["format"] != fmt:
        probs.append(f"形式が {info['format']} です（指定は {fmt}）")
    if width and info["width"] and info["width"] != width:
        probs.append(f"幅が {info['width']} です（指定は {width}）")
    if height and info["height"] and info["height"] != height:
        probs.append(f"高さが {info['height']} です（指定は {height}）")
    return probs


def _any_path(path: str) -> Path:
    """create/… は作った物の置き場（data_dir/create）、それ以外は files.roots の中として読む。"""
    s = str(path or "").replace("\\", "/")
    if s.startswith("create/"):
        base = config.data_dir("create").resolve()
        p = (config.data_dir() / s).resolve()
        if base not in p.parents:
            raise PermissionError(f"使える場所の外です: {path}")
        if not p.exists():
            raise FileNotFoundError(f"ありません: {path}")
        return p
    return resolve(s, must_exist=True)


def check_image(args):
    p = _any_path(args.get("path", ""))
    probs = image_problems(p, args.get("width"), args.get("height"), args.get("format"))
    info = {}
    try:
        info = image_info(p)
    except ValueError:
        pass
    return {"ok": not probs, "problems": probs, **info}


def draw(args):
    c = config.load().get("draw") or {}
    prompt = args.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt が空です")
    prompt = prompt.strip()[:1000]
    side = int(c.get("max_side", 1024))
    w, h = int(args.get("width", 512)), int(args.get("height", 512))
    if not (64 <= w <= side and 64 <= h <= side) or w % 8 or h % 8:
        raise ValueError(f"width/height は 64〜{side} の 8 の倍数にしてください")
    out = _out_dir() / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{safe_name(args.get('name') or 'draw', 'draw')}.png"
    _run(c.get("cmd"), {"prompt": prompt, "negative": str(args.get("negative", ""))[:500], "width": w, "height": h,
                        "steps": int(c.get("steps", 4)), "seed": int(args.get("seed", -1)), "out": str(out)})
    probs = image_problems(out, w, h)
    if probs:
        raise RuntimeError("絵が正しくできませんでした: " + " / ".join(probs))
    return {"image": str(out.relative_to(config.data_dir())), "width": w, "height": h, "prompt": prompt}


def image_to_3d(args):
    c = config.load().get("to3d") or {}
    src = _any_path(args.get("image", ""))
    if image_problems(src):
        raise ValueError("入力が絵として読めません")
    out_dir = _out_dir() / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{safe_name(args.get('name') or '3d', '3d')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    _run(c.get("cmd"), {"in": str(src), "out_dir": str(out_dir)})
    ext = str(c.get("ext", ".glb"))
    found = sorted(out_dir.rglob(f"*{ext}")) or sorted(x for x in out_dir.rglob("*") if x.suffix in (".glb", ".obj", ".ply"))
    if not found or found[0].stat().st_size == 0:
        raise RuntimeError("3D のファイルができませんでした")
    return {"model": str(found[0].relative_to(config.data_dir())), "bytes": found[0].stat().st_size}


def register(registry) -> None:
    S, I = {"type": "string"}, {"type": "integer"}
    registry.register("check_image", check_image, "絵が開けるか・形式・大きさを確かめる。args: path, width(任意), height(任意), format(任意)",
                      input_schema={"type": "object", "properties": {"path": S, "width": I, "height": I, "format": S},
                                "required": ["path"]},
                      example={"path": "create/絵.png", "width": 512, "height": 512},
                      keywords=["絵を確か", "画像を確か", "大きさ", "サイズ"])
    cfg = config.load()
    d = cfg.get("draw") or {}
    registry.register("draw", draw, "文から絵（PNG）を作る。args: prompt, width(任意), height(任意), name(任意)",
                      input_schema={"type": "object", "properties": {"prompt": S, "negative": S, "width": I,
                                                                     "height": I, "seed": I, "name": S},
                                    "required": ["prompt"]},
                      example={"prompt": "描きたいものの説明", "width": 512, "height": 512},
                      gpu_mib=int(d.get("gpu_mib", 0)), keywords=["絵", "描いて", "イラスト", "画像を作", "draw"],
                      setup=None if d.get("cmd") else "設定の draw.cmd に、絵のエンジン（stable-diffusion.cpp など）とモデルを書くと使えます。選び方は docs/engines.md")
    t = cfg.get("to3d") or {}
    registry.register("image_to_3d", image_to_3d, "絵から 3D モデルを作る。args: image(絵のパス), name(任意)",
                      input_schema={"type": "object", "properties": {"image": S, "name": S}, "required": ["image"]},
                      example={"image": "create/絵.png"}, gpu_mib=int(t.get("gpu_mib", 0)),
                      keywords=["3D", "３Ｄ", "立体", "モデルにして", "メッシュ", "glb"],
                      setup=None if t.get("cmd") else "設定の to3d.cmd に、3D のエンジン（TripoSR など）を書くと使えます。選び方は docs/engines.md")
