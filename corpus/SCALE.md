# 教師用の原文を300文から1,200文に増やす

同じ短単位辞書で、教師の量を増やす効果とパラメータを調整する効果を分けて比較する。
[最初の実験](README.md)で未解決だった「少量の学習で辞書の読み順が崩れる」問題も点検する。
この比較の出発点は[一字の読みを改善した辞書](POLYPHONES.md)。CPP の訓練用の頻度を
入れた版は使わない。辞書側の Qwen4 の回答は両群とも[同一132原本](../pos/results/EXPANDED.md)。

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
```

`study-300` と `study-1200` の中に `fixed`（係数共通）、`selected`（開発結果で選択）の
各辞書と `report.json` を保存する。分かち書きは `-Owakati`、品詞と読みの点検は
`-Oinspect` で行う。学習に使った Tatoeba の原文・著者名と SQLite は公開していない。
