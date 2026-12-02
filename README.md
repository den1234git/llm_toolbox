# llm_toolbox（道具箱）

個人の LLM が、**自分で道具を使い、自分で確かめ、自分で直す**ための小さな道具箱です。
人間が使う画面はありません。説明も結果もテキスト／JSON で、呼ぶのは LLM（とそれを動かすコード）です。

## 考え方

- **道具は「手」、枠は「目」**。道具はできることを増やし、枠（作る→確認→直す）は自分の出来を見る目を育てる。
- **登録された道具だけが使える**。任意のコードを実行する万能道具は入れない。
- **実行と数えはコード、モデルは読む・書く・報告する**。計算・日付・文字数のような事実は道具に任せる。
- **できたふりをしない**。直らなければ `gave_up`、壊れれば `failed` と書いて返す。
- **家ごとの物は箱の外**。パス・モデル名・人格名・用語集・台帳の中身はコードに書かず、設定ファイルとプラグインで差し替える。
- 道具の結果は候補です。採るかどうかは人間が決めます。

## 初期状態と拡張

- **初期状態**: 枠（受け口・作る→確認→直す・GPU の順番）と、軽い道具（計算・日付・時間・ファイル・整形・メモ・翻訳）だけ。依存は `requests` だけで、入れたらすぐ使えます。
- **拡張**: 重い物（絵・3D・声・文字起こし・画像を見る頭・PDF・画面操作）は、箱には差し口と選択肢の一覧だけがあり、本体は家が選んで足します。
  - エンジンの選び方: [docs/engines.md](docs/engines.md)（大きさ・ライセンス・対応状況つき。箱の既定はありません）
  - 設定の実例: [examples/extensions/](examples/extensions/)（`toolbox.json` の `include` に並べるだけ）
  - Python の部品: `pip install "llm_toolbox[pdf]"`、`"llm_toolbox[browser]"`、`"llm_toolbox[opus]"`
- 入っていない差し口は消えずに残り、呼ぶと「未設定: 何を足せば使えるか」を文で返します。モデルに見せる道具の一覧には出しません（小さいモデルが迷わないように）。

## 入っている物

