# 辞書を入れ替えて同じ文を解析する

[比較プログラム](assess.py)は、各辞書を一時ディレクトリでビルドし、
同じ MeCab の第一候補を測定する。

| 結果中のキー | 辞書 |
| --- | --- |
| `original` | [2020年の初版](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/tree/61e2794c475313adf241b739fcde8acb4520c1ea)のソース |
| `short` | ルートにある2026年の全読みを残した短単位辞書。品詞なし、224例で接続コストを学習 |
| `qwen4` | [繁簡を一組にして注釈した辞書](../pos/FULL.md)と学習済みの接続コストを収めた ZIP |

初版からの差には見出しの増減、CSV の修正、未知語の扱い、読みの選び方なども含まれる。
`short` からの差にも品詞と分割例の追加、読みの学習など複数の変更がある。
この実験だけでは Qwen4 単独の寄与は分からない。

## 2026年12月20日版の全125,603件を使った結果

[テスト結果](results/evaluation.json)と[計測記録](results/benchmark.json)は
[配布 ZIP](../pos/results/qwen4.zip)からビルドした辞書を使用した。
元データと重複の除外リストから再計算したところ、評価の JSON はバイト単位で一致した。

| テスト | 文 | 2020年版 分割 F1 | 短単位版 分割 F1 | Qwen4版 分割 F1 | Qwen4版 分割＋品詞 F1 | 境界一致時の品詞正解率 |
|---|---:|---:|---:|---:|---:|---:|
| GSD 繁体字 | 496 | 77.85% | 81.57% | **84.43%** | 69.37% | 82.15% |
| GSDSimp 簡体字 | 496 | 77.98% | 81.63% | **84.58%** | 69.51% | 82.19% |
| PUD | 1,000 | 81.44% | 82.98% | **85.31%** | 74.70% | 87.56% |

短単位版に対する分割 F1 の差と95%区間は、GSD が +2.86 ポイント（+2.38～+3.33）、
GSDSimp が +2.95（+2.46～+3.42）、PUD が +2.33（+2.00～+2.66）。
PUD で新たに正解した区間は802、逆に失った区間は119。全文で分割が一致したのは
148文から179文になった。短単位版と比べ、共通の未知語の再現率は3資料とも変わらず、
順に387/1,145（33.80%）、384/1,122（34.22%）、421/1,685（24.99%）だった。

- CPP の多音字は全部で9,356箇所。声調を含む音節の一致は初版7,295（77.97%）、
  短単位版8,521（91.08%）、Qwen4版9,040（96.62%）。短単位版から575箇所改善し、
  56箇所で新たに誤った。1箇所は音節を対応付けられなかった。
- 簡体字から繁体字への変換は、並行する496文中の全文一致が397文から403文に増えた。
  変更が必要な5,204字のうち、正しく置き換えたのは5,062字から5,069字。
  変える必要のない字を変えた例も27字から29字に増えた。逆方向は両辞書とも
  450文で全文一致、必要な変更のうち5,097字に成功した。
