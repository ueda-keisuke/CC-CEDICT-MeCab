# コーパスを先に作り、辞書は原本の1行につき1回で拡張する

まず[コーパスの準備](../corpus/README.md)を行う。原文の中でどの語がどの用法で現れるかを
数えてから、辞書に残す候補を調べる。CC-CEDICT はこの両段階の照合に使用する。
すべての見出しについて例文を作ってから訓練データを組み立てると、架空の頻度や語釈の偏りを
学習する危険がある。Qwen4 の作例を訓練データに混ぜない。

全原本を処理する手順は[繁簡を一組にして Qwen4 に渡す](FULL.md)にまとめた。
以下の先行実験で採用したのは [品詞を先に選ぶ指示](bound.md)と `--pos-first` の組み合わせ。
[比較結果と残った誤り](results/EXPANDED.md)を確認の上、未確認の推定情報は原本と区別して扱う。

## 何を1件と数えるか

原本の繁体字・簡体字・大文字小文字を含む読み・全語釈の順序から ID を計算する。
繁簡は同じ ID。教授の `jiao1 shou4` と `jiao4 shou4` は別 ID。
同じ読みに複数の用法がある「研究」は1回の回答で名詞と動詞の両方を取得できる。
出力を MeCab に渡すときだけ、原本の異なる表記と品詞・形態の組に展開する。

