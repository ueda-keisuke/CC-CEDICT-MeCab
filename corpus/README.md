# 先に原文から学習データを作る

1. 原文を一度だけ数え、学習と評価を分ける。
2. 文に対して Qwen4 で短単位、文中の品詞、形態、読みを同時に求める。
3. 対応が確認できた出現だけを辞書の原本 ID で集計する。繁簡の複製は作らない。
4. その結果を使って辞書の原本1行ずつの検討に進む。最後に MeCab 用に投影し、学習する。

[全件版の学習](../pos/FULL.md#全件の回答から学習し配布用辞書を作る)と
[評価方法](EVALUATION.md)を別にまとめた。
以下の初回実験は `12ad745` 時点の短単位辞書で実施した。
リポジトリ直下の比較用 CSV には[一字の読みの優先順位](POLYPHONES.md)と
[分割の修正例から学習した接続コスト](corrections/README.md)が含まれる。
Qwen4 に渡す原文を4倍に増やした比較は[別の計測](SCALE.md)にまとめた。
当時の測定を再現するには、[CPP の比較用ビルド](POLYPHONES.md#再現手順)を実行して
第4・5節の `corpus.train` に `--base-csv work/polyphones/source_order/cedict.csv` を追加する。
指定を省略するとリポジトリ直下の CSV の単語コストを使う。
学習中は分割修正用の接続 ID をいったん外す。学習済みの品詞 ID と組み合わせるには
`corpus.correct apply` を使う。

## 1. 原文と利用条件

- [UD Chinese GSD](https://universaldependencies.org/treebanks/zh_gsd/index.html) と
  [GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/index.html) の r2.19 は
  CC BY-SA 4.0。後者は OpenCC による変換に人手修正を加えた資料。同じ文に
  `parallel_id` が付くため、異なる書き方の対応を調べるのに使う。
  GSD の Translit は読みの正解としない。例えば訓練部分の「銀行」24例はいずれも
  `yínxíng`。辞書の `yin2 hang2` と食い違う。
- [Tatoeba の Mandarin Chinese](https://downloads.tatoeba.org/exports/per_language/cmn/) は
  [配布案内](https://tatoeba.org/en/downloads)に従い
  [CC BY 2.0 FR](https://creativecommons.org/licenses/by/2.0/fr/) の詳細版を使用。
  話者や地域の代表性を仮定しない。著者名のない行を除外し、文 ID、著者名、リンク、
  ライセンスを原文・注釈と共に残す。`train.txt` は内部で使う入力で、これだけでは
  帰属表示を含まない。原文を含む派生物を配布する場合は帰属情報・変更点も添える。
- [OpenCSG のウェブコーパス](https://huggingface.co/datasets/opencsg/Fineweb-Edu-Chinese-V2.2)
  も検討した。最初の比較には文ごとの出所を追える資料と対応する繁簡の対を選んだ。
  原文、モデル、個人名を含むローカルの記録はリポジトリに追加しない。

リポジトリ直下で実行。Tatoeba は随時更新される。取得した版はローカルに保管し、
`sources.json` の SHA-256 を比較する。出力には未使用のディレクトリ名を指定する。

```sh
mkdir -p work/sources
cd work/sources
curl -fLO https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSD/r2.19/zh_gsd-ud-train.conllu
curl -fLO https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSD/r2.19/zh_gsd-ud-dev.conllu
curl -fLO https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSDSimp/r2.19/zh_gsdsimp-ud-train.conllu
curl -fLO https://downloads.tatoeba.org/exports/per_language/cmn/cmn_sentences_detailed.tsv.bz2
cd ../..
python3 -m corpus.prepare work/sources/zh_gsd-ud-train.conllu \
  work/sources/zh_gsdsimp-ud-train.conllu work/sources/cmn_sentences_detailed.tsv.bz2 \
  work/corpus --exclude-ud work/sources/zh_gsd-ud-dev.conllu
```

2026-12-20 の照合では 3,997 対、98,614 語。3,988 対で表記が変わった。
変わった 35,692 語の内訳は次の通り。句読点も含む。

| 同じ位置の繁体表記と簡体表記に完全一致する原本の読み | 語数 |
|---|---:|
| 一つ | 25,755 |
| 複数 | 6,068 |
| この組み合わせなし | 3,869 |

**学習上の重みは原文1文につき1回。** 繁簡の両方を辞書の表層形として検索できることと、
訓練文を倍にすることは別の判断になる。「发」は發と髮の両方に対応する。
単独の文字置換で文を増やすと、正しい単語や読みの判定まで保証できない。
[複製の効果を比べた実験](PARALLEL.md)でも、同じ文から作ったものは同じデータ区分に置いた。

詳細版 89,484 文から、短い漢字文と指定した句読点に絞る。1文字対と UD の位置対応から
字形の連結成分を作り、句読点を落とした同一グループをまとめる。この処理は重複を避けるためで
原文の書き換えには使わない。字形が異なる別語をまとめ過ぎる、意訳の重複を見逃す可能性がある。
GSD の訓練文、指定した除外ファイル、開発用の対比例と分割例を候補から外す。
グループのハッシュで学習側と保留側を分ける。GSD の片側だけにある文字を手がかりに
hant、hans、shared 各100文を学習用、各20文を保留用として採る。両方の特徴がある文は除外。
shared は由来不明。字形から地域・方言を推測しない。この試行で英数字や長文は測れない。

## 2. 文に注釈を付ける

[Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) の
[Q4_K_M](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/tree/3491e7cd686ae33d406931faf76db98fc6cb9c06)
を3分割とも取得し、[ハッシュ](../pos/results/README.md#実行条件)を確認する。
llama.cpp build 13368 で確認。MODEL は最初の分割ファイル。ソケットは自分専用の場所に置く。

```sh
llama-server -m "$MODEL" --offline --host "$PWD/work/q4.sock" --no-webui \
  --no-slots --no-mmproj --reasoning off -c 12288 -np 1 -t 4
```

別端末のリポジトリ直下で実行。`--model` は使用者が記録する版の識別子で、実際の重みは
サーバーの起動時に決まる。診断40文を省略する場合は `--contrasts` を外す。
プロンプトには正解を含めない。

```sh
model='Qwen4-35B-A3B-Q4_K_M@3491e7cd686ae33d406931faf76db98fc6cb9c06/llama.cpp-7b923e60a/reasoning-off/12288'
python3 -m corpus.teacher work/teacher.sqlite work/corpus/train.jsonl work/teacher \
  --socket "$PWD/work/q4.sock" --model "$model" --limit 340 --contrasts
```

[指示](teacher.md)と[品詞表](../pos/inventory.json)で文ごとに1回問い合わせる。短単位の候補、
読みが複数ある綴りの選択肢を添える。同じ読みで繁簡の対が複数ある場合は両方の字形を指定させる。
数字や大文字も比較する。未知語、未解決の読み、原文のずれ、形式違反のある文は学習に使わない。
検査を通った結果にも誤りは残る。人手で確定した正解とは区別して扱う。

- `annotations.jsonl` に出典、文字オフセット、候補の原本 ID、除外理由、診断を保持。
- `train.txt` の1行は表層形、タブ、品詞4欄・読み・繁体・簡体・*。文末に EOS。
  診断、未完の文、保留分は入らない。`report.json` には除外数と診断の一致数を出す。
- SQLite は初回の要求を送る前に ID を記録。中断・失敗分を再試行するときだけ
  `--retry-failed` と新規呼び出し上限 `--limit` を指定する。各試行を保存。
  成功分は再検査して利用する。設定や同一 ID の要求が変わったら停止する。
  出力先だけ変えて `--socket`、`--model`、`--limit` を外すとネットワークなしで再生できる。

## 3. 制約と中間集計

この節は処理途中の集計。同じ文に二重に重みを付けないため、辞書に渡すのは
次節の検査済み `work/final-evidence.jsonl` だけにする。

```sh
python3 -m corpus.evidence work/sources/zh_gsd-ud-train.conllu \
  work/sources/zh_gsdsimp-ud-train.conllu work/teacher/annotations.jsonl work/evidence.jsonl
```

GSD は両表記に完全一致する原本が一つで、両側で UPOS も同じ場合だけ加算。
Qwen4 の注釈は、訓練文を復元できて読み・字形・原本 ID が一致したものから
表記、品詞と形態、前後の品詞を数える。集計単位は語義ごとの頻度より粗い。
訓練用の例文から新しい意味を自動的に確定しない。

### 入力の順序を守る制約

最初の実験で、自由な文字列を許す JSON Schema では「一／套」の直後に同じ「一套」を
生成する例があった。[llama.cpp の GBNF](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)
を使い、[入力の文字位置を状態とする規則](grammar.py)も実装した。
句読点は単独の PUNCT。既知語はその表記だけの読みから選び、未知の連続語は4文字まで許す。
単字の離合詞を禁止する。未知語と複数の読みから選べない語は引き続き確認対象。
対応は指定の漢字と句読点、1～64文字。全ての文境界が妥当とは限らない。

```sh
python3 -m corpus.teacher work/grammar.sqlite work/corpus/train.jsonl work/grammar \
  --grammar --reuse-ok work/teacher.sqlite --contrasts \
  --socket "$PWD/work/q4.sock" --model "$model" --limit 340
python3 -m corpus.evidence work/sources/zh_gsd-ud-train.conllu \
  work/sources/zh_gsdsimp-ud-train.conllu work/grammar/annotations.jsonl work/combined.jsonl
```

`--reuse-ok` は元のキャッシュを再検査し、通った学習文をそのまま使う。
診断40文は方式の比較用なので繰り返し測る。追加の指示も異なるため、差は文法単独の効果ではない。
初回からこの制約を使うなら `--grammar` だけを指定し、再実行時は同じキャッシュを使う。

## 4. 原本による検査と MeCab の学習

文全体で原本と整合するかを検査し、辞書に渡す集計を最後に確定する。
例として `也 Ye3` は姓なので、副詞として使われた文をそのまま採らない。
すべての語釈で明示条件と矛盾する場合は、読みや品詞を無断で上書きせず、
原文 ID と位置を `review.jsonl` に残す。未知の「很多」と人名は、同じ辞書未登録でも
単位の誤りか語彙の不足かを別途調べる。語釈が明示的に制約していない品詞の誤りは残り得る。

```sh
python3 -m corpus.screen work/grammar/annotations.jsonl work/screen
python3 -m corpus.evidence work/sources/zh_gsd-ud-train.conllu \
  work/sources/zh_gsdsimp-ud-train.conllu work/screen/annotations.jsonl work/final-evidence.jsonl
python3 -m corpus.train work/screen/annotations.jsonl work/train
python3 -m corpus.evaluate work/train work/sources/zh_gsd-ud-dev.conllu work/evaluation
```

実験ツールは Python 3.10 以上。学習には MeCab 0.996 の `mecab`、
`mecab-dict-index`、`mecab-cost-train`、`mecab-dict-gen` を PATH に置く。
[MeCab の学習手順](https://taku910.github.io/mecab/learn.html)に沿い、配布用のファイルを
上書きせず、新規の実験ディレクトリ内で実行する。

- `seed` は全表層と短単位コストを維持し、訓練文で出たタグと形態の組を原本 ID ごとに展開する。
  同じ原本の両表記に同じ候補を付与するが、学習文そのものは増やさない。
  入力にない読みや同音語にラベルを転用しない。句読点は独立に追加する。
- 訓練時の正解照合は `eval-size = 7`。品詞・形態4欄と読み・繁体字・簡体字を使う。
  未知語の照合は4欄。訓練時に辞書にない仮想ノードが追加されたら失敗とする。
  [rewrite.def](rewrite.def) と [feature.def](feature.def) は
  単語側で繁簡表記・読みと品詞を、接続側で品詞・形態の組を扱う。
  語釈や例文によって接続表を膨らませない。
- `learned` は CRF 学習値だけの辞書。生成時に全行の表記・読み・英訳・ラベルを元と照合する。
  ガウス事前分布の強さに関わる学習パラメータ C は `--cost` で指定。初期値1、スレッド1。
- 比較用に、元の単語コストに学習した単語コストの係数倍を加え、接続コストにもその係数を掛ける。
  いずれも四捨五入の同点は偶数に寄せ、符号付き16ビット範囲に制限する。
  `--weights` で比較点を指定できる。標準では 0.0005 から 0.25 の9点。
  短単位40例をすべて保つ範囲で開発 F1 が上がった候補を `evaluation/selected` に残す。
  改善がなければ seed を残す。文脈40例は別に測り、選択基準には使わない。

## 初回の結果

[入力ハッシュと標本数](results/sources.json)。Tatoeba の2026-12-19配布分を使用。
判定用に置いた60文は訓練・辞書入力・係数選定の全てから外した。診断40文は
[既存の開発用対比例](../pos/contrasts.tsv)で、答えを隠した文の指定箇所だけを評価した。

| 段階 | 原文を復元 | 学習可能 | 学習語数（句読点込み） |
|---|---:|---:|---:|
| 最初の出力を現行の検査で再生 | 286/300 | 217 | 1,671 |
| 合格分を再利用し83文を制約付きで処理 | 300/300 | 269 | 2,110 |
| 原本と矛盾する11文を除外 | 300/300 | 258 | 2,002 |

最終内訳は hans 85、hant 82、shared 91。辞書未登録は31文35箇所。
Qwen4 の指定箇所における境界・品詞・形態・読みの全一致は初回28/40、
制約と追加指示の併用で29/40。どちらも境界と読みだけなら35/40。
文の推論は初回340回と追加123回。検査前の元の回答はキャッシュに残す。
本番に適用する前に、分かち書き基準の異なるデータや翻訳調の文による偏りを検討する必要がある。

集計に採ったのは GSD の56,275出現と、Qwen4 の1,714出現（句読点を除く）。
合わせて11,124原本に観測あり。内713原本に Qwen4 の観測あり。
CRF の教師にはこのうち文単位の Qwen4 の注釈だけを使った。
GSD の頻度をそのまま読み・語義つきの訓練データにはしない。

初回、辞書側の追加候補を入れる前に、258文で5,854素性を学習した。接続表は60×60、
非ゼロ3,094。学習に使わなかった UD GSD 開発500文・12,665語で次を確認した。
分割 F1 は完全一致する文字区間で計算する。短単位の基準と UD の基準は一致しない。

| 条件 | UD 開発 F1 | 短単位の全分割一致 / 40 | 対比例の境界＋読み / 40 | 対比例の全一致 / 40 |
|---|---:|---:|---:|---:|
| seed | .8159 | 40 | 19 | 5 |
| learned | .7547 | 19 | 26 | 14 |
| seed + 0.002 × learned | .8171 | 40 | 26 | 11 |
| seed + 0.01 × learned | .8173 | 39 | 26 | 11 |

この段階では学習例が少なく、多くの語に品詞が付いていない。学習値だけに置き換えると
「研究／生命」などに影響する。係数の違いで大きな精度差があるとは結論できない。
比較に使った開発データで得た値であり、未知の文章での性能は別に測る。

[繁簡の追加学習を比較した5条件の実験](PARALLEL.md)でも、この段階で訓練文を倍にする利点は確認できなかった。
その後、GSD の訓練部分から動詞の目的語・補文の組み合わせと量詞も集計に加えた。
依存関係を使える見出しは補文・目的語が1,917件、量詞が620件。補文は動詞単位で記録し、
量詞は clf → 数詞・限定詞 → 被修飾語の経路をたどる。これらの観測は語義の一意な判定には使わない。

<a id="heldout"></a>
## 5. 辞書の拡張後に固定したモデルの評価

上の集計の後に[132原本の品詞などを取得](../pos/results/EXPANDED.md)し、その候補を追加して
同じ258文で学習し直した。語釈から生成した例文や類義語は学習に使っていない。
学習値の接続表は73×73、非ゼロ4,704。CRF の学習値だけでは GSD 開発 F1 は .7503、
短単位の回帰例は20/40。短単位コストに学習値の0.002倍を加えた条件を開発用の基準で選び、
係数を固定した。開発 F1 は .8180、短単位40/40、対比例で境界と読みは30/40、
品詞・形態を含む全一致は20/40。[学習条件と9点の比較](results/training.json)を参照。

UD r2.19 のテスト用500文対。学習・開発・回帰例と同じ文のグループを両表記で照合して
ペアごとに除外する設定で、今回は該当0件。各表記12,010語の完全一致区間で F1 を測った。
両表記は同じ文に由来するので、独立の1,000文とは数えない。

| 分割 F1 | 文字数優先 | 短単位 | 短単位＋学習値 | 学習版と短単位の差の95%区間 |
|---|---:|---:|---:|---:|
| 繁体字 GSD | .7791 | .8115 | .8140 | [+.00040, +.00457] |
| 簡体字 GSDSimp | .7805 | .8132 | .8156 | [+.00018, +.00454] |

区間は同じ文を対応させた2,000回のブートストラップ。学習のやり直しによる変動は含まない。
主な改善は短単位化による。学習版には品詞追加や句読点の登録も含まれ、CRF 単独の効果は分離できない。
文全体の一致は短単位と学習版で繁体46文、簡体48文と同数。未登録語の再現率は3方式で変わらず、
繁体393/1,159、簡体388/1,134。ここでの未登録語は句読点を除き、原本のどちらの表記にもない語。
短文中心の少量の教師と、限定した品詞候補での結果なので、学習版の配布は見送る。
[全測定値とハッシュ](results/heldout.json)には適合率・再現率・対象語数も収録した。

### 再現

第4節までを終えたら、[保存済みの回答](../pos/results/expanded.jsonl)で辞書の候補を増やす。
開発用の基準で選んだ辞書は `work/evaluation-extended/selected` に保存される。

```sh
python3 -m corpus.train work/screen/annotations.jsonl work/train-extended --answers pos/results/expanded.jsonl
python3 -m corpus.evaluate work/train-extended work/sources/zh_gsd-ud-dev.conllu work/evaluation-extended
curl -fL https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSDSimp/r2.19/zh_gsdsimp-ud-dev.conllu \
  -o work/sources/zh_gsdsimp-ud-dev.conllu
curl -fL https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSD/r2.19/zh_gsd-ud-test.conllu \
  -o work/sources/zh_gsd-ud-test.conllu
curl -fL https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSDSimp/r2.19/zh_gsdsimp-ud-test.conllu \
  -o work/sources/zh_gsdsimp-ud-test.conllu
python3 -m corpus.heldout work/sources work/screen/annotations.jsonl \
  work/evaluation-extended/selected work/heldout.json
```
