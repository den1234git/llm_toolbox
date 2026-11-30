# -*- coding: utf-8 -*-
"""
kokoro_say.py — 公式の kokoro パッケージ（Apache-2.0）で、文のファイルを WAV にする小さな入口。
speak 道具の "cmd" から呼ぶ。

  Python 3.12 で:
    pip install "kokoro>=0.9.4" "misaki[ja]" soundfile
  Windows（pyopenjtalk の配布物がない）では:
    pip install --only-binary=:all: pyopenjtalk-plus fugashi jaconv mojimoji
    pip install unidic-lite
    pip install --no-deps "misaki==0.9.4"
    pip install "misaki[en]==0.9.4" "kokoro==0.9.4" soundfile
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
    ap.add_argument("--rate", type=int, default=24000, help="書き出す標本化周波数（whisper に渡すなら 16000）")
    a = ap.parse_args()
    text = open(a.text_file, encoding="utf-8").read().strip()
    lang = "j" if a.voice[:1] == "j" else "a"           # 声の頭文字が言葉（j=日本語, a=米英語）
    pipe = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    chunks = [audio for _, _, audio in pipe(text, voice=a.voice)]
    if not chunks:
        raise SystemExit("声ができませんでした")
    wav = np.concatenate([np.asarray(c, dtype=np.float32) for c in chunks])
    if a.rate != 24000:                                    # 簡単な線形補間で周波数を変える
        n = int(len(wav) * a.rate / 24000)
        wav = np.interp(np.linspace(0, len(wav) - 1, n), np.arange(len(wav)), wav).astype(np.float32)
    sf.write(a.out, wav, a.rate, subtype="PCM_16")


if __name__ == "__main__":
    main()
