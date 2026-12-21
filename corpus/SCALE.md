# 教師用の原文を300文から1,200文に増やす

同じ短単位辞書で、教師の量を増やす効果とパラメータを調整する効果を分けて比較する。
[最初の実験](README.md)で未解決だった「少量の学習で辞書の読み順が崩れる」問題も点検する。
この比較の出発点は[一字の読みを改善した辞書](POLYPHONES.md)。CPP の訓練用の頻度を
入れた版は使わない。辞書側の Qwen4 の回答は両群とも[同一132原本](../pos/results/EXPANDED.md)。

**分割修正を学習した配布版は PUD で F1 .82983。品詞候補と文の学習値も使った
実験版は .83443 だった。** 一方、教師用の原文を300文から1,200文に増やす効果だけを
比べると、分割 F1 に明確な差は見られなかった。未登録語の再現率にも変化がない。

## 原文の注釈と辞書の再集計

[同じ Qwen4-35B-A3B の設定](README.md)で、元の300文に新しい900文を追加した。
追加分は約26分24秒、入力1,380,809トークン、出力104,922トークン。
最初の300文からは初回の形式で検査を通った217文と、制約付きで再処理した83文を再利用した。
40文の診断例を含めて制約付き生成のキャッシュを123回参照した。

| 原文 | 語を連結して原文と一致 | 辞書未登録なし | 語釈との矛盾も除いた訓練文 | 訓練語数 |
|---|---:|---:|---:|---:|
| 300 | 300 | 269 | 258 | 2,002 |
| 1,200 | 1,200 | 1,082 | 1,049 | 7,914 |

原文の復元は形式の検査で、境界や読みの正しさまでは示さない。増量後の全9,124語で
未登録129箇所、語釈と矛盾する候補39箇所があった。問題が重なる文もある。
採用した1,049文は簡体の特徴を持つ358文、繁体332文、共通の字形359文。
最初に学習した258文は全て同じ注釈のまま含まれる。二重に数えた文はない。

句読点以外の6,727出現が1,854原本に対応した。GSD から対応が取れた56,275出現も
合わせると、11,645原本で観測が得られた。[保存済みの辞書側の回答](../pos/results/expanded.jsonl)
にこの集計を再結合した。132原本のうち観測が変わったのは60件、検査結果が変わったのは10件。
確認待ちは45件から49件になった。複数回観測されたヒントが変わったものが51件あったが、
元の121件の回答は全て再利用し、11件は従来どおり規則で処理した。**原本への再問い合わせは0回。**
[入力ハッシュと詳しい内訳](results/expansion-1200.json)を参照。

## 開発用の比較

以下は[語境界の修正](corrections/README.md)を加える前の段階。
各条件とも短単位の回帰例は40/40。CPP は開発用の9,129件、対比例は指定箇所の
境界・品詞・形態・読みが全て一致した件数を示す。

| 訓練文 | C | s | GSD 開発 F1 | CPP 一致率 | 対比例 / 40 |
|---|---:|---:|---:|---:|---:|
| 学習前の候補つき辞書 | — | — | .81589 | .91346 | 15 |
| 258・固定 | 1 | 0 | .81801 | .91763 | 19 |
| 1,049・固定 | 1 | 0 | .81761 | .91664 | 25 |
| 258・開発用で選択 | .1 | 2 | .81832 | .91982 | 18 |
| 1,049・開発用で選択 | .1 | 0 | .81911 | .91697 | 21 |

[300文からの12条件](results/scaled-300.json)と[1,200文からの12条件](results/scaled-1200.json)を掲載。
増量後の品詞つき行は1,319から3,206へ増えた。品詞・形態の接続行列はどちらも73×73。
品詞の付かない行は増量後も200,978行あり、全見出しの品詞辞書としては未完成。
繁簡の複製は[別の5条件](PARALLEL.md)で検証した。

## 独立した文での分割

