# -*- coding: utf-8 -*-
"""
senses.py — 見る・聞く・話す の道具（第2段）。エンジンは箱に入れず、設定で差す。

  look_image   画像を見て、問いに文で答える（画像を読める頭に OpenAI 互換の口で頼む。llama-server の mmproj つき等）
  transcribe   音声を文字にする（whisper.cpp などのコマンド、または OpenAI 互換の /v1/audio/transcriptions）
  speak        文を声（WAV）にする（Kokoro などのコマンド、または OpenAI 互換の /v1/audio/speech）

設定（toolbox.json）:
  "vision":     {"url": "http://127.0.0.1:8081", "model": "vision", "max_mb": 8}
  "transcribe": {"kind": "command", "cmd": ["whisper-cli", "-m", "model.bin", "-f", "{in}", "-otxt", "-of", "{out}"],
                 "gpu_mib": 0}
                {"kind": "http", "url": "http://127.0.0.1:8178", "model": "whisper-1"}
  "speak":      {"kind": "command", "cmd": ["kokoro", "--text-file", "{text_file}", "--out", "{out}", "--voice", "{voice}"],
                 "voice": "jf_alpha", "gpu_mib": 0}
                {"kind": "http", "url": "http://127.0.0.1:8880", "model": "kokoro", "voice": "jf_alpha"}

決まり:
  - コマンドは設定に書いた物だけ。モデルが渡すのは文・ファイルのパス・声の名前だけで、コマンドには触れない
    （シェルを通さず、引数の並びとして渡す。{in} {out} {text_file} {voice} だけを差し替える）
  - 読むファイルは files.roots の中だけ。書き出しは data_dir/audio/ の中だけ
  - 上限: 画像の大きさ、文の長さ、音声の大きさ、1回の時間
  - エンジンが設定されていなければ、道具は登録されない（一覧に出さない）
"""
from __future__ import annotations

import base64
import datetime
import mimetypes
import os
import subprocess
import tempfile
from pathlib import Path

from .. import config
from ..loop import safe_name
from ._paths import resolve, show

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif", ".bmp": "image/bmp"}
AUDIO_TYPES = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}
MAX_SPEAK_CHARS = 2000
TIMEOUT = 300


def _cfg(name: str) -> dict:
    return config.load().get(name) or {}


def _audio_out(stem: str, ext: str) -> Path:
    d = config.data_dir("audio")
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{safe_name(stem, 'audio')}{ext}"


def _shared(holder: str):
    """頭を呼ぶ間の GPU の順番（gpu.enabled のときだけ）。"""
    import contextlib
    if config.load()["gpu"].get("enabled"):
        from .. import gpu_lock
        return gpu_lock.shared(holder)
    return contextlib.nullcontext()


# ── 見る ───────────────────────────────────────────────

def look_image(args):
    import requests
    c = _cfg("vision")
    p = resolve(args.get("path", ""), must_exist=True)
    mime = IMAGE_TYPES.get(p.suffix.lower())
    if not mime:
        raise ValueError(f"画像の形式ではありません: {p.suffix}（{', '.join(IMAGE_TYPES)}）")
    size = p.stat().st_size
    if size > float(c.get("max_mb", 8)) * 1048576:
        raise ValueError(f"画像が大きすぎます（{size // 1048576}MB。上限 {c.get('max_mb', 8)}MB）")
    q = str(args.get("question") or "この画像に何が写っているか、日本語で短く説明してください。")[:2000]
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    body = {"model": c.get("model", "vision"), "temperature": 0.2, "max_tokens": int(c.get("max_tokens", 512)),
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                {"type": "text", "text": q}]}]}
    with _shared("look_image"):
        r = requests.post(str(c["url"]).rstrip("/") + "/v1/chat/completions", json=body,
                          timeout=int(c.get("timeout", TIMEOUT)))
    r.raise_for_status()
    text = ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if not text.strip():
        raise RuntimeError("画像の説明が空でした")
    return {"path": show(p), "question": q, "answer": text.strip()}


# ── 聞く・話す（コマンドか HTTP） ─────────────────────────────

def _run_cmd(template: list, values: dict) -> None:
    if not isinstance(template, list) or not template:
        raise ValueError("設定の cmd は引数の並び（リスト）で書いてください")
    argv = [str(a).format(**values) for a in template]
    # 子プロセス（Python 製のエンジン含む）が Windows の既定の文字コード（cp932）で読み書きして落ちないよう、UTF-8 に固定する
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"エンジンが失敗しました（終了コード {r.returncode}）: {(r.stderr or r.stdout)[-300:]}")