| 物 | 中身 |
| --- | --- |
| `registry` | 道具の登録と受け口。`call_tool(caller, tool, args)` は例外を外に出さず `{"ok", "result" / "error"}` を返す。呼び出しは `tool_log.jsonl` に記録（本文は残さず、道具名・引数の名前・成否・秒数だけ）。一覧は MCP の `tools/list` に寄せた形でも出せる |
| `loop` | 作る → 自分で確認 → 自分で直す の枠。回数（既定3・最大5）と時間（既定20分）に上限。結果と経過を `loop_logs/` に残す |
| `adapter` | モデルが書いた `{"tool": ..., "args": {...}}` を拾って道具を呼び、結果を短い文にして返す配線。一覧には道具ごとの呼び方の見本を出し、続きの文には毎回 元の問いとこれまでの結果を入れる（小さいモデルが問いを見失わないように）。失敗したときは正しい呼び方の見本を添えて返す |
| `llm` | モデルを1回呼ぶ口。Ollama / OpenAI 互換（llama-server・llama-swap など）/ 家の Python 関数 を設定で選ぶ |
| `gpu_lock` | GPU の順番待ち。頭を1回呼ぶ `shared` と、重い道具の `exclusive`（足りない分だけ頭をおろす）。プロセスが落ちても順番は残らない |
| 道具 `calc` | 式の計算（`eval` を使わず、四則・べき・丸めなどだけを読む） |
| 道具 `date_calc` / `now` / `elapsed` | 日付の差・日数を足す・曜日、今の日時、経過時間 |
| 道具 `count_text` | 文字数・行数・単語数・バイト数 |
| 道具 `file_read` / `dir_list` / `text_search` | 読む・並べる・探す（行番号つき）。UTF-8 と Shift_JIS を読める |
| 道具 `file_write` / `file_copy` / `file_move` | 書く・コピー・移動。既にある物は黙って上書きしない |
| 道具 `file_delete` | 2段階。1回目は確認の札を返すだけ、2回目に札を渡すと `trash/` へ移す（本当には消さない）。札が返ったら人に聞き直さず、同じ path で続けて呼ぶ。説明文と1回目の戻り値でそう案内している |
| 道具 `file_trash` | 1回で `trash/` へ移す（元に戻せる）。普通の「消して」はこちらに当たる。結果に `verified_gone`（実際に無くなったか）を入れる。小さいモデルは2段階の `file_delete` をほぼ通せなかった（10回ずつで成功 8/40）ため |
| 道具 `zip_make` / `zip_list` / `zip_extract` / `file_hash` | ZIP（外へ出る名前・大きすぎる中身は弾く）、ハッシュの計算と照合 |
| 道具 `text_format` / `convert` / `text_extract` / `text_diff` | 整える（全角半角・空白・重複行など）、JSON ⇄ CSV ⇄ Markdown の表、抜き出し、差分 |
| 道具 `memo_write` / `memo_read` / `memo_search` / `log_search` | 長期メモ（呼んだ子ごと。共有も可）と、道具の呼び出し記録の検索 |
| 道具 `look_image` | 画像を見て問いに答える（画像を読める頭に OpenAI 互換の口で頼む。設定 `vision` があるときだけ） |
| 道具 `transcribe` / `speak` | 聞く（文字起こし）・話す（WAV）。エンジン（whisper.cpp・Kokoro など）はコマンドか OpenAI 互換の口で設定から差す。設定があるときだけ |
| 道具 `browser_*` | 画面を文で見て操作する（playtest 型）。押せる物に番号をつけて返し、番号で押す。開けるのは roots の中のファイルと許した宛先だけ（[Playwright](https://playwright.dev/python/) が入っているときだけ） |
| 道具 `draw` / `image_to_3d` / `check_image` | 絵・3D を作る差し口（stable-diffusion.cpp・TripoSR などのコマンドを設定から差す。`gpu_mib` で GPU の順番に入る）と、絵の機械の確認（開けるか・形式・大きさ。依存なし） |
| 道具 `translate` | 日本語 ⇄ 英語の翻訳。上限を超えたら切らずにエラー。機械の確認（文字種・数字・曜日・長さ）つきの枠でも回せる |
| 道具 `pdf_*` | 記入できる PDF を作る・読む・埋める・確定する（[acroforge](https://github.com/san64777/acroforge) が入っているときだけ） |

ファイルの道具が触れるのは、設定の `files.roots` に書いたフォルダの中だけです（既定は `toolbox_data/workspace/` だけ）。パスは `根の名前:中のパス`（例 `docs:メモ.txt`）で渡し、結果にも家の本当のパスは出しません。

## 使い方

Python 3.10 以上。

```powershell
pip install -e .            # 本体（依存は requests だけ）
pip install -e ".[pdf]"     # PDF の道具も使う
pip install -e ".[opus]"    # 翻訳に opus-mt（CTranslate2, CPU）も使う
pip install -e ".[browser]"; playwright install chromium   # 画面の道具も使う
```

設定は `examples/toolbox.example.json` を `toolbox.json` という名前で写して書き換えます（今いるフォルダの `toolbox.json`、または環境変数 `TOOLBOX_CONFIG` のパスを読みます）。

```powershell
python -m llm_toolbox list                       # 道具の一覧
python -m llm_toolbox list --mcp                 # MCP の tools/list の形
python -m llm_toolbox call calc --in req.json    # 道具を1回呼ぶ（req.json に {"expr": "2*(3+4)"}）
python -m llm_toolbox loop "お題" --dry-run      # 枠の段取りだけ表示（モデルは呼ばない）
python -m llm_toolbox loop "お題" --model general --rule "200字以内"
python -m llm_toolbox translate-loop --in req.json
python -m llm_toolbox config                     # 読み込んだ設定を表示
```

PowerShell 5.1 は外部コマンドに渡す引数から `"` を落とすので、JSON は `--in` でファイルから渡すのが確実です。

プログラムから:

```python
from llm_toolbox import call_tool, run_loop

r = call_tool("agent-a", "date_calc", {"from": "2026-11-30", "to": "2026-12-25"})
# {"ok": True, "result": {"days": 25, ...}}

res = run_loop("お題", make=my_make, check=my_check, fix=my_fix, max_rounds=3)
# res["status"] は passed / gave_up / failed
```

## 小さいモデルに使わせるとき

`adapter.chat_with_tools(caller, ask, 問い, only="auto")` で、問いの言葉から道具を2〜4個に絞って見せます（`picker.py`）。
2026-11-30 に 3B・9B のモデルで試したところ、道具が30近く並ぶと 3B は1つも使わなくなり、絞ると計算・日付・ファイル読み・削除の2段階まで通るようになりました。
`only=["calc", "date_calc"]` のように名前で渡すこともできます。
`require_tool=True` を渡すと、道具を1度も使わずに出した答えを受け取らず、1回だけ言い直させます（試験で、3B のモデルが画面を開きもせずに「クリアした」と答えたため）。手がかりの言葉は、登録の `keywords` か設定の `picker.keywords` で家ごとに足せます。

## 家の道具を足す（差し口）

箱のコードは書き換えません。モジュールに `register(registry)` を置き、`toolbox.json` の `"plugins"` にモジュール名を書きます。見本は `examples/home_tools_example.py`。

```python
def register(registry):
    registry.register("glossary_lookup", glossary_lookup, "家の用語集を引く。args: word",
                      input_schema={"type": "object", "properties": {"word": {"type": "string"}}})
    registry.register("draw", draw, "絵を描く", gpu_mib=8000)   # GPU を使う道具は量を書く
```

`gpu_mib` を書いた道具は、`gpu.enabled` が `true` なら `gpu_lock.exclusive` に入ってから動きます（抜け道はありません）。書かない道具は CPU の道具として扱い、順番を取りません。順番待ちの決まりは [docs/gpu-lock.md](docs/gpu-lock.md)。

## 安全のための決まり

- 書き込み先は `data_dir`（既定 `toolbox_data/`）の中だけ。保存名は安全な文字に置き換える（`../` で外に出られない）
- ファイルの道具は `files.roots` の中だけ。`..` やリンクで外へ出ようとしたら弾く
- 消すのは2段階で、ごみ箱へ移すだけ
- 回数・1回の呼び出し・全体の時間に上限
- 入力が上限を超えたら、勝手に切らずにエラーを返す
- 記録に本文は残さない

## テスト

モデルも GPU も呼ばずに、決まりだけを確かめます。

```powershell
python -m unittest discover -s tests -v
```

## 依存とライセンス

商用で使えるライセンス（MIT / Apache-2.0 / BSD）の物だけを使います。

| 依存 | 必須か | ライセンス |
| --- | --- | --- |
| requests | 必須（Ollama / OpenAI 互換の口を使うとき） | Apache-2.0 |
| acroforge | 任意（PDF の道具） | Apache-2.0 |
| ctranslate2 | 任意（opus-mt） | MIT |
| sentencepiece | 任意（opus-mt） | Apache-2.0 |
| playwright | 任意（画面の道具） | Apache-2.0 |
| llama-swap | 任意（別プログラム。モデルの出し入れ） | MIT |

モデルそのもの（翻訳・絵など）のライセンスは、モデルごとに家の側で確認してください。
絵・声・文字起こし・3D のエンジンは選択式で、箱の既定はありません。大きさ・ライセンス・対応状況の一覧は [docs/engines.md](docs/engines.md) にあります。

## これから

- 話す・聞く・絵・3D のエンジンをつないだ実機での確かめ（今は偽のエンジンでのテストだけ）
- 個別の外部接続（Web 検索など）は、箱には入れずプラグインの差し口から足す

- 台帳: 受付番号ごとの記録（見立て・直しの回数・機械の確認の結果・自己採点・採否）と、採用数・率の集計
- 枠の前後: 使う前の「見立て」の1行と、提出時の自己採点
- 確認パックの差し替え（絵: ファイルが開けるか・サイズ、など）

## ライセンス

MIT（[LICENSE](LICENSE)）
