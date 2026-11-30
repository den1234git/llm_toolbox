# -*- coding: utf-8 -*-
"""
llm.py — モデルを1回呼ぶ口（差し替え式）。

箱はモデルの立て方・止め方を知らない。設定の llm.backend に従って頼むだけ。
  ollama : POST {url}/api/generate
  openai : POST {url}/v1/chat/completions（OpenAI 互換。llama-server / llama-swap など）
  python : 設定の llm.call に書いた "モジュール:関数" を呼ぶ（家の既存の呼び出し口を差す場所）
"""
from __future__ import annotations

import importlib
import re

from . import config

_THINK = re.compile(r"<think>.*?</think>", flags=re.S)


def resolve_model(key: str | None) -> str:
    """呼び名（llm.models のキー）→ 実際のモデル名。キーでなければそのまま名前として使う。"""
    c = config.load()["llm"]
    if not key:
        key = c.get("default_model")
    if not key:
        raise ValueError("モデルが決まっていません（設定の llm.default_model か、呼び名を渡してください）")
    return c.get("models", {}).get(key, key)


def _load_callable(spec: str):
    mod, _, fn = spec.partition(":")
    if not mod or not fn:
        raise ValueError(f"llm.call は 'モジュール:関数' の形で書いてください: {spec}")
    return getattr(importlib.import_module(mod), fn)


def call(model_name: str, prompt: str, timeout: int = 300) -> str:
    """モデルを1回呼んで、返事の文字列を返す。"""
    c = config.load()["llm"]
    backend = c.get("backend", "ollama")
    if backend == "python":
        text = _load_callable(c["call"])(model_name, prompt, timeout)
    else:
        import requests
        url = str(c.get("url", "")).rstrip("/")
        if backend == "ollama":
            r = requests.post(url + "/api/generate",
                              json={"model": model_name, "prompt": prompt, "stream": False}, timeout=timeout)
            r.raise_for_status()
            text = r.json().get("response") or ""
        elif backend == "openai":
            r = requests.post(url + "/v1/chat/completions",
                              json={"model": model_name, "messages": [{"role": "user", "content": prompt}],
                                    "stream": False}, timeout=timeout)
            r.raise_for_status()
            text = (r.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
        else:
            raise ValueError(f"知らない llm.backend です: {backend}")
    text = str(text or "").strip()
    if c.get("strip_think", True):
        text = _THINK.sub("", text).strip()
    return text
