# -*- coding: utf-8 -*-
"""
translate.py — 翻訳の道具（日本語 ⇄ 英語）。

入力:  {"text": "...", "src": "ja", "tgt": "en", "engine": "名前(任意)", "out": "保存名(任意)"}
出力:  {"translation": "...", "engine": "...", "src": "ja", "tgt": "en",
        "chars_in": 12, "chars_out": 20, "seconds": 1.2, "saved_to": "..."}

決まり:
  - 言語は ja / en の2つだけ（ja→en, en→ja）
  - 入力の上限 translate.max_chars 文字（超えたら翻訳せずにエラー。勝手に切らない）
  - 保存は "out" を渡したときだけ。保存先は data_dir/translate_out/ の中だけ
  - engine は設定に登録した物だけ使える:
      llm.models のキー         … そのモデルに指示つきで訳させる（kind "llm" と同じ）
      translate.engines の名前   … {"kind": "llm", "model": "...", "prompt_prefix": "..."}
                                    {"kind": "llm_plain", "model": "..."}   翻訳専用モデル（指示を足さない）
                                    {"kind": "opus", "dir": "..."}          opus-mt の CTranslate2 版（CPU）
  - 用語集など分野別の物は箱に入れない。家の側で engine か check を足す。

機械の確認（loop の check に使う）: mechanical_problems()
  空でない / 訳先の言語の文字になっている / 原文の数字が残っている / 曜日 / 長さが極端でない
"""
from __future__ import annotations

import datetime
import json
import re
import time
from pathlib import Path

from .. import config, llm
from ..loop import safe_name

LANGS = {"ja": "Japanese", "en": "English"}

KANA = re.compile(r"[ぁ-んァ-ヶ]")
CJK = re.compile(r"[ぁ-んァ-ヶ一-龥]")
LATIN = re.compile(r"[A-Za-z]")
NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
             "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
             "nineteen", "twenty"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]
WEEKDAYS = [("monday", "月"), ("tuesday", "火"), ("wednesday", "水"), ("thursday", "木"),
            ("friday", "金"), ("saturday", "土"), ("sunday", "日")]

INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "text": {"type": "string", "description": "訳す文"},
        "src": {"type": "string", "enum": ["ja", "en"], "default": "ja"},
        "tgt": {"type": "string", "enum": ["ja", "en"], "default": "en"},
        "engine": {"type": "string", "description": "設定に登録した engine の名前（任意）"},
        "out": {"type": "string", "description": "保存するときの名前（任意）"},
    },
    "required": ["text"],
}


def _cfg() -> dict:
    return config.load()["translate"]


def out_dir() -> Path:
    return config.data_dir("translate_out")


# ── エンジン ─────────────────────────────────────────────

def _engine_llm(model: str, prompt_prefix: str = ""):
    def run(text: str, src: str, tgt: str, hint: list[str] | None = None) -> str:
        p = (f"Translate the following {LANGS[src]} text into {LANGS[tgt]}.\n"
             "Output only the translation. Keep all numbers, names and line breaks.\n")
        if hint:
            p += "Fix these points from the previous attempt:\n" + "\n".join(f"- {h}" for h in hint) + "\n"
        p = prompt_prefix + p + f"\n{text}"
        return llm.call(llm.resolve_model(model), p, timeout=int(_cfg()["call_timeout"]))
    return run


def _engine_llm_plain(model: str):
    def run(text: str, src: str, tgt: str, hint: list[str] | None = None) -> str:
        # 翻訳専用モデルには指示を足さない（hint は使わない）
        return llm.call(llm.resolve_model(model), f"Translate the following {LANGS[src]} text into {LANGS[tgt]}.\n\n{text}",
                        timeout=int(_cfg()["call_timeout"]))
    return run


_opus_cache: dict = {}


def _engine_opus(base_dir: str):
    def run(text: str, src: str, tgt: str, hint: list[str] | None = None) -> str:
        import ctranslate2
        import sentencepiece as spm
        d = config.resolve_path(base_dir) / f"opus-mt-{src}-{tgt}"
        if not d.exists():
            raise FileNotFoundError(f"opus のモデルがありません: {d}")
        if d not in _opus_cache:
            _opus_cache[d] = (ctranslate2.Translator(str(d), device="cpu"),
                              spm.SentencePieceProcessor(model_file=str(d / "source.spm")),
                              spm.SentencePieceProcessor(model_file=str(d / "target.spm")))
        tr, sp_in, sp_out = _opus_cache[d]
        lines = text.split("\n")
        toks = [sp_in.encode(x, out_type=str) for x in lines if x.strip()]
        res = iter(tr.translate_batch(toks)) if toks else iter([])
        return "\n".join(sp_out.decode(next(res).hypotheses[0]) if x.strip() else "" for x in lines)
    return run


def engines() -> dict:
    eng = {k: _engine_llm(k) for k in config.load()["llm"].get("models", {})}
    for name, spec in (_cfg().get("engines") or {}).items():
        kind = spec.get("kind", "llm")
        if kind == "llm":
            eng[name] = _engine_llm(spec.get("model", name), spec.get("prompt_prefix", ""))
        elif kind == "llm_plain":
            eng[name] = _engine_llm_plain(spec.get("model", name))
        elif kind == "opus":
            eng[name] = _engine_opus(spec.get("dir", "translate_models"))
    return eng


def default_engine() -> str | None:
    return _cfg().get("default_engine") or config.load()["llm"].get("default_model")


# ── 本体（1回呼び出し） ───────────────────────────────────