def transcribe(args):
    c = _cfg("transcribe")
    p = resolve(args.get("path", ""), must_exist=True)
    if p.suffix.lower() not in AUDIO_TYPES:
        raise ValueError(f"音声の形式ではありません: {p.suffix}（{', '.join(sorted(AUDIO_TYPES))}）")
    if p.stat().st_size > float(c.get("max_mb", 100)) * 1048576:
        raise ValueError("音声が大きすぎます")
    lang = str(args.get("language") or c.get("language") or "ja")
    if c.get("kind") == "http":
        import requests
        with open(p, "rb") as f:
            r = requests.post(str(c["url"]).rstrip("/") + "/v1/audio/transcriptions",
                              files={"file": (p.name, f, mimetypes.guess_type(p.name)[0] or "application/octet-stream")},
                              data={"model": c.get("model", "whisper-1"), "language": lang}, timeout=TIMEOUT)
        r.raise_for_status()
        text = r.json().get("text", "")
    else:
        with tempfile.TemporaryDirectory(prefix="tb_stt_") as tmp:
            out = Path(tmp) / "out"
            _run_cmd(c.get("cmd"), {"in": str(p), "out": str(out), "language": lang})
            cands = [out.with_suffix(".txt"), out]
            got = next((x for x in cands if x.exists()), None)
            if got is None:
                raise RuntimeError("エンジンの書き出した文字が見つかりません（cmd の {out} の扱いを確かめてください）")
            text = got.read_text(encoding="utf-8", errors="replace")
    text = text.strip()
    if not text:
        raise RuntimeError("文字起こしの結果が空でした")
    return {"path": show(p), "language": lang, "text": text, "chars": len(text)}


def speak(args):
    c = _cfg("speak")
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text が空です")
    if len(text) > MAX_SPEAK_CHARS:
        raise ValueError(f"text が長すぎます（{len(text)}文字。上限 {MAX_SPEAK_CHARS} 文字）。分けて渡してください")
    voice = str(args.get("voice") or c.get("voice") or "")
    allowed = c.get("voices")
    if allowed and voice not in allowed:
        raise ValueError(f"使えない声です: {voice}（使える声: {', '.join(allowed)}）")
    out = _audio_out(args.get("name") or "speak", ".wav")
    if c.get("kind") == "http":
        import requests
        r = requests.post(str(c["url"]).rstrip("/") + "/v1/audio/speech",
                          json={"model": c.get("model", "kokoro"), "input": text, "voice": voice,
                                "response_format": "wav"}, timeout=TIMEOUT)
        r.raise_for_status()
        out.write_bytes(r.content)
    else:
        with tempfile.TemporaryDirectory(prefix="tb_tts_") as tmp:
            tf = Path(tmp) / "text.txt"
            tf.write_text(text, encoding="utf-8")
            _run_cmd(c.get("cmd"), {"text_file": str(tf), "out": str(out), "voice": voice})
    if not out.exists() or out.stat().st_size < 100:
        raise RuntimeError("声のファイルができませんでした")
    return {"audio": str(out.relative_to(config.data_dir())), "bytes": out.stat().st_size,
            "voice": voice, "chars": len(text)}


def register(registry) -> None:
    S = {"type": "string"}
    cfg = config.load()
    v = cfg.get("vision") or {}
    registry.register("look_image", look_image, "画像を見て問いに答える。args: path(画像), question(任意)",
                      input_schema={"type": "object", "properties": {"path": S, "question": S}, "required": ["path"]},
                      example={"path": "写真.png", "question": "何が写っていますか"},
                      keywords=["画像", "写真", "写って", "見て", "スクリーンショット", "image", "photo", ".png", ".jpg"],
                      setup=None if v.get("url") else "設定の vision.url に、画像を読める頭（OpenAI 互換の口）を書くと使えます。選び方は docs/engines.md")
    t = cfg.get("transcribe") or {}
    registry.register("transcribe", transcribe, "音声を文字にする。args: path(音声), language(任意 ja/en)",
                      input_schema={"type": "object", "properties": {"path": S, "language": S}, "required": ["path"]},
                      example={"path": "録音.wav"}, gpu_mib=int(t.get("gpu_mib", 0)),
                      keywords=["文字起こし", "書き起こ", "録音", "音声", "聞いて", ".wav", ".mp3", "transcribe"],
                      setup=None if (t.get("cmd") or t.get("url")) else "設定の transcribe に、文字起こしのエンジン（whisper.cpp など）を書くと使えます。選び方は docs/engines.md")
    sp = cfg.get("speak") or {}
    registry.register("speak", speak, "文を声（WAV）にする。args: text, voice(任意), name(任意・保存名)",
                      input_schema={"type": "object", "properties": {"text": S, "voice": S, "name": S},
                                    "required": ["text"]},
                      example={"text": "おはようございます"}, gpu_mib=int(sp.get("gpu_mib", 0)),
                      keywords=["読み上げ", "声に", "話して", "しゃべ", "音声にして", "speak", "say"],
                      setup=None if (sp.get("cmd") or sp.get("url")) else "設定の speak に、声のエンジン（Kokoro など）を書くと使えます。選び方は docs/engines.md")
