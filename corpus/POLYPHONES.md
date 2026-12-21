# 同じ一字の読みと字形を選ぶ

短単位に分けると、一字の候補を文中で選ぶ機会が増える。従来の辞書は原本で最後に出た行を
優先するため、「飲食觀」の「觀」が `guan4`（道観）、「我的」の「的」が `di4`（的）になった。
表層形ごとに最小コストを維持して、この同点の扱いだけを変えた。

## 配布用の辞書

[読みの優先順位](../short_units.py)は同梱の CC-CEDICT から再現できる。
複数字の見出しの中で、繁体・簡体・ピンインの音節数が揃う漢字列だけを使う。
一字ずつ位置を合わせ、**繁体字・簡体字・声調番号付き音節の組**の出現数を数える。
大文字と小文字を区別するので、姓の `Guan4` と `guan4` は別になる。
一字の同じ表層に複数の候補があるとき、最多の組が一つに絞れ、出現が2回以上なら、その候補を
他より1点安くする。それ以外は原本の最後の候補を優先する。複合語に含まれる頻度なので
単独の発話での頻度を表すものではない。

- 「觀／观」の場合、`guan1` が136回、`guan4` が5回、`Guan4` が1回。
  「飲食／觀」は `guan1` になり、「道觀」全体の `dao4 guan4` は残る。
- 2026-12-20版の全203,749行を突き合わせると、989表記で各2行の単語コストだけが
  1点ずつ変わった。全198,970表記の最小コストは同一。文字列と原本の対応を削らない。
  この比較は左右 ID と接続コストを0にそろえた。配布用の[分割修正](corrections/README.md)でも
  同じ表記の全候補が同一の接続 ID を持つため、読みの優先順位自体は語境界の優劣を変えない。
- `python3 cedict_to_csv.py --no-corrections` は分割修正だけを外す。
  `--source-order` は分割修正と読みの優先順位を外し、`--legacy-costs` はさらに文字数優先に戻す。
  標準に戻すときはオプションなしで再生成する。どの方法でも CSV と接続行列は一緒に更新される。

## CPP での確認

