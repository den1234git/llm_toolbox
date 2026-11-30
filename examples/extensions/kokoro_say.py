# -*- coding: utf-8 -*-
"""
kokoro_say.py — 公式の kokoro パッケージ（Apache-2.0）で、文のファイルを WAV にする小さな入口。
speak 道具の "cmd" から呼ぶ。

  pip install "kokoro>=0.9.4" "misaki[ja]" soundfile
  python kokoro_say.py --text-file in.txt --out out.wav --voice jf_alpha

重みと声は、初回に公式の置き場（hexgrad/Kokoro-82M）から取られる。
"""
import argparse

import numpy as np
import soundfile as sf
from kokoro import KPipeline


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text-file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--voice", default="jf_alpha")
    a = ap.parse_args()
    text = open(a.text_file, encoding="utf-8").read().strip()
    lang = "j" if a.voice[:1] == "j" else "a"           # 声の頭文字が言葉（j=日本語, a=米英語）
    pipe = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    chunks = [audio for _, _, audio in pipe(text, voice=a.voice)]
    if not chunks:
        raise SystemExit("声ができませんでした")
    sf.write(a.out, np.concatenate([np.asarray(c) for c in chunks]), 24000)


if __name__ == "__main__":
    main()
