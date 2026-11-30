# 拡張の実例

箱の初期状態は「枠＋軽い道具」だけで、入れたらすぐ使えます。重いエンジンは拡張で、家が選んで足します。
ここにあるのは、作者の家で選んだ一式の設定の実例です。**箱の既定ではありません。** 選び方は [../../docs/engines.md](../../docs/engines.md)。

使い方: `toolbox.json` の `include` に足したいファイルを並べます。中のパスは、自分の家の置き場所に書き換えてください。

```json
{
  "include": ["examples/extensions/transcribe-whisper-small.json",
              "examples/extensions/draw-flux-schnell.json"]
}
```

| ファイル | 足す道具 | エンジン | ライセンス | 大きさ／VRAM |
| --- | --- | --- | --- | --- |
| `transcribe-whisper-small.json` | `transcribe` | whisper.cpp（CPU 版）＋ ggml-small | MIT | 約500MB／GPU なし |
| `speak-kokoro.json` ＋ `kokoro_say.py` | `speak` | Kokoro-82M（公式の `kokoro` パッケージ） | Apache-2.0 | 約330MB／GPU なし |
| `translate-cat.json` | `translate` の engine | CAT-Translate 1.4B（Ollama に入れた物） | MIT | 約1.5GB |
| `vision-llama-server.json` | `look_image` | 画像を読める頭（llama-server ＋ mmproj） | 頭による | 3B 級で数GB |
| `draw-flux-schnell.json` | `draw` | stable-diffusion.cpp ＋ FLUX.1 schnell | MIT ＋ Apache-2.0 | 約10GB（4ビット版）／約7GB |

入っていない差し口は消えずに残り、呼ぶと「未設定: 何を足せば使えるか」を文で返します。モデルに見せる道具の一覧には出ません。