[UD Chinese PUD](https://universaldependencies.org/treebanks/zh_pud/index.html) の
ニュース500文と百科事典500文、計21,415語を利用した。除外対象との重複は0文。
ここでの文字数優先も今回と同じ CC-CEDICT 原本で生成しており、2020年の配布物の測定ではない。

| 方式 | 分割 F1 | 全文一致 / 1,000 |
|---|---:|---:|
| 文字数優先 | .81295 | 117 |
| 短単位優先 | .82196 | 131 |
| 短単位＋分割修正224文（配布版） | .82983 | 148 |
| 258文・固定 | .82719 | 133 |
| 1,049文・固定 | .82668 | 137 |
| 258文・開発用で選択 | .82673 | 135 |
| 1,049文・開発用で選択 | .82668 | 137 |
| 258文・選択後に分割修正を結合 | .83439 | 151 |
| 1,049文・選択後に分割修正を結合 | .83443 | 154 |

- 分割修正を加える効果は短単位版に対して +.00787、95%区間 [+.00615, +.00955]。
  [150文版での初回測定](results/transfer-150.json)でも .82983 だった。そこから
  [開発用の誤りをもとに74文を追加](corrections/README.md)し、設定を固定して同じ PUD で再測定した。
  PUD の正解や評価結果を使った例文の作成・モデル選択はしていない。
- 1,049文の結合版は配布版に対して +.00461、95%区間 [+.00297, +.00617]。
  この差には品詞・句読点の登録と単語・接続コストの変更が含まれる。結合版も短単位の40例を維持。
  開発用対比例の全一致は23/40で、品詞と読みの選択には改善の余地がある。
- 教師を258文から1,049文に増やした差は、固定条件で −.00051、95%区間 [−.00167, +.00069]。
  結合版同士でも +.00005、95%区間 [−.00098, +.00106]。どの方式でも未登録語の再現は
  421/1,696（24.82%）。今回使ったのは全語が辞書にある訓練文に限られる。

[全測定値](results/transfer.json)に評価対象の件数、学習条件、結合後の辞書ハッシュと回帰例の結果を収録。
区間は同じ辞書を使って文を抽出し直した場合の変動で、教師を作り直した場合の変動は含まない。

## 条件

1. Tatoeba の同じ配布分から、元の各100文を含めて繁体字・簡体字・どちらにも現れる字形の
   各400文を使う。GSD の繁簡両版の開発・テスト、PUD のテストを追加の除外対象にする。
   元の保留60文は同じまま学習に使わない。新規900文だけを同じ Qwen4 の制約付き生成に渡す。
   初回300文は形式や読みの再検査を通った既存の回答をそのまま利用する。
2. [原本による検査](screen.py)を通った文から [MeCab の CRF](https://taku910.github.io/mecab/learn.html)
   を学習する。単語コストと接続コストに加える学習値の係数は最初の開発時に決めた0.002で固定。
   一字の同点を解く1点の差は学習によって反転し得る。そこで原本に明確な多数の読みがあるときだけ、
   別候補に追加のコストを与える。辞書内の最多の出現数を M、当該候補を N として、
   追加量は `s × ln((M+1)/(N+1))`。同じ語の異なる品詞には同じ値を与える。
3. [開発用の選択](calibrate.py)では正則化に関わる C を 0.1、1、10、追加の強さ s を
   0、0.5、1、2 とする。各12条件で短単位の回帰例が40/40、かつ学習前の候補付き辞書と比べて
   GSD 開発分割 F1 と CPP 開発用の読みの一致率が両方とも下がらないことを求める。
   CPP の開発文は訓練部分および当該学習文と空白を除いて一致する原文を外す。
   条件を満たすものから分割 F1、同点なら読みの一致率の順に選び、改善がなければ学習前を保つ。
   別に C=1、s=0 の固定条件も必ず残す。対比例40件や PUD は選択に使わない。
4. [UD Chinese PUD](https://universaldependencies.org/treebanks/zh_pud/index.html) r2.19
   （CC BY-SA 3.0）で分割を評価する。翻訳されたニュースと百科事典の文で、
   GSD や Tatoeba とは分割基準・文体に差がある。中国語の自然発話全体を代表しない。
   [評価コード](transfer.py)は辞書・原文注釈のハッシュと、小規模版で採用した全注釈が
   増量版にも同一内容で残っていることを確認する。GSD の両表記、CPP、教師文、回帰例にある
   同一文グループを除外する。単語の文字区間が両端とも一致した場合に正解とし、句読点も含める。
   未登録語だけの再現率は句読点を除外し、元の CC-CEDICT の両表記で未登録かを調べる。
   分割 F1 の差の区間は文単位で対応を保って2,000回復元抽出した95%区間。

## 再現

[コーパスの手順](README.md)の第5節までの原文と注釈、[CPP の入力](POLYPHONES.md#再現手順)、
Qwen4 のローカルサーバーを用意する。モデルの識別子も同じものを使う。前回の SQLite がない場合は
[手順の第2・3節](README.md)で最初の300文を処理してから進める。

```sh
curl -fL https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-PUD/r2.19/zh_pud-ud-test.conllu \
  -o work/sources/zh_pud-ud-test.conllu
python3 -m corpus.prepare work/sources/zh_gsd-ud-train.conllu \
  work/sources/zh_gsdsimp-ud-train.conllu work/sources/cmn_sentences_detailed.tsv.bz2 \
  work/corpus-1200 --per-script 400 --exclude-ud work/sources/zh_gsd-ud-dev.conllu \
  --exclude-ud work/sources/zh_gsdsimp-ud-dev.conllu --exclude-ud work/sources/zh_gsd-ud-test.conllu \
  --exclude-ud work/sources/zh_gsdsimp-ud-test.conllu --exclude-ud work/sources/zh_pud-ud-test.conllu
cmp work/corpus/holdout.jsonl work/corpus-1200/holdout.jsonl
python3 -m corpus.teacher work/grammar.sqlite work/corpus-1200/train.jsonl work/teacher-1200 \
  --grammar --reuse-ok work/teacher.sqlite --contrasts \
  --socket "$PWD/work/q4.sock" --model "$model" --limit 900
python3 -m corpus.screen work/teacher-1200/annotations.jsonl work/screen-1200
python3 -m corpus.evidence work/sources/zh_gsd-ud-train.conllu work/sources/zh_gsdsimp-ud-train.conllu \
  work/screen-1200/annotations.jsonl work/evidence-1200.jsonl
python3 -m pos.expand restore pos/results/expanded.jsonl work/restored-1200 --evidence work/evidence-1200.jsonl
python3 -m corpus.calibrate work/sources work/screen/annotations.jsonl pos/results/expanded.jsonl work/study-300
python3 -m corpus.calibrate work/sources work/screen-1200/annotations.jsonl pos/results/expanded.jsonl work/study-1200
python3 -m corpus.transfer work/sources work/study-300 work/study-1200 \
  work/screen/annotations.jsonl work/screen-1200/annotations.jsonl
python3 -m corpus.correct apply corpus/corrections/model.tsv work/study-1200/selected work/combined-1200
echo '大船吃水深。' | mecab -r /dev/null -d work/combined-1200 -Owakati
```

`study-300` と `study-1200` の中に `fixed`（係数共通）、`selected`（開発結果で選択）の
各辞書と `report.json` を保存する。分かち書きは `-Owakati`、品詞と読みの点検は
`-Oinspect` で行う。`transfer` は一時ディレクトリで結合版を評価する。最後の
`corpus.correct apply` で同じ辞書を手元に残せる。学習に使った Tatoeba の原文・著者名と SQLite は公開していない。

## 全原本の候補がある場合の追加学習

最初の実験では1,049文からだけ品詞のコストを学習した。
全件版では辞書の候補を手掛かりにして、学習用コーパスから利用できる語の範囲を広げた。
`corpus.calibrate` では次のオプションで個別に比較できる。

- `--base-csv` は[二字語のコスト](corrections/PAIRED.md)を学習した未タグ CSV。
- `--balance-punctuation` と `--punctuation-train` は
  [連続する句読点の境界](corrections/PAIRED.md)を学習する。
- `--aligned` はその2ファイルを GSD、GSDSimp の順で受け取り、
  [両表記に対応する既存候補](aligned.py)を文中の UPOS で絞る。
  品詞の大分類が両資料で同じで、原本の繁体字・簡体字、読み、品詞細分類、形態を
  一通りに決められる場合だけ採用する。原文の Translit は使わない。
  不明な語や曖昧な語に当たれば区間を切り、句読点以外が2語以上の連続区間を用いる。
  片側の文だけを投入し、既存教師と重なる文は使わない。
  たとえば「銀行／银行」から `yin2 hang2` を選べても、品詞の大分類だけでは同じ字の
  読みを決められなければ保留する。学習用で両資料が一致した半角・全角数字列の
  2,661例中2,658例が NUM だったため、MeCab の未知語クラス NUMERIC には
  `NUM,CARD,*,WORD` を与える。ピンインや英訳を推測する処理は行わない。
- `--cpp-prior` は [Park と Lee の CPP](https://www.isca-archive.org/interspeech_2020/park20c_interspeech.html)
  のうち [訓練用](https://github.com/kakaobrain/g2pM/tree/170526efad0a3ef9b55a9ad4579f73218f9be06c/data)
  の指定字だけから頻度を得る。CC-CEDICT にある同じ字形の読みが2回以上観測された文字で、
  従来の辞書内の対数ペナルティから `2 × log(1 + 観測回数)` を引き、最小値が0になるよう
  文字ごとにそろえる。辞書の声調や大文字小文字の表記に変更は加えない。
  CPP の原文や訓練用の頻度表は同梱しない。[配布元のライセンス](https://github.com/kakaobrain/g2pM/blob/170526efad0a3ef9b55a9ad4579f73218f9be06c/LICENSE)は
  Apache 2.0。

`--aligned` の場合は GSD 開発用の分割 F1、同じ区間で品詞の大分類も一致する F1、
CPP 開発用の指定字の読み一致率を同じ重みで比べる。
各指標が初期辞書以上、かつ短単位40例をすべて保つ候補から選択する。
CPP の訓練用および Qwen4 の教師文と空白を除いて一致した開発例は除外する。
語の組の接続コストは最後に加え、統合した辞書でも再度確認する。