- [開発用の短単位](corrections/PAIRED.md#配布用辞書での確認)は484/488例で全文一致。
  [読みと字形](corrections/forms-dev.tsv)は32/32例、文脈を変えた対象位置での読みは
  40/40例で一致した。境界と品詞・形態も求めると35/40例。
  「道观」「白发」「忘不了」「过河」を一語にし、「我在北京。」では「在」を介詞と判定した。
  これらは調整に使った例で、上表とは別の集計。

### 実行速度とサイズ

macOS arm64、MeCab 0.996。各回に51,792文、改行を除いて1,914,900字を処理した。
小数第2位までの MiB は 1,048,576 バイトを単位とする。

| 辞書 | 文字/秒 | 最大常駐メモリの中央値 | コンパイル後の4ファイル |
|---|---:|---:|---:|
| 2020年版 | 5,956,500 | 11.78 MiB | 24.84 MiB |
| 短単位版 | 5,735,618 | 13.11 MiB | 27.68 MiB |
| Qwen4版 | 4,810,074 | 55.25 MiB | 79.20 MiB |

Qwen4版は短単位版より処理速度が約16%下がった。
接続表は4,964 × 4,940で、`matrix.bin` だけで49,044,324バイトを占める。
上の測定では Qwen4 本体をロードしない。

## 比較する文

[UD Chinese GSD](https://universaldependencies.org/treebanks/zh_gsd/index.html) と
[GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/index.html) は
繁体字と簡体字で並行するデータなので同じ ID の組を使う。
[PUD](https://universaldependencies.org/treebanks/zh_pud/index.html) は別の翻訳文。
UD はいずれも r2.19。読みは [CPP](POLYPHONES.md) の対象字の印を除いた全文を入力する。

`--split test` では教師文、短単位・語の組の例、文脈・項構造の確認例、
GSD 両表記と CPP の訓練・開発用に現れた文を除く。
[重複検出](prepare.py)では、辞書と訓練用の対応から結んだ繁簡を同一視し、
句読点や空白などを除く。実際に解析する文の表記は変えない。
GSD、PUD、CPP の順に重複を除く。CPP で同じ文に複数の対象字がある場合も
最初の1例を使う。除いた UD の ID と CPP の0始まりの行番号は `excluded` に残す。
過去の実験でも同じ公開テストセットの集計値を掲載している。調整には開発用を使う。

- 分割 F1 は、句読点と未知語も含めて開始・終了位置が一致した語を全体で集計。
  `change_from_*` の区間は同一の文を対応させて2,000回復元抽出した
  分割 F1 の差の95%区間。`oov` は3辞書のどれにも表記のない金標準の語
  （句読点を除く）のうち正しく区切れた割合。
- `upos.labeled_f1` は分割と UPOS が同時に正しい語の F1。
  `*` や `UNK` は正解に数えない。`accuracy_on_aligned` は境界一致時だけの品詞正解率。
  [本辞書の品詞体系](../pos/README.md)と UD の注釈方針には差がある。
- `cpp` は指定された一字の声調番号付き音節のみを比較。大文字小文字の差を無視し、
  対応を決められなかった例も分母に含める。`gained` と `lost` は `short` に対する増減。
- `conversion` は同じ長さの文対で参照表記への変換を照合。初版は未知文字を保持しないため
  `short` と `qwen4` だけを比較する。`binary_bytes` は辞書本体、未知語辞書、
  文字情報、接続表の4ファイルのバイト数の合計。
- `development` は調整に使った例であり、上記のテストとは別に扱う。
  `short_units` は[短単位](../pos/short.txt)と[分割の対照例](corrections/PAIRED.md)。
  [文脈を変えた40例](../pos/contrasts.tsv)の `pinyin_at_target` は、
  たとえば「道观」を一語として解析したときも、指定した「观」の位置で
  `guan4` なら読みが正しいと数える。こちらは地名・人名等の大文字も区別する。
  `qwen4_strict.all` は指定された語の境界、読み、品詞細分類、形態のすべてが
  同時に合った数。「道观」の中の「观」が単独の語でなければ、この条件では除かれる。
  `forms` は[簡体字32文](corrections/forms-dev.tsv)の指定した位置について、
  期待する繁体字と読みがそれぞれ合うかを集計する。`both` は両方が合う件数。
  この32文も調整用。開発・学習の例は同じ文の繁簡を含めて最終評価から除く。

## 保存結果を再現する

Git の初版までの履歴、Python 3.10 以上、`mecab` と `mecab-dict-index` を用意する。
公開した除外リストを利用すれば Qwen4、学習用の文や実行 DB は不要。
リポジトリのルートで次を実行する。

```sh
mkdir -p work/sources/cpp
ud=https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese
for name in GSD GSDSimp PUD
do
  lower=$(printf '%s' "$name" | tr '[:upper:]' '[:lower:]')
  file=zh_$lower-ud-test.conllu
  curl -fL "$ud-$name/r2.19/$file" -o "work/sources/$file" || exit 1
done
cpp=https://raw.githubusercontent.com/kakaobrain/g2pM/170526efad0a3ef9b55a9ad4579f73218f9be06c/data
for file in test.sent test.lb
do
  curl -fL "$cpp/$file" -o "work/sources/cpp/$file" || exit 1
done
python3 -m corpus.assess work/sources pos/results/qwen4.zip work/evaluation.json \
  --replay corpus/results/evaluation.json
cmp work/evaluation.json corpus/results/evaluation.json
python3 -m corpus.bench work/sources pos/results/qwen4.zip work/evaluation.json work/benchmark.json
```

新しい除外リストを作るには [学習入力](../pos/FULL.md#全件の回答から学習し配布用辞書を作る)
と [保護した語の組](corrections/PAIRED.md#再現)が必要。上記の `--replay` の代わりに
`--teachers work/revised/annotations.jsonl --protected work/protected/gsd-pairs.txt` を使う。
開発用の比較は `--split dev` を付ける。

[速度計測](bench.py)は macOS または Linux 用。除外後の全 UD 文を順番に繰り返し、
5万文以上にする。`-Owakati` の出力から全入力を復元できることを確認した後、
辞書の順番を毎回ずらして6回ずつ測る。ファイルからの読み込み、プロセス起動と出力を含み、
出力先は `/dev/null`。改行を含めない文字数を経過時間で割った値と、MeCab プロセスの
最大常駐メモリの中央値を示す。辞書のコンパイルや注釈の生成は計測に含めない。
マシンやキャッシュ状態、MeCab のビルドで値が変わる。
