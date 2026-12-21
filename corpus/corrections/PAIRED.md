# 短単位の修正と複合語の保護

[全原本の品詞候補を使う辞書](../../pos/FULL.md)のために、MeCab の接続コストを
再学習した。[学習済みの値](paired.tsv)は前後の語の組に対する非ゼロの差分3,282組。
原本にない単語は追加せず、異読と長い見出しも候補として残す。
語の両表記が互いに一意に対応する場合だけ同じ接続コストを共有する。

```text
字典中的词语       → 字典 中 的 词语
他的話一語中的     → 他 的 話 一語中的
台中的天氣         → 台中 的 天氣
他的手指很长       → 他 的 手指 很 长
他现在十分满意     → 他 现在 十分 满意
现在是十点十分     → 现在 是 十 点 十 分
```

## 追加例だけでは何が起きたか

[元の224文](README.md)に[数量表現・方位詞・動詞などの126文](short-train.txt)
を加えた。「字典中的词语」で「中的」が「的を射る」を意味する
`zhong4 di4` として選ばれる誤りが直った。一方「中」と「的」のつながりを
広く学んだことで、台中まで「台／中」に分かれる例が生じた。
「的／人」が強くなって「人口」の内部にも境界が入った。

[再学習処理](../protect.py)は、まず [UD Chinese GSD](https://universaldependencies.org/treebanks/zh_gsd/index.html)
r2.19 の学習用3,997文を両辞書で解析する。追加学習で失った2文字以上の正解区間を探し、
元の辞書でも正しく切れていた隣の語と組にする。両語とも CC-CEDICT にある漢字語に限り、
繁簡をまとめて重複を除き、既存の例と評価用の文を除外した。
得られた110組と、[別途作った複合語などの14例](short-contrast.txt)を加え、
計474例で再学習した。修正例を増やす過程で開発用の誤りを参照した。

## 品詞を追加する前の比較

同じ短単位の基礎辞書に、語の組の学習結果だけを反映した。学習時の C は5、
コストの倍率は1.5で固定。区間の増減は224文版との比較。

| 学習例 | GSD 学習用で増えた／失った正解区間 | GSD 開発用で増えた／失った正解区間 | GSD 開発 F1 | 新しい開発例の全文一致 |
|---:|---:|---:|---:|---:|
| 224 | — | — | .82040 | 8/26 |
| 350 | 403 / 118 | 69 / 9 | .82381 | 26/26 |
| 474 | 364 / 6 | 48 / 0 | .82338 | 26/26 |

474例版を採用した。350例版と比べて開発 F1 はわずかに下がるが、
既存の正解を壊す箇所を減らせた。
[開発用26文](short-dev.txt)は調整に使用した。[別の30文](short-check.txt)の全文一致は
224文版の10件から25件に増えた。30文は同じ種類の誤りを狙って作った例であり、
自然文全体の正答率を示さない。標準の短単位40例はすべて一致。
[数値と入力ハッシュ](../results/protection.json)では別の確認用ファイルにも含まれる
2文を重複集計せず、残りの38文を集計した。文の品詞や読みを学習した辞書は別に評価する。

## 再現

[コーパスの準備](../SCALE.md#再現)で使う GSD と GSDSimp の訓練・開発・テストおよび
PUD のテストを `work/sources/` に置く。訓練例を抽出するのは GSD 学習用のみ。
MeCab のコマンドを PATH に置き、リポジトリ直下から実行する。

```sh
python3 -m corpus.protect work/sources work/protected
cmp work/protected/refined/model.tsv corpus/corrections/paired.tsv
cmp work/protected/report.json corpus/results/protection.json
echo '字典中的词语' | mecab -r /dev/null -d work/protected/refined/after -Owakati
```

`work/protected/gsd-pairs.txt` と学習ログは手元にだけ生成する。
UD Chinese GSD の資料と CC-CEDICT を加工した辞書データの配布条件は
[CC BY-SA 4.0](../../LICENSE)。[コーパスの出典](../README.md#1-原文と利用条件)を参照。

## 句読点が未知語になる場合

`char.def` の SYMBOL は辞書に登録した文字にも未知語候補を作る。初期の品詞実験では
学習に出た句読点の事前コストが −400、未知語候補が −3200 だったため、
ほとんどが未知語になっていた。`corpus.train` と `corpus.calibrate` で
`--balance-punctuation` を指定すると、学習を始める前に句読点にも
`unk.def` から読んだ SYMBOL の値を与え、選択を学習値に委ねる。

さらに `--punctuation-train` に [GSD](https://universaldependencies.org/treebanks/zh_gsd/index.html)
と [GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/index.html) の
学習用 CoNLL-U を指定できる。[抽出処理](../punctuation.py) は並行する文の ID と
語数を検査し、句読点かどうかの注釈が異なる位置を除く。各表記内で2回以上観測した
非 ASCII の句読点の隣接例と、そこに現れなかった単独の句読点を用いる。
繁簡で重なる断片は1回だけ使う。r2.19 の場合、`」，` と `”，` のような違いを
保持し、計41例・72記号・23字種。これらは Qwen4 が注釈した1,049文とは別に記録する。
辞書の検証と梱包を行う `corpus.bundle` にも同じ2ファイルを指定する。

```sh
python3 -m corpus.tags work/full/combined \
  work/phase1/sources/zh_gsd-ud-dev.conllu work/phase1/sources/zh_gsdsimp-ud-dev.conllu
```

[評価処理](../tags.py) は MeCab の第一候補を使う。同一区間かつ大分類の品詞が
UPOS と一致すれば正解。未付与 `*` と未知語 `UNK` は不正解に含める。
分割 F1 と品詞込みの F1 は語数で集計する。句読点だけで改善した量が分かるよう、
正解が PUNCT 以外の語の区間再現率・品詞込み再現率も別に示す。

## 文ごとに教師ラベルを見直す

先に Qwen4 が [Tatoeba](https://tatoeba.org/en/downloads) の原文を解析し、
検査を通った1,049文から見出しごとのヒントを作った。その後、語ごとの回答と
文ごとのラベルの違い、同じ字に複数の読み・字形がある箇所を点検した。
兼類や、文脈で補語や方位詞になる用例はそのまま残せるよう、
[修正表](labels.tsv)に対象の文 ID と開始位置を明記した。文脈を確認して作った
機械による修正であり、話者による全件の校閲は経ていない。

- 「得」は結果や程度を導く助詞なら `de5`、義務なら `dei3`、取得なら `de2`。
  [教育部《重編國語辭典修訂本》](https://dict.revised.moe.edu.tw/dictView.jsp?ID=1928&la=0&powerMode=0)
  と原本を参照。「得救」「值得」「贏得」などは文中で一語に戻した。
- [北京語言大学の離合詞の説明](https://manage.eblcu.cn/specls/cls/401053/course/1/1/sid003.htm)
  に沿い、「睡覺」は `SEP`、「看見」は `WORD` とした。どちらも連続していれば一語。
- 「看」「嗎」「跑」では文脈に合う読みへ、「㝡／最」「傢／家」などでは
  その文に合う繁簡の組へ修正した。元の異読や異体字も引き続き辞書に残る。

[処理](../revise.py)は学習用のコピーだけを作る。原本と同じ繁簡・読みの組が
実在し、元のラベル・開始位置・連結後の文字列が一致することを検査する。
原文や個人名は修正表に入れない。文の出典と帰属はローカルの出力に引き継ぐ。
Qwen4 への送信履歴を再検証するときは、修正前のヒントを使う。

[変更記録](../results/revisions.json)は258文、309箇所。25箇所で語をまとめ、
総語数は句読点込みで7,914から7,887に変わった。残りは読み80、繁簡の組47、
品詞92、形態80で、同じ箇所で複数の変更をした場合を含む。

## 二字語の学習と、語の組の再学習

短単位を優先しても、長い見出しの一部分とその隣の字が結合する場合がある。
「島上工事」が「島／上工／事」になる例を受け、[MeCab の学習機能](https://taku910.github.io/mecab/learn.html)
で語ごとの調整値も推定した。[学習スクリプト](../unigram.py)は次の資料を用いる。

| 出所 | 入力文・例 | 既知の漢字語が連続する区間 |
|---|---:|---:|
| 分割の修正例 | 488 | 488 |
| Qwen4 が注釈し、検査を通過した文 | 1,049 | 1,173 |
| GSD 学習用、繁体字側のみ | 3,997 | 14,936 |

未知語・数字列・句読点などをまたいで断片をつなげない。出所をまたいで同じ文を
二重に数えず、GSD から抽出した110組も語単独の学習では再度加えない。
一意に対応する繁簡は同じ素性にする。単語コストの学習には表記の UNIGRAM のみを
使い、品詞と語の組の学習とは分ける。

GSD の境界には「研究／生」「聯合／國」「美／元」など、この辞書で一語としたい例もある。
[中国語 UD の資料](https://universaldependencies.org/zh/tokenization.html)にも
接辞の扱いに差がある旨の説明がある。そこで単語の学習値は結合を抑える向きにだけ使い、
対象を二字の漢字語に絞った。固定表現や、修正例・Qwen4 の文で一語として
採用した表記は除外する。C は1、倍率は0.6。開発用の例で条件を比較した。
[修正後の学習結果](splits.json)は3,005表記・3,063行に適用する。同じ表記の全候補に同じ差を
与え、単語コストの変更だけで異読の順序が変わるのを避ける。

二字語の学習だけでは「中／医」「路／口」といった誤分割も増えた。
[124例](lexemes.txt)を追加して語の組を計598例で再学習した。
この段階では非ゼロ4,294組だった。
次の例は学習と調整に使った種類の文で、独立した評価に含めない。

```text
開始構築島上工事    → 開始 構築 島 上 工事
学校里共有十五个班  → 学校 里 共 有 十 五 个 班
这块土地由两人共有  → 这 块 土地 由 两 人 共有
中國人民銀行        → 中國 人民 銀行
```

### 前後の語を変えても境界を保つ

「馬來西亞」単独では正しくても「從馬來西亞」は「從／馬／來／西亞」になった。
「從／馬／上」で学んだ接続コストが、次の語の先頭の「馬」でも強く働くため。
「在／家庭」「美國／人口」「寫／字典」にも似た問題があった。
[対照例76文](links-train.txt)を語の組の学習にだけ加え、合計674例で再学習した。
学習時の C は5。倍率を1.5から1に下げた。
この段階で非ゼロの接続コストは4,878組。

| 途中版の比較 | [前後を変えた39例](links-dev.txt) | 短単位40例 | GSD 開発 F1 |
|---|---:|---:|---:|
| 598例、倍率1.5 | 15 | 40 | .84199 |
| 674例、倍率1 | 39 | 40 | .84326 |

どちらも品詞学習は見出し5,443件時点、次節の短単位の追加学習は8,021件時点の
回答を使用。39例は例文の追加や倍率の選択にも使った開発用である。
「請把頭盔放下」では方向を表す「放／下」、「我們要放下成見」では
比喩的な「放下」を一語とするなど、本辞書での分け方の選択を含む。

### 語境界で「行」の読みが変わる場合

「一行字」の「一行」を一語にすると、代表団を意味する `yi1 xing2` が選ばれる。
「一／行／字」と区切れば「行」の読みを数詞に続く `hang2` として
[文脈の学習](../POLYPHONES.md#前後の品詞も使って同じ表記の候補を選ぶ)で選べる。
一方、代表団については「市长／一行／来访」とまとまりを残したい。
「有個會要開」でも、歴史書の「會要」を取り違えないようにした。
「只有／努力／才／能／成功」と名詞の「音樂／才能」なども含む
[81例](homographs-train.txt)を加え、755例で再学習した。
[接続コストの差分](lexical.tsv)は非ゼロ5,414組。

8,021件の回答で学習した途中版で、[調整用の28例](homographs-dev.txt)の
全文一致は15件から28件へ。従来の674例と短単位等の122例の一致を保ち、
GSD 開発用500文での分割 F1 は前後とも .84305 だった。
この28例は失敗を見て例文を追加するためにも使った。
「下／星期」や、経験を表す「走／过」を短くする等の判断は文脈によっても変わる。

### 再現方法

上で抽出した `gsd-pairs.txt` と[選別済みの文](../SCALE.md#再現)を使う。
単語の学習には `corpus.unigram train`、語の組の学習には `corpus.correct train` を使う。
既存の学習値を使う場合は最後の `apply` だけでよい。

```sh
src=work/sources
corr=corpus/corrections
python3 -m corpus.revise work/screen-1200/annotations.jsonl work/revised
cmp work/revised/report.json corpus/results/revisions.json
python3 -m corpus.unigram train "$src/zh_gsd-ud-train.conllu" \
  work/revised/annotations.jsonl work/word-model
cmp work/word-model/splits.json "$corr/splits.json"
python3 -m corpus.correct train work/word-pairs --add "$corr/short-train.txt" \
  --add work/protected/gsd-pairs.txt --add "$corr/short-contrast.txt" \
  --add "$corr/lexemes.txt" --add "$corr/links-train.txt" \
  --add "$corr/homographs-train.txt" --cost 5 --factor 1 \
  --check "$corr/dev.txt" "$corr/short-dev.txt" "$corr/links-dev.txt" \
  "$corr/homographs-dev.txt" --gsd-dev "$src/zh_gsd-ud-dev.conllu"
cmp work/word-pairs/model.tsv "$corr/lexical.tsv"
python3 -m corpus.unigram apply "$corr/splits.json" work/prior.csv
```

`work/prior.csv` は品詞学習前の中間ファイルで、左右の接続 ID は未設定。
`corpus.calibrate` に `--base-csv work/prior.csv` を指定し、品詞学習の後で一度だけ
`corpus.correct apply` で `lexical.tsv` を反映する。

## 繁簡を組にした見出しごとの分割案を学習する

[分割案を扱う処理](../units.py)は、語の組の接続コストを合成した辞書から始める。
Qwen4 が「一語」を選んだだけでは「浙江省」などの分割を変更しない。
原本の繁簡の対応と読みが一意で、モデルの判定が不確実でない見出しについて、
次の条件で候補を選ぶ。

- 既存の規則で分かれる見出しで、全品詞候補が `IDIOM` なら一語とする。
  「咄咄逼人」のように、原本に成語を示す英語の注記がない場合も含む。
  「一掃而光」のような参照だけの見出しは、[直接の参照先と照合する条件](../../pos/FULL.md)
  を満たして成語と判定できた場合だけ保護する。
  品詞と分割の提案が矛盾した場合は成語を優先する。
- 人名・地名を一語と判定し、規則が提案する途中の境界の直後が小文字で始まり、
  大文字と小文字を区別した場合にはその構成語が原本にない場合、一語として学ぶ。
  「馬來西亞」の後半 `xi1 ya4` を「西亞」`Xi1 Ya4` と取り違えるような場合が
  該当する。「雷州半島」の後半は `Ban4 dao3` と大文字で始まるため、普通名詞の
  「半島」`ban4 dao3` と大文字小文字が違っても結合させない。
- 反対に、今まで一語だったものを分けるには、繁簡両方の書き方と音節が
  構成語に一致し、GSD と GSDSimp の学習用の同一区間にも提案どおりの境界が
  あり、ほかの境界が観測されていないことを求める。

実際の MeCab で単独の見出しを解析し、すでに両表記で目標を満たすものは学習から除く。
残りを繁簡で重複させずに表記の UNIGRAM で学習する。C は5、倍率は1.5。
目的と逆の符号やゼロは使わない。見出し全体の単語コストにだけ反映し、構成語の
コストは変更しない。どちらかの表記で狙った境界にならなければ補正を外し、
再コンパイルして確認する。単独の確認と、前後の語を含めた文での評価は区別する。

```sh
python3 -m corpus.units work/combined pos/results/paired.jsonl.gz \
  work/sources/zh_gsd-ud-train.conllu work/sources/zh_gsdsimp-ud-train.conllu work/units
echo '咄咄逼人' | mecab -r /dev/null -d work/units/dictionary -Owakati
```

`units.json` に見出しの ID、理由、必要な境界、学習した差分、検査できなかった ID を残す。
元の語釈・読み・表記は変えない。
