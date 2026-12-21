# 分割の誤りを、正しい分かち書きから学び直す

気になる文を正しく区切り、同じ語が別の働きをする文も一緒に学習させる。
「把手」をいつも分割すると、取っ手を表す名詞まで壊れる。そこで「我 把 手 放 在 桌 上」と
「门 上 的 把手 坏 了」の両方を教える。元の単語・異読・語釈は全て保持する。

## Qwen4 版に自分の例を追加する

Python 3.10 以上と MeCab 0.996 の `mecab`、`mecab-dict-index`、`mecab-cost-train`、
`mecab-dict-gen` を PATH に置く。Qwen4 の再実行や学習用コーパスの取得は不要。
たとえば大学の名称を一語で取り出したいときの[追加例](institutions.example)を用意した。
この例は短単位を優先する配布辞書の学習には含めない。

```sh
mkdir -p work
cp corpus/corrections/institutions.example work/edits.txt
python3 -m corpus.adapt work/local --add work/edits.txt
for dic in before after
do
  printf '%s\n' '我在北京大學學習中文。' '他在北京工作。' | mecab -r /dev/null -d "work/local/$dic" -Owakati
done
```

配布 ZIP で試したところ、追加13文の全文一致は4文から13文に増えた。
開発用では484/488文から480/488文に減った。4文は大学名を分ける従来の正解と
利用者が指定した新しい境界が競合したため。ここでは短単位のままの辞書を配布し、
個人用の辞書を別のディレクトリに作る。

- [追加学習](../adapt.py)は毎回 [ZIP](../../pos/results/qwen4.zip) の原本と各ファイルの
  ハッシュを確認し、未変更の `before` と新規の `after` を作る。出力先は新しいディレクトリを使う。
  自分で例を足すときは `edits.txt` を更新するか、`--add` を複数回指定する。
- UTF-8 の1行に1文を書き、原本にある漢字語を空白で区切る。同じ文の繁簡は片方だけを渡す。
  「我 在 北京大學 讀書」と「我 在 北京 工作」のように前後が似た対照例も加える。
  `--check` で別のファイルを指定すれば、追加学習から外して分割を照合する。
- 学習に使うのは新たに渡した例だけ。MeCab の CRF が推定した語と語の接続コストを
  既存のコストに加えるため、以前の学習結果と競合して希望通りにならない場合もある。
  元の品詞候補、読み、単語コストを残し、表記が一対一に対応する場合は繁簡で差分を共有する。
  結果は `report.json` に記録する。`metrics.added.misses` は直らなかった例、
  `metrics.development.misses` はプロジェクトの短単位の基準から外れた例。
  大学名を一語にした場合も後者に入る。追加した文と同じ文は開発用の確認から外す。
  `model.tsv` は差分だけなので、ルートの辞書再生成には使わない。

## 品詞なしの辞書に自分の例を追加する

Python 3.10 以上と MeCab 0.996 の `mecab`、`mecab-dict-index`、`mecab-cost-train`、
`mecab-dict-gen` を PATH に置く。リポジトリ直下で実行する。モデルのダウンロードや API は不要。

```sh
mkdir -p work
cp corpus/corrections/extra.example work/edits.txt
# work/edits.txt を編集してから実行
python3 -m corpus.correct train work/my-dic --add work/edits.txt
for dic in before after
do
  printf '%s\n' '他用力拉开门。' '他用剪刀剪纸。' '這筆錢不能挪作他用。' | mecab -r /dev/null -d "work/my-dic/$dic" -Owakati
done
```

[追加例8文](extra.example)を使った実測。

| 配布版 `before` | 追加学習版 `after` |
|---|---|
| 他用 力 拉开 门 。 | 他 用力 拉开 门 。 |
| 他用 剪刀 剪纸 。 | 他 用 剪刀 剪 纸 。 |
| 這 筆 錢 不能 挪 作 他用 。 | 這 筆 錢 不能 挪 作 他用 。 |

- UTF-8 で1行に1文、単位の間は空白。先頭の `#` はコメント。末尾の「。！？!?」は省略できる。
  漢字表記の既存語を使う。読点や英数字のある文は、対象の境界が分かる前後の節を切り出す。
  語が原本にないときは停止する。読みや品詞を自動で補って新語を作る処理は行わない。
- `--add` は複数回指定できる。同じ原文や繁簡の別表記が元の訓練にあれば、
  追加側で1回分だけ置き換え、件数を `replaced` に記録する。追加側の中の重複はエラー。
  `--train` で最初の訓練ファイル一式を指定し直すこともできる。
- 出力先は毎回新しいディレクトリにする。`--add` のときは配布モデルを使った辞書が
  `before`、再学習した辞書が `after`。この2つをそのまま MeCab で使える。
  `report.json` の `after.metrics.added.misses` に直らなかった追加例と実際の分割が残る。
  `added` は訓練内の点検用。この例では一致が3件から8件になり、GSD 開発500文の分割は変化しなかった。
  この8文は追加の手順を試すために配布モデルと分けている。
- 比較用の `--check` は訓練と同じ原文のグループがあれば停止する。
  標準の短単位例と任意の `--gsd-dev` では重なった文を評価から外し、件数を `excluded` に記録する。
  `changes` の `gained` と `lost` で正しい区間の増減を、`with_losses` で一部でも失った文の数を確認する。

## 配布モデルを再現する

[train.txt](train.txt) 63文、[more.txt](more.txt) 47文、[contrast.txt](contrast.txt) 40文、
[additional.txt](additional.txt) 74文は
分割の失敗をもとにこのプロジェクト用に作成した例文。Qwen4 で注釈した自然文とは別に数える。
以下の `--gsd-dev` は[開発データ](../README.md)がある場合だけ付ければよい。