[CC-CEDICT の構文](https://cc-cedict.org/wiki/syntax_v2)と
[参照表現の規則](https://cc-cedict.org/wiki/references)を参考にした。
このプロジェクトの実データは MDBG の v1 互換版。スラッシュ区切りの英語の各部分を番号で保持し、
セミコロンで機械的に分割しない。番号が一つの意味に厳密に対応するとは限らない。
[OntoLex](https://www.w3.org/2016/05/ontolex/) と
[Lexicog](https://www.w3.org/2019/09/lexicog/) の語彙項目・表記・語義と辞書内の構成の区別を参考にした。
保存形式はこのプロジェクト独自の JSONL。

| 出力 | 内容と根拠 |
|---|---|
| `id`, `entry` | CC-CEDICT の原文。音調番号・繁簡・英訳は再生成しない |
| `explicit` | 語釈中の位置つきラベル、別の読み、量詞、参照表記と原本 ID |
| `redirects`, `linked_proposals` | 単独の see / variant of の経路、未解決の理由、参照先の候補 |
| `observations` | GSD の品詞と係り受け、Qwen4 の訓練文中の表記別・品詞別の回数、前後の品詞 |
| `pos` | 語釈番号を根拠にした品詞と形態の候補、注記、保留、モデルの確認フラグ |
| `generated` | その語釈・品詞での意味分類、文型、使用域、分野、言い換え、例文、連語、類義語、反義語、量詞の提案 |
| `segmentation` | 候補がある場合の短単位案、規則による境界、成語保護との矛盾 |
| `checks` | 条件違反、原本やコーパスとの不一致、重複回答などを再点検する理由 |

### 原本の注記

[CC-CEDICT のラベル](https://cc-cedict.org/wiki/labels)、
[拘束形式](https://cc-cedict.org/wiki/bound_forms)と
[TEI の用法記述](https://tei-c.org/release/doc/tei-p5-doc/en/html/ref-usg.html)を参照。
原本の注記と生成した推定値は別々に記録する。例えば「土豆」では第2項の台湾での「花生」と
その量詞「顆」を同じ番号に残す。「垃圾」の `Taiwan pr. [le4 se4]` は発音の注記で、
全語義を台湾限定としない。`lit.` は字面の意味、`literary` は文語の記述。
ラベル辞書で拾えない自由記述も原文に残る。

参照先は繁簡と読みの3要素が一致した場合だけ結ぶ。短い地名「武漢」の参照先が「武漢市」でも、
元の読みを変えない。循環や不在は保留。`used in` は複合語の品詞を継承しない。
`see also` や略称は同義語として自動展開しない。参照候補は確認用で、参照だけの行は
配布用の英訳や品詞を勝手に書き換えない。

### 動詞の文型と検証

[Chinese PropBank](https://catalog.ldc.upenn.edu/docs/LDC2008T04/propbank/chinese-propbank.pdf) の
語義に対応する項構造と、中国語 UD の [obj](https://universaldependencies.org/zh/dep/obj.html)、
[iobj](https://universaldependencies.org/zh/dep/iobj.html)、
[ccomp](https://universaldependencies.org/zh/dep/ccomp.html)、
[xcomp](https://universaldependencies.org/zh/dep/xcomp.html) を参考にした。
語順だけで目的語の有無を確定せず、時間や場所の自由な付加語と、述語が要求する項を区別する。

| frames | 検査する用法 |
|---|---|
| INTR | 外部の目的語を取らない。離合詞の内部目的語は数えない |
| NP | 名詞句を目的語にする |
| DOUBLE | 受け手と対象など二つの目的語 |
| CLAUSE | 独立した主語を持てる補文 |
| SUBJECT_VP | 後続する述語の主語が主節の主語と同じ |
| OBJECT_VP | 後続する述語の主語が主節の目的語と同じ |
| PP | 特定の前置詞句を要求する |
| UNKNOWN | 判断保留。VERB.MAIN 以外では配列自体を空にする |

GSD で `xcomp` が見えても、それだけで主語制御か目的語制御かは断定しない。
語釈番号への強制割り当ても避ける。文中で目的語が省略されただけで自動的に自動詞扱いしない。
[20件の作例](frames.tsv)は文型の候補が残るかを見る開発資料。学習用にもプロンプトにも入れない。

[生成例文の評価研究](https://aclanthology.org/2024.alta-1.5/)も参考にした。
スロット方式では生成した短文の `~` または `～` に原本の簡体字を挿す。これで表記が対応しても、
場面や文意、自然さ、類義語の差、量詞の可否まで正しいとは限らない。
`review.jsonl` と原本を照らし合わせる。原本・実例と衝突する推定値は要確認。

## Qwen4 への渡し方

[llama.cpp の構造化出力](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)を使用。
構造の制約は指示文にも明示し、受信後に Python で検査する。1つの入力には辞書の1原本だけを入れる。
答えの例、対比例、正解ラベルは渡さない。指示文内の別の語の例は全要求で共通。

- [語釈ごとに詳細を同時生成](enrich.md)する初版は、各語釈の候補配列を必須とする。
  1候補の中に tag、form、detail を持たせる。
- [短単位を先に決める方式](layered.md)は `--layered`。最初に辞書内の短単位案を示し、
  語釈別に品詞と詳細を出す。分割案の選択肢は繁体・簡体・音節のすべてを元どおりに連結できるものだけ。
  [短単位規則](SHORT.md)と衝突したときに、推論結果でコストを上書きしない。
- [品詞を先に決める方式](bound.md)は `--pos-first`。[規則の生成コード](bound.py)が
  先にすべての品詞・形態を選ばせ、後半に語釈番号・品詞・形態を逆順に再掲して各説明を要求する。
  開き括弧と閉じ括弧のように対にするため、一つの語釈に複数の品詞があっても、候補を飛ばしたり
  別の候補に説明を移したりできない。出力後にも順序と数を検査し、原本の順番に戻す。
  同じ語釈・品詞に異なる説明があれば、説明は複数のまま MeCab の候補だけ一つにする。

## 実行と再開

### 保存した回答を利用する

原本が同じであれば、モデルなしで回答の検査と再結合ができる。集計し直した場合は
`restore` に `--evidence work/final-evidence.jsonl` を加える。省略すると観測由来の指摘は出ない。

```sh
python3 -m pos.expand restore pos/results/expanded.jsonl work/restored
python3 -m pos.expand score pos/results/expanded.jsonl
python3 -m pos.frame_score pos/results/expanded.jsonl
python3 -m pos.expand project pos/results/expanded.jsonl work/tagged --scope pilot
mecab-dict-index -d work/tagged -o work/tagged -f utf-8 -t utf-8
echo '研究' | mecab -r /dev/null -d work/tagged -Oinspect -a
```

`project` は学習前の辞書を作る。今回の132原本では、元の203,749行のうち186行を
品詞つき295行に展開し、203,563行はそのまま残す。「研究」の名詞と動詞が両方見える。
配布版の語境界用の接続 ID と接続行列を引き継ぎ、品詞候補だけを追加する。
品詞も使って学習する場合は[コーパスの手順](../corpus/README.md#heldout)を参照。

### 別の環境で前回の回答を引き継ぐ

公開した回答を使う場合、手元に以前の SQLite がなくても処理を続けられる。
モデルの識別子はこれから送る分にだけ適用する。過去の回答の出所は JSONL の SHA-256 別に
`cache_imports` に記録し、ローカルで行った推論の履歴とは区別する。
入力の集計は[コーパスの手順](../corpus/README.md)で用意する。

```sh
model='Qwen4-35B-A3B-Q4_K_M@3491e7cd686ae33d406931faf76db98fc6cb9c06/llama.cpp-7b923e60a/reasoning-off/12288'
python3 -m pos.expand run work/lex.sqlite work/final-evidence.jsonl work/plan \
  --scope all --pos-first --model "$model" \
  --reuse-answers pos/results/expanded.jsonl --reuse-answers pos/results/sample.jsonl
```

上のコマンドは通信しない。今回の原本125,603件では、規則だけで扱う8,544件と、
引き継いだ366件が `entries.jsonl` に入り、残り116,693件が `pending` になる。
前者には参照先の確認を待つ行も含む。取り込んだ回答は次回以降も自動的に再検査する。
同じ ID の別の回答と衝突すると、取り込み全体を取り消し、送信前に停止する。
更新で消えた ID を `retired` として数える。現在の ID に変わったものには古い回答を移さない。

サーバーが使える状態で、例えば観測の多い順に最大10件だけ新しい問い合わせを行う。
出力ディレクトリには毎回別の名前を使う。

```sh
python3 -m pos.expand run work/lex.sqlite work/final-evidence.jsonl work/next \
  --scope observed --pos-first --model "$model" --socket "$PWD/work/q4.sock" --limit 10
```

### 初期実験を新規に実行する

[文の注釈、原本による検査、集計](../corpus/README.md)が終わり、同じローカルサーバーを利用できる状態で実行する。
下の `model` はその手順で定義した重みと実行条件の識別子。結果は新しい出力ディレクトリへ書く。

```sh
python3 -m pos.source
python3 -m pos.expand run work/pos-first.sqlite work/final-evidence.jsonl work/first \
  --pos-first --socket "$PWD/work/q4.sock" --model "$model" --limit 10
python3 -m pos.expand run work/pos-first.sqlite work/final-evidence.jsonl work/pilot \
  --pos-first --socket "$PWD/work/q4.sock" --model "$model" --limit 111
python3 -m pos.expand run work/pos-first.sqlite work/final-evidence.jsonl work/replayed --pos-first
```

既定の対象は [100件](pilot.jsonl) と難例を加えた計132原本。
`--scope sample` はこの集合を除いて原本 ID 昇順の256件。
`--scope observed` は集計に現れた ID、`--scope all` は全原本。
頻度順に処理する場合も語釈別に回数を捏造しない。どの範囲でも `--limit` は新規の呼び出し回数で、
既定は0。上限を超えた未処理分、失敗分、入力が変わった分は `unavailable.jsonl` で区別する。
有効な回答は `answers.jsonl`、原本と結合したデータは `entries.jsonl` に出力する。

- SQLite を要求する前に作り、送信前に処理中の ID を記録する。完了済み応答は生データから再検査。
  保存した応答の解釈を直せば、再推論しなくても以前の失敗を回収できる。
  途中打ち切り、通信中断、形式違反は自動再送しない。明示的な再試行には `--retry-failed` を付ける。
- 新しいコーパス集計は再結合できる。初回の推論で与えた件数を固定し、更新された集計は
  `observations` と `checks` に反映する。同一 ID の分割候補などが変われば要確認。
  語釈や読みが変わった原本には新しい ID が付く。モデルや指示文を変えるときは別のキャッシュを使う。
- `--scope all` での処理を試した2026-12-20版では、125,603見出し・199,607個の語釈部分に対し
  規則だけの対象8,544件。残る117,059件の入力には188,274個の番号つき部分があり、
  26,589件は分割の選択肢あり。全件への問い合わせは行っていない。
- 参照指示7,874個のうち7,843個が原本にリンクし、31個が未解決。
  未処理の参照先、判断保留、実質的な欠落などは語釈ごとに追跡する。
