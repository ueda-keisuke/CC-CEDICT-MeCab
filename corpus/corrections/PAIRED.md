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
