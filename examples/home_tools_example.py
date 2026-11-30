# -*- coding: utf-8 -*-
"""
家の道具の足し方の見本（差し口）。

toolbox.json の "plugins" にこのモジュール名を書くと、箱が読み込んで register() を呼ぶ。
分野別の物（用語集・台帳・家の中の資料の検索など）は、箱のコードに入れずにこの形で足す。

  {"plugins": ["home_tools_example"]}     # このファイルが import できる場所（PYTHONPATH）にあること
"""


def glossary_lookup(args):
    """用語集を引く見本。中身は家の側で持つ（ここでは空の辞書）。"""
    glossary: dict[str, str] = {}
    word = str(args.get("word", ""))
    return {"word": word, "found": word in glossary, "meaning": glossary.get(word)}


def register(registry):
    registry.register(
        "glossary_lookup", glossary_lookup, "家の用語集を引く。args: word",
        input_schema={"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]},
    )
    # GPU を使う重い道具は gpu_mib を書く（toolbox.json の gpu.enabled が true なら順番待ちに入る）
    # registry.register("draw", draw, "絵を描く", gpu_mib=8000)