```sh
python3 -m corpus.correct train work/feedback \
  --check corpus/corrections/dev.txt corpus/corrections/test.txt corpus/corrections/check.txt corpus/corrections/probe.txt \
  --gsd-dev work/sources/zh_gsd-ud-dev.conllu
cmp work/feedback/model.tsv corpus/corrections/model.tsv
cmp work/feedback/after/cedict.csv cedict.csv
cmp work/feedback/after/matrix.def matrix.def
```

`--add` のない実験の `before` は接続コストを加える前の短単位版。`after` は配布版と同じ。
別の学習結果をリポジトリ直下の辞書に使う場合は `python3 cedict_to_csv.py --model work/my-dic/model.tsv`。
元の配布モデルでの再生成は引数なし、接続学習を外した比較は `--no-corrections`。
CSV と `matrix.def` を同時に再生成するので、[品詞なしの辞書を再ビルド](../../README.md#base)する。

## 学習方法

[MeCab の学習手順](https://taku910.github.io/mecab/learn.html)を使う。
[実装](../correct.py)は訓練文の中で一致する全ての辞書語を学習用の小辞書に入れ、
競合する境界も候補にする。繁体・簡体の関係が両方向とも一意のときだけ同じ ID を共有する。
「發／髮／发」のような合流では共有しない。別表記の訓練文を複製しない。

- 転記しただけの品詞や読みで正解を決めず、語の ID をラベルにして `BIGRAM PAIR:%L[0]/%R[0]`
  を学習する。`training/train.txt` は MeCab のタブ区切り、各文末は `EOS`。
  `mecab-cost-train` と `mecab-dict-gen` の結果から、文頭・文末・未知語を除いた語間の
  接続コストだけを取り出す。各見出しの単語コストは[短単位版](../../pos/SHORT.md)のまま。
- 最初の開発時に C を1と5、倍率を0.25、0.5、0.75、1、1.5、2で試した。
  以降は `--cost 5 --factor 1.5` に固定した。倍率を掛けた後、整数化して符号付き16ビットに収める。
  [保存した値](model.tsv)は倍率を反映済みで、前の語、次の語、コストの順。縦棒は同じ ID を持つ表記。
- [出力処理](../../word_context.py)は ID 0 を既定の接続に使う。2026-12-20 版では
  923表記、1,235行に ID を割り当てた。接続行列は658×658、非ゼロは1,759組。
  MeCab 0.996 は[未指定の値を0で初期化](https://github.com/taku910/mecab/blob/master/mecab/src/connector.cpp)し、
  [前の語の右 ID、後の語の左 ID の順](https://github.com/taku910/mecab/blob/master/mecab/src/connector.h)で参照する。
  ファイルで省略した部分もコンパイル後は密な行列になる。
- 品詞を学習した実験用辞書とは[後で組み合わせる](../SCALE.md)。
  `corpus.correct apply` は既存の品詞 ID に語ごとの区別を加え、接続コストを足す。
  二重に足すことを防ぐため、入力は分割修正を加える前の実験用辞書とする。

## 確認結果

| 接続学習前 | 配布版 |
|---|---|
| 请 把门 打开 | 请 把 门 打开 |
| 比赛 由 谁 把门 | 比赛 由 谁 把门 |
| 他 從 馬上 跳 下來 | 他 從 馬 上 跳 下來 |
| 他 馬上 回來 | 他 馬上 回來 |
| 大家 都 喜欢 吃水 果 | 大家 都 喜欢 吃 水果 |
| 这个 球 拍卖 了 多少 钱 | 这个 球拍 卖 了 多少 钱 |
| 一心 一意 | 一心一意 |

| 訓練文 | [dev](dev.txt) / 17 | [test](test.txt) / 20 | [check](check.txt) / 32 | [probe](probe.txt) / 16 | GSD 開発 F1 | 正解区間を失った文 / 500 |
|---|---:|---:|---:|---:|---:|---:|
| なし | 7 | 6 | 9 | 12 | .81528 | 0 |
| 63 | 17 | 14 | 未測定 | 未測定 | .81682 | 4 |
| 110 | 17 | 20 | 28 | 未測定 | .82045 | 8 |
| 150 | 17 | 20 | 31 | 13 | .82002 | 2 |
| 224 | 17 | 20 | 31 | 16 | .82040 | 1 |

4列の自作例は文の完全一致数。後から誤りを見て対比例を足したため、今はいずれも回帰テスト。
110文版より GSD 開発 F1 はわずかに低いが、元の正しい区間を失う文が減り、回帰例も改善した。
「我 用 力 拉 了 一下 把手」だけは「我 用力 拉 了 一下 把手」となった。
「用力」は語としても自然なため、基準を見直す余地がある。短単位と成語の40例は全て維持した。

150文版で「把 头」「学生会」の8文だけを追加した時点では、開発用の正解区間を1個失った。
さらに品詞つき実験版で「船 吃 水深」「出 门前」が見つかったため、周囲の表現と組にして
「吃水 深」と「水深」、「出门 前」と「门前」を学習した。
「打 電話」は[中国語 UD の動詞・目的語の基準](https://universaldependencies.org/zh/dep/compound-vo.html)
と GSD 学習用に合わせた。「睡覺」は従来の短単位例どおり一語。離合詞全体に同じ規則を強制しない。
途中で「美 國人」「個 人」への誤分割が生じ、国名と「人」、「個人」と「一 個 人」の対比例も加えた。
配布版では150文版から GSD 開発の正解区間が6個増え、失った区間はなかった。

[各段階の集計](../results/corrections.json)、
[読みと繁簡変換への影響](../POLYPHONES.md)、
[調整に使わなかった1,000文での評価](../SCALE.md)を参照。
