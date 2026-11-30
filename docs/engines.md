# エンジンの選び方（選択式）

箱にはエンジンもモデルも入っていません。家ごとに、自分の機械（VRAM・ディスク）と事情（商用で使うか）で選び、設定（`toolbox.json`）から差します。**箱の既定はありません。**
大きいソフト（GIMP などの絵のソフト）は、箱には入れず、それぞれの家が自分でつなぎます。

下の大きさ・ライセンス・対応状況は 2026-11-30 時点で調べた物です。入れる前に、各リポジトリの LICENSE と出どころ（公式か、変換版なら公式との照合）を確かめてください。

## 絵（`draw`）— 受け口は stable-diffusion.cpp（MIT）

単体のバイナリで Python 不要、コマンドで呼べます。設定の `draw.cmd` にコマンドの並びを書きます。

| モデル | 一式の大きさ | VRAM の目安 | ライセンス | stable-diffusion.cpp の対応 | 向き |
| --- | --- | --- | --- | --- | --- |
| FLUX.1 schnell | 約10GB（4ビット版。公式の重みのままなら約33GB） | 約7GB | Apache-2.0（文を読む部分の T5 は Apache-2.0、CLIP は MIT） | 本家が対応 | 商用でも使える・画質重視 |
| Sana-Sprint 0.6B | 約7.7GB（本体約2.4GB＋文を読む Gemma-2-2B 約5.2GB） | 小さめ | 本体 Apache-2.0。ただし Gemma-2-2B は Gemma 独自の規約 | フォーク版が要る | 軽くて速い。規約を確かめられる家向け |
| SDXL-Turbo | 約3.7GB（4ビット版） | 小さめ | Stability の研究用寄り（商用不可） | 本家が対応 | 個人で試すだけの家向け |
| SD1.5 系 | 約2〜4GB | CPU でも回る（約2GB のメモリ） | モデルごとに確認（CreativeML OpenRAIL-M など） | 本家が対応 | いちばん軽い。世代は古い |

4ビット版などの変換版は第三者が配っている物が多いので、使うなら公式の重みと照合して記録を残すのがおすすめです。

## 話す（`speak`）

| エンジン | 大きさ | ライセンス | メモ |
| --- | --- | --- | --- |
| Kokoro-82M（公式の `kokoro` パッケージ） | 重み約330MB | Apache-2.0 | CPU で実時間より速い。日本語の読み（`misaki[ja]`）は、配布の都合で Python 3.12 以下が入れやすい |
| VOICEVOX | — | エンジンと声ごとに規約あり | 家が選ぶ。CPU 版なら `gpu_mib` は 0 |

OpenAI 互換の `/v1/audio/speech` を出すサーバ（例: Kokoro の HTTP サーバ）なら、`speak.kind` を `http` にしてつなげます。

## 聞く（`transcribe`）

| エンジン | 大きさ | ライセンス | メモ |
| --- | --- | --- | --- |
| whisper.cpp（公式の CPU 版） | 本体約9MB＋モデル（base 約150MB／small 約490MB） | MIT（モデルも MIT） | Python 不要。`whisper-cli -m モデル -f {in} -otxt -of {out}` |

## 3D（`image_to_3d`）

| エンジン | 大きさ | VRAM の目安 | ライセンス | メモ |
| --- | --- | --- | --- | --- |
| TripoSR | 重み約1.7GB＋GPU 版 PyTorch | 約6GB | MIT（コードも重みも） | 部品の1つ（torchmcubes）は組み立て道具が要る |

## GPU の順番

GPU を使うエンジンは、設定に `gpu_mib`（要るメモリの量）を書きます。`gpu.enabled` が true なら、道具は GPU の順番（[gpu-lock.md](gpu-lock.md)）に入り、足りない分だけ LLM の頭をおろしてから動きます。