[Park らの CPP 論文](https://www.isca-archive.org/interspeech_2020/park20c_interspeech.pdf)と
[配布元の説明](https://github.com/kakaobrain/g2pM/tree/170526efad0a3ef9b55a9ad4579f73218f9be06c)を参照。
簡体字の Wikipedia 由来で、1行につき記号で囲まれた1字だけに正解の読みが付く。
訓練79,117行、開発9,893行、テスト10,254行。単語全体の発音や文中の全漢字は評価していない。
使用したリポジトリの[ライセンス表示](https://github.com/kakaobrain/g2pM/blob/170526efad0a3ef9b55a9ad4579f73218f9be06c/LICENSE)は
Apache 2.0。ここでは原文や読みの訓練集計表を再配布せず、評価コードと測定値を掲載する。

`source_order` は原本の並び、`lexicon` は配布用と同じ読み順。追加実験の `cpp` は訓練用だけから
対象字と読みの回数を数え、同じ表記の候補をこの回数、辞書内の出現数の順で比較する。
出力するピンインはすべて CC-CEDICT の既存候補。簡体字の観測を別の字形に自動転写しない。
`cpp` は個々の文脈を直接学習しない。

[評価プログラム](polyphones.py)は印を除いた文全体を MeCab に渡し、空白に注意しながら
第一候補の単語の中から位置に対応した音節を取り出す。大文字小文字は区別せず、声調番号も比較。
単語の文字数と音節数が異なる場合は不正解に含む。テストで該当したのは1件。
3方式で全ての単語の文字区間が変わっていないことも照合する。

| 正解数 | 開発 / 9,893 | 全テスト / 10,254 | 重複を除外したテスト / 9,396 | 同左の一致率 |
|---|---:|---:|---:|---:|
| 原本順 | 7,933 | 8,122 | 7,482 | 79.63% |
| 辞書内の出現数 | 8,995 | 9,284 | 8,554 | 91.04% |
| CPP 訓練用の出現数も利用 | 9,395 | 9,722 | 8,926 | 95.00% |

原文が同じで対象字が違う行がある。訓練・開発と、印と空白を除いた本文が一致したテスト858行を除外した。
残る9,396例のうち、辞書内の出現数を使って原本順から正しくなったもの1,280件、
誤りになったもの208件。異なる読みが必要な「好」「行」などは引き続き文脈の判断が必要。
開発部分で固有名詞の数え方等も比較してから、テスト用に方式を固定した。

## 字形変換への影響

[UD Chinese GSD](https://universaldependencies.org/treebanks/zh_gsd/index.html) と
[GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/index.html) r2.19 の開発500文対を使用。
句読点を含め、各方向20,000字中5,621箇所で元と参照先の文字が違う。単語間の区切り空白を除いた
出力を比較した。この結果は特定の参照表記との一致であり、別の地域や文体での正しさは保証しない。

| 方式 | 簡→繁の一致字数 | 文全体 / 500 | 繁→簡の一致字数 | 文全体 / 500 |
|---|---:|---:|---:|---:|
| 原本順 | 19,048 | 88 | 19,843 | 403 |
| 辞書内の出現数 | 19,815 | 394 | 19,909 | 461 |
| CPP 訓練用も利用 | 19,825 | 401 | 19,909 | 461 |

[測定値とファイルのハッシュ](results/polyphones.json)には変換が必要な位置の一致数と、
そのままでよい文字を変更した件数も掲載した。

[分割修正を加えた配布版](results/bundled.json)でも測り直した。CPP 全テストの896件で
語境界が変わったが、重複を除外した9,396例での読みの一致数は8,554のままだった。
繁簡変換の一致字数も両方向とも `lexicon` と同じだった。

## 再現手順

MeCab と mecab-dict-index を PATH に置く。リポジトリ直下で実行する。
`scripts` のみ、[GSD と GSDSimp の開発用ファイル](README.md#heldout)が必要。

```sh
mkdir -p work/sources/cpp
url=https://raw.githubusercontent.com/kakaobrain/g2pM/170526efad0a3ef9b55a9ad4579f73218f9be06c/data
for file in train.sent train.lb dev.sent dev.lb test.sent test.lb
do
  curl -fL "$url/$file" -o "work/sources/cpp/$file" || exit 1
done
python3 -m corpus.polyphones build work/sources/cpp work/polyphones
python3 -m corpus.polyphones dev work/sources/cpp work/polyphones
python3 -m corpus.polyphones test work/sources/cpp work/polyphones
python3 -m corpus.polyphones scripts work/sources work/polyphones
echo '她的研究很好。' | mecab -r /dev/null -d work/polyphones/cpp
```

3種類のビルドはいずれも `work/polyphones` に置く。
上の `dev`、`test`、`scripts` に `--candidate work/base` を加えると、
[ビルドした標準辞書](../README.md#build)も比較に含める。
`corpus.train` と `corpus.parallel` には `--base-csv work/polyphones/cpp/cedict.csv` のように
指定できる。表層形・原本の全候補が揃い、品詞未設定、左右 ID が0の CSV を入力する。

## 一字の単語に使う学習用の読みを選ぶ

[CPP の注釈](https://github.com/kakaobrain/g2pM/tree/170526efad0a3ef9b55a9ad4579f73218f9be06c)
は原文ごとに指定された一文字に対するもの。例えば「獲得」の中の「得」の
読みは「跑得快」の助詞の読みを決める材料としては偏りがある。
そこで `corpus.calibrate --cpp-single` では、品詞候補を付けた学習前の
辞書で CPP の訓練用原文を解析し、対象位置が一字の単語になったときだけ
[集計する](polyphones.py)。採用する読みは常に CPP の注釈から取る。
解析時の読みは使わず、表記が異なる字の回数も合算しない。
開発・テストでは複数文字の単語に含まれる位置も評価に入れる。

一字の表層に複数の候補があり、同じ表層で最多の読みを2回以上観測した場合、
候補の得点は「辞書内の支持数に基づく対数比の負値」に
`2 × log(1 + CPP で観測した回数)` を加えた値とする。最高得点との差を
単語コストに加える。倍率は訓練に使わなかった開発用データで選ぶ。
`--cpp-prior` は複数文字の単語の中の位置も集計する比較用の設定。

[教師ラベルを修正](corrections/PAIRED.md#文ごとに教師ラベルを見直す)した後、
Qwen4 の語別の回答5,443件を使った途中の辞書で比較した。
CC-CEDICT 全行を残し、品詞間の接続コストを加えた状態で、表層語の組の
接続コストを加える前の値。C は1、学習値の倍率は0.002、読みの倍率は2で共通。
分割の開発40例は両方式とも維持。これは全件処理後の評価とは別の開発用比較。

| 学習に使う位置 | CPP 訓練用 | 「得」の de2 / de5 | CPP 開発用の一致 / 9,129 |
|---|---:|---:|---:|
| 全対象字 | 79,117 | 138 / 19 | 8,723 |
| 一字で出た対象字 | 28,842 | 6 / 8 | 8,776 |

元のコーパスは配布物に含めない。[出典論文](https://www.isca-archive.org/interspeech_2020/park20c_interspeech.pdf)
および [g2pM のライセンス](https://github.com/kakaobrain/g2pM/blob/170526efad0a3ef9b55a9ad4579f73218f9be06c/LICENSE)
を参照。