def check_args(args) -> tuple[str, str, str, str]:
    if not isinstance(args, dict):
        raise ValueError("入力は JSON のオブジェクトにしてください")
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text が空です")
    limit = int(_cfg()["max_chars"])
    if len(text) > limit:
        raise ValueError(f"text が長すぎます（{len(text)}文字。上限 {limit} 文字）。分けて渡してください")
    src, tgt = args.get("src", "ja"), args.get("tgt", "en")
    if src not in LANGS or tgt not in LANGS or src == tgt:
        raise ValueError("src/tgt は ja と en の組み合わせだけです")
    engine = str(args.get("engine") or default_engine() or "")
    if engine not in engines():
        raise ValueError(f"使えない engine です: {engine or '(未設定)'}")
    return text, src, tgt, engine


def save(name: str, data: dict) -> str:
    d = out_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{datetime.datetime.now():%Y%m%d_%H%M%S}_{safe_name(name, 'translate')}.json"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(p)


def translate(args: dict, hint: list[str] | None = None) -> dict:
    """registry に登録する本体。例外は呼ぶ側（call_tool）が ok:false にする。"""
    text, src, tgt, engine = check_args(args)
    t0 = time.time()
    out = (engines()[engine](text, src, tgt, hint) or "").strip()
    if not out:
        raise RuntimeError("翻訳の結果が空でした")
    r = {"translation": out, "engine": engine, "src": src, "tgt": tgt,
         "chars_in": len(text), "chars_out": len(out), "seconds": round(time.time() - t0, 2)}
    if args.get("out"):
        r["saved_to"] = save(args["out"], {"source": text, **r})
    return r


# ── 機械の確認 ─────────────────────────────────────────────

def mechanical_problems(source: str, translation: str, tgt: str) -> list[str]:
    p: list[str] = []
    t = (translation or "").strip()
    if not t:
        return ["訳が空です"]
    if tgt == "en":
        if KANA.search(t):
            p.append("英訳にひらがな・カタカナが残っています")
        if len(LATIN.findall(t)) < max(1, len(t) * 0.3):
            p.append("英訳なのに英字が少なすぎます")
    elif not CJK.search(t):
        p.append("和訳に日本語の文字がありません")
    src_n = source.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    t_low = t.lower().replace(",", "")
    for n in set(re.findall(r"\d+(?:[.,]\d+)?", src_n)):
        plain = n.replace(",", "")
        if re.search(rf"(?<!\d){re.escape(plain)}(?!\d)", t_low):
            continue
        ok_word = False
        if tgt == "en" and plain.isdigit():
            v = int(plain)
            if v < len(NUM_WORDS) and re.search(rf"\b{NUM_WORDS[v]}\b", t_low):
                ok_word = True          # 3台 → three
            if 1 <= v <= 12 and re.search(rf"{plain}\s*月", src_n) and MONTHS[v - 1] in t_low:
                ok_word = True          # 11月 → November
        if not ok_word:
            p.append(f"原文の数字「{n}」が訳にありません")
    for en_w, ja_w in WEEKDAYS:        # 曜日を音で写す（Friday → フリデイ）誤りを拾う
        if tgt == "ja" and re.search(rf"\b{en_w}", source.lower()) and ja_w not in t:
            p.append(f"原文の「{en_w.capitalize()}」が「{ja_w}曜」になっていません")
        if tgt == "en" and re.search(rf"{ja_w}曜", source) and en_w not in t_low:
            p.append(f"原文の「{ja_w}曜」が「{en_w.capitalize()}」になっていません")
    ratio = len(t) / max(1, len(source))
    lo, hi = (0.8, 6.0) if tgt == "en" else (0.15, 1.5)
    if not lo <= ratio <= hi:
        p.append(f"長さが原文と比べて不自然です（{len(source)}文字 → {len(t)}文字）")
    return p


# ── 枠（loop）に載せる ─────────────────────────────────────

def run_translate_loop(args: dict, max_rounds: int = 3) -> dict:
    """作る＝翻訳 / 確認＝機械の確認 / 直す＝見つかった点を伝えて訳し直す。"""
    from ..loop import run_loop
    text, src, tgt, engine = check_args(args)
    plain = {k: v for k, v in args.items() if k != "out"}

    fix_engine = str(args.get("fix_engine") or _cfg().get("fix_engine") or engine)
    if fix_engine not in engines():
        raise ValueError(f"使えない fix_engine です: {fix_engine}")
    fix_args = {**plain, "engine": fix_engine}

    def make(_task):
        return translate(plain)["translation"]

    def check(artifact, _task):
        probs = mechanical_problems(text, artifact, tgt)
        return {"ok": not probs, "problems": probs, "notes": "機械の確認"}

    def fix(artifact, problems, _task):
        return translate(fix_args, hint=[f"Previous translation: {artifact}"] + list(problems))["translation"]

    res = run_loop(f"[{engine} {src}->{tgt}] {text[:200]}", make=make, check=check, fix=fix,
                   max_rounds=max_rounds, name=f"translate_{engine}")
    res["engine"], res["fix_engine"] = engine, fix_engine
    if args.get("out") and res["status"] == "passed":
        res["translation_saved_to"] = save(args["out"], {"source": text, "translation": res["artifact"],
                                                         "engine": engine, "src": src, "tgt": tgt})
    return res


def register(registry) -> None:
    registry.register("translate", translate,
                      "日本語と英語を訳す。args: text, src(ja/en), tgt(ja/en), engine(任意), out(任意・保存名)",
                      input_schema=INPUT_SCHEMA, example={"text": "訳したい文", "src": "ja", "tgt": "en"})
