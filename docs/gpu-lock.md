# GPU の順番待ち（gpu_lock）

GPU が1枚（例: 12GB）の家を想定した決まりです。大きい頭（LLM）が1つ乗るとほぼ埋まるので、絵・3D・OCR のような重い道具は、頭をおろしてから動かないとメモリが足りずに落ちます。逆に、重い道具が動いている間に頭が呼ばれて立ち上がると、また落ちます。そこで「GPU を使う前に順番を取る」決まりを1つ置きます。

## 2種類の順番

- **shared(誰が)**: 頭を1回呼ぶ間。何人でも同時に入れる。重い道具が持っている・待っている間は待つ（上限つき。超えたら `GpuBusy`）。
- **exclusive(誰が, need_mib)**: 重い道具。1人だけ。
  1. 新しい shared を止め、動いている shared が終わるのを待つ
  2. 空きメモリが `need_mib` に足りなければ、頭を順におろす
  3. それでも足りなければ、何もせずにエラー（`GpuBusy`）

ほかの決まり:

- 重い道具が優先（待ち始めたら、後から来た shared は追い越せない）。
- 処理が落ちても順番は残らない（OS のファイルロック。落ちた札は次に見た人が消す）。
- 同じスレッドの中は入れ子にできる（重い道具が中で頭を呼んでも、自分を待たない）。別スレッドはふつうに待つ。
- おろした頭は、道具が終わっても戻さない。次に呼ばれた時に、それぞれのサーバが立てる。

## どの頭をおろすか

- 道具は「何 MiB 要るか」（`gpu_mib` / `need_mib`）を宣言する。箱は**足りない分だけ**頭をおろす。全部はおろさない。
- 順番は設定 `unload_order`（先に書いた名前から）。書いていない物は Ollama（大きい順）→ llama-swap の順。
- `never_unload` に書いた頭はおろさない（小さい頭を常駐させたい家向け）。
- Ollama の頭は `/api/ps` で見て `keep_alive: 0` でおろす。llama-swap の頭は `/running` で見て `POST /api/models/unload/<名前>` でおろす。1つおろすごとに `nvidia-smi` で空きを測る。

## 軽い道具（話す・聞く・見る）

- `gpu_mib` を書かない・0 の道具は CPU の道具として扱い、順番を取らない。
- GPU を使う物だけ実測の値を書く。空きが足りていれば、exclusive に入っても頭は1つもおろさない。
- 画像を読む頭（VL モデル）に頼むのは「頭の呼び出し」なので shared。

## コマンド

```powershell
python -m llm_toolbox.gpu_lock status            # 今の持ち主・待っている数・GPU の空き（読むだけ）
python -m llm_toolbox.gpu_lock plan --need 8000  # 8000MiB 空けるなら、どの頭をおろすか（読むだけ）
python -m llm_toolbox.gpu_lock selftest          # 順番の決まりだけを確かめる（GPU・頭には触らない）
```

設定の見本は `examples/gpu_box.example.json`、llama-swap の見本は `examples/llama-swap.config.example.yaml`。
