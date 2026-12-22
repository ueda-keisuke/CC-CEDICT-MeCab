# 繁簡を一組にして Qwen4 に渡す

## 2026年12月21日版の全件処理

[保存した回答](results/paired.jsonl.gz)は原本の **125,610件すべて** に対応する。
[送信記録との照合結果](results/receipts.json)では、繁簡が異なる78,151件、同じ47,459件で、
どちらも両欄が原本に一致した。[ループ](full.py)は1回のリクエストに1原本だけを入れる。
異なる読みや語釈の原本は別のリクエストにする。

1. [12月20日版](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/tree/60859a2)は
   先行処理の366件と160件の元の入力・回答を照合して再利用し、残り125,077件を処理した。
   最大64件を並行実行した。各スロットの会話は独立している。
2. [12月21日版との差分](results/update.json)は追加7件、語釈の変更4件。
   変わらなかった125,599件の回答をすべて照合した。新しい11件だけを同じモデルに
   直列で1件ずつ渡した。旧版の「小鮮肉」「瀕」「睡」「錒系元素」の回答は
   新しい語釈には使っていない。

- 現行版に対応する呼び出しは計125,611回。6件は保存済みの回答の再検査で復元し、
  再送は[生成上限に達した「竹」](#出力上限で中断した例)だけ。
  [全件の集計](results/full.json)の `usage.attempts` は最後の実行分、
  `receipts.json` の `totals` は現行版を処理した4回分の合計。旧語釈の4件は含めない。
- 語義188,283項目と編集注11,318項目を送信した。初期の366件のうち編集注15項目を
  事前に分類した。[語彙関係の列のずれ](#途中で見つけた列のずれ)が疑われた33用法では、
  関係を示す欄を保留した。
- 直接の判定118,304件と編集注に基づく29件に、品詞・形態の候補が136,374個ある。
  さらに参照先から4,324件を補い、計122,657件に候補を付けた。参照から品詞を確定できない
  2,953件も原本のまま残している。文から得た品詞を含めると、保留は2,947件になる。
- 生成した情報のうち、表示する中文の語釈は186,466件、用例180,304件、連語132,686件、
  類義語78,800件、反義語3,782件、量詞21,686件。確認項目の付いた原本は35,505件。
  分割案の相違や編集注の追加、生成情報の一部だけを保留した場合も含む。これらは正解率ではない。

次の操作で、モデルを起動せずに原本と結合した `entries.jsonl` と
確認用の `review.jsonl` を作れる。出力先は新しいディレクトリを指定する。

```sh
python3 -m pos.expand restore pos/results/paired.jsonl.gz work/enriched --scope all \
  --evidence pos/results/evidence.jsonl
```

[見出しごとの集計](results/evidence.jsonl)は注釈を依頼する前に用意したもの。
[UD Chinese GSD と GSDSimp の訓練用](../corpus/README.md#1-原文と利用条件)を
二重に数えずに照合した56,275語と、[Tatoeba の1,049文](../corpus/SCALE.md)に
Qwen4 が付けた修正前の6,727語の観測を、原本11,645件にまとめた。
文の本文・著者・文 ID は含まない。同じ読みであっても語釈が変わると原本 ID が変わる。
集計を使うと品詞・補語・量詞の食い違いも検出し、確認用の原本は34,866件から
35,505件になる。集計の有無で生成済みの回答は変わらない。

### MeCab で使う

[配布版の導入手順](../README.md#install)と[評価結果](../corpus/EVALUATION.md)を参照。
解析時に Python と Qwen4 は不要。リポジトリに同梱した
[学習済みの辞書ソース](results/qwen4.zip)から直接ビルドする場合は、
リポジトリ直下で新しいディレクトリに展開する。

```sh
mkdir -p work
dic=work/qwen4-local
unzip -q pos/results/qwen4.zip -d "$dic"
mecab-dict-index -d "$dic" -o "$dic" -f utf-8 -t utf-8
echo '我在北京大學學習中文。' | mecab -r /dev/null -d "$dic" -Owakati
# 我 在 北京 大學 學習 中文 。
```

| [辞書の照合結果](../corpus/results/bundle.json) | 件数 |
|---|---:|
| 原本 | 125,610 |
| 語彙情報から品詞候補を付与 | 122,657 |
| コーパスだけで品詞候補を補完 | 6 |
| 品詞を保留 | 2,947 |
| 複数の品詞・形態候補を持つ原本 | 15,534 |
| 繁簡展開後、品詞候補を展開する前の行 | 203,761 |
| 品詞付きの行 | 227,547 |
| 品詞を保留した行 | 4,594 |
| 句読点の行 | 25 |
| **配布版 CSV の合計** | **232,166** |

中文の説明や用例は [検索](#生成された語彙情報を調べる)と JSONL で利用できる。
MeCab の素性には従来の英語の語釈を使う。複数品詞・複数語義のある原本で、
第一候補の品詞が一つ選ばれても、その原本の英語の語釈はすべて表示される。

## 1件ずつ渡す情報

`pos.full` は [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict)
の原本を1件ずつ処理する。同じ読みの繁体字・簡体字は一つの JSON に入る。
「行」の `hang2` と `xing2` は別の入力で、それぞれに
`"traditional":"行","simplified":"行"` が入る。語釈の違いも原本 ID に含める。

```json
{"traditional":"蘋果","simplified":"苹果","pinyin":"ping2 guo3","parts":{"1":"apple"}}
```

これは形式を示すために短くした例。実際には原本の全語釈を番号のまま保持する。
`parts` は語彙分析、`check` は異体字・略称・姓・量詞注記などの確認用。
同じ番号が両方に入った場合や元の情報が欠けた場合は送信を中止する。
[文の注釈を先に作って集計した頻度](../corpus/SCALE.md)と、繁簡両方の表記および
ピンインを復元できる短単位の選択肢がある場合は同じ入力に添える。

[指示文](paired.md)と[出力制約](paired.py)が品詞と語釈番号を先に確定させる。
後半の `details` にはその逆順で、語釈番号、品詞・形態、意味分類、項構造、使用域、
分野、中文の語釈、用例、連語、語彙関係の順に格納する。最後の項目は
`{"近义词":"书籍","量词":"本"}` のように名前を指定する。反義語のキーは
`反义词`。該当しなければ空のオブジェクトを返す。量詞を提案できるのは
`NOUN.COMMON` とその下位分類だけ。
`~` は見出し語を挿入する場所。出力を復元するときに簡体字を入れる。
`DEFER` と `NOTE` には語釈番号と判定だけが入る。明示された参照先と
モデルが推測した品詞は区別する。誤りを含みうる生成例や類義語は MeCab の
既存の英訳・ピンイン・表記を上書きしない。

参照だけからなる原本では、参照元の判定を `editorial` に残す。
[CC-CEDICT の参照規則](https://cc-cedict.org/wiki/references)に沿って、直接の参照先に
要確認フラグがなく品詞と形態が一通りに決まるとき、次の条件で
`reference_pos` として MeCab に加える。Qwen4 が参照先と異なる品詞・形態を
提案した場合、どちらも補わない。

- 異体字の明示があり、判定が `VARIANT` で、大文字と声調を含めて読みが完全に同じ。
  品詞の提案が空の `variant of` は、繁体字・簡体字の片方が一致する
  「發佈／发布 → 發布／发布」か、同じ長さで一字だけが違う「佳賓 → 嘉賓」のような
  二字以上の組を補う。一字の置換では、変化した位置の繁簡と読みが、前後それぞれ
  単字でも原本にあることを確認する。
- 単字で品詞の提案がない「伱 → 你」のような `variant of` または `old variant of` は、
  [Unihan](https://www.unicode.org/reports/tr38/#Variants) にも繁体字どうしの対応が
  `kSemanticVariant` または `kZVariant` の同じ属性で双方向にあることを条件に加える。
  上と同様に `VARIANT` 判定と読みの一致が必要。意味が一部重なるだけの
  `kSpecializedSemanticVariant` や見た目の類似は根拠にしない。
- `erhua variant of` の判定が `VARIANT` で、二字以上の語に「兒／儿」と
  `r5` だけを加えた形が一致する。例は「小孩兒 → 小孩」。接辞や拘束形態素を除く。
- `see` の判定が `SEE` で、四字以上で一字だけが上と同じ条件で変化し、
  参照先に原本の `(idiom)` と `IDIOM` の両方がある。例は「一掃而光 → 一掃而空」。
  この場合は置換した一字に限り読みが違ってよい。分割候補があっても一語を優先する。
- 地名の略称で、`see` の判定が `SHORT`、提案が `PROPN.NAME.PLACE` であり、
  繁体字、簡体字、ピンインの3つすべてが参照先から縣・區・市・省の一字とその読みを
  除いた形と一致する。自治縣・自治區・自治州は英語の行政区分も照合し、
  「三江」「三江縣 → 三江侗族自治縣」のように冒頭の二文字以上とその読みを保ち、
  末尾の行政区分を省略するか、その一字だけを残した略称を認める。
- 「西安 → 西安市・西安區」のように複数の地名を指す場合、全語釈が直接の
  `see` で、すべての参照先が上の略称規則を満たし、いずれも地名一語と
  判定されたときだけ共通の品詞を補う。一つでも `SHORT` と地名の提案があれば
  残りは品詞の提案のない `SEE` でもよい。どの地名を指すかは確定しない。
- 地名の参照元がすべて `SEE` で提案が空の場合は、上記の表記・読み・品詞に加え、
  参照先の英語の全語釈も確認する。二字以上で大文字始まりのピンインが
  声調と区切りを除いて語釈の先頭の固有名と一致し、末尾の地名要素に対応する
  `district`、`county` などが英語で明示されているものだけを補う。
  島・河・江・礦區・管理區を省く形では `SHORT` の場合もこの照合を行う。
  たとえば「海南 → 海南島」では `Hainan` と `Island` の両方が必要。

いずれも参照元の表記と読みを使い、元の参照関係を残す。原本の語釈の
`unresolved` と、MeCab に利用できる品詞がない原本の件数は異なる。
`report.json` の `pos_sources` に直接の品詞、参照元と参照先の合意、上記の各規則での
補完、編集注による補正、品詞保留の内訳を原本単位で記録する。
コーパスでのみ得た品詞はここに含めない。

[単字の照合表](verified-variants.tsv)には、両表記が異なる原本同士について、
照合した原本 ID と参照先 ID、属性だけを保存した。209組が字形と読みの検査を通った。
実際に品詞を補った件数は、Qwen4 の判定と参照先の候補を確認した後の
`pos_sources.unihan_variant` を参照。語義や用例は転記しない。照合表の再生成には
[Unicode 18.0.0](https://www.unicode.org/Public/18.0.0/ucd/) を使用する。
[Unicode License v3](UNICODE-LICENSE.txt) 参照。辞書の利用時にダウンロードは不要。

```sh
mkdir -p work
curl -fL https://www.unicode.org/Public/18.0.0/ucd/Unihan.zip -o work/Unihan.zip
python3 -m pos.variants work/Unihan.zip work/verified-variants.tsv
cmp work/verified-variants.tsv pos/verified-variants.tsv
```

### 途中で見つけた列のずれ

最初の160件で、類義語・反義語・量詞の3列を順番だけで区別したところ、224用法中
33用法に反義語が入り、そのうち16用法は「个・种・匹・场・条・枚・瓶・度」だった。
例えば「綿綢／绵绸」の反義語に「匹」が入った。このため、以降は名前付きで取得した。
先行160件のうち反義語欄が空でなかった33用法については、3列の値を
`pending_relations` に保留し、確認項目 `positional_relations` を付ける。
自動で隣の欄に移動することはしない。保存済みの生回答は変更せず再利用する。

## 生成された語彙情報を調べる

Python 3.10 以上の標準ライブラリで保存した回答を検索できる。同じ原本の両表記を
続けて指定しても表示は1回。元の英文と、Qwen4 による品詞・中文の語釈・用例などの
提案を分けて表示する。数字の声調と大文字小文字を含む読みで絞り込める。

```sh
python3 -m pos.lookup 手推車 手推车
python3 -m pos.lookup 行 --pinyin hang2
python3 -m pos.lookup 行 --json
python3 -m pos.lookup 研究 --evidence pos/results/evidence.jsonl
```

`--evidence` を付けると、例えば「研究」について GSD で名詞42回、動詞36回と表示する。
頻度は文中で観測された品詞の参考値で、どの語義に当たるかまでは示さない。
`--answers` で別の書き出しファイルも指定できる。確認待ちの印は ⚑。
`--json` の場合は保留にした情報や原本の参照先も表示する。表示する短単位の提案と、
文章の中で MeCab が実際に選ぶ境界は異なることがある。

## 原本の更新時は差分だけを処理する

[差分の照合](updates.py)では、文字の大小と声調を含めたピンイン、繁体字、簡体字、
語釈の本文と順序を原本ごとに比較する。繁簡と読みが同一で語釈の変わった行を
`revised` とする。字形や読みの変更は別のキーになるので、旧キーが消えた場合は
`removed` と `added` の組になる。推論対象は `added` と `revised` だけ。

次の例は[12月20日のコミット](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/tree/60859a2)
と12月21日の配布ファイルを比較する。Git 履歴と Python 3.10 以上だけで実行できる。
次の原本を取得して事前に数えるときは、`--answers` を省き、新しい原本の代わりに
MDBG v1 の `.gz` も指定できる。

```sh
mkdir -p work/previous
git show 60859a2:cedict_ts.u8 > work/previous/cedict_ts.u8
git show 60859a2:pos/results/paired.jsonl.gz > work/previous/paired.jsonl.gz
python3 -m pos.updates work/previous/cedict_ts.u8 cedict_ts.u8 \
  --answers work/previous/paired.jsonl.gz pos/results/paired.jsonl.gz > work/update.json
cmp work/update.json pos/results/update.json
```

`--answers` を付けると各版の ID 集合、重複・欠落の有無、変更のなかった原本について
両版で回答が同一かも検証する。推論の証拠は別に[実行記録と照合](#タグを付けた実行記録と照合する)する。
回答が変わらなくても、辞書全体の読みの頻度や MeCab の学習値は変わりうる。

### 教師文と見出しの再照合

「睡」は新しい英語の語釈を含むため ID が変わった。教師文の8箇所にも反映した。
前回の文の入力・制約が同じことを検査できたため、保存した Qwen4 の文の回答を
`corpus.teacher` の `--limit 0` で再検査し、新しい原本に対応する文を出力した。
[手順](../corpus/SCALE.md#再現)の `corpus.screen` と `corpus.evidence` を再実行し、
修正前の1,049文から得た品詞を見出しのヒントにした。入力・制約自体が変わったときは、
以前の文の判定がそのまま使えるとは限らない。

今回の11件のうち「烏雲密布」「抱團取暖」は両表記とも成語一語として確認した。
[編集注](usage-notes.tsv)では「錒系元素」の説明を
[IUPAC の周期表](https://list.iupac.org/reports/periodic_table/IUPAC_Periodic_Table-19Feb09.pdf#page=1)
に合わせ、錒そのものも含めた。「試駕」は[実例](https://xmwb.xinmin.cn/resfile/2014-02-19/B08/B08.pdf#page=1)
で車が目的語になり、完了の「了」が動詞全体に続く。「息訟」「追凶」も、
語中に目的語や助詞を挿入できる根拠が不十分と判断したため、
3語の連続形はこの辞書では `VERB.MAIN/WORD` とした。元の `SEP` 判定は `model_pos` に残る。

## 新規推論と再開

配布版で試すには、リポジトリ直下から次を実行する。
原本を更新した場合は、先に[教師文と見出しの再照合](#教師文と見出しの再照合)と
[集計](../corpus/SCALE.md#再現)を済ませて `ev=work/evidence-1200.jsonl` に差し替える。
使用する重みとランタイムに合わせて
`model` を設定する。まず配布ファイルを取り込み、未処理の件数を確認する。
同じ版なら未処理0件となり、サーバーを起動する必要はない。

```sh
umask 077
mkdir -p work/full
db=work/full/next.sqlite
ev=pos/results/evidence.jsonl
model='Qwen4-35B-A3B-Q4_K_M@3491e7cd686ae33d406931faf76db98fc6cb9c06/llama.cpp-7b923e60a/reasoning-off/8192'
python3 -m pos.full run "$db" "$ev" --model "$model" \
  --reuse-answers pos/results/paired.jsonl.gz --limit 0
```

変更がある場合だけ別のターミナルでサーバーを起動する。
使ったモデルは [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) の
[Q4_K_M](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/tree/3491e7cd686ae33d406931faf76db98fc6cb9c06)。
分割ファイル3個で約30.6 GiB。ファイルがすでにある場合はダウンロードを省き、
[照合した SHA-256](results/README.md#実行条件)と一致することを確認する。
下記は1スロットの基本形。ローカルの Unix ソケットを使う。

```sh
umask 077
mkdir -p work/full
url=https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/resolve/3491e7cd686ae33d406931faf76db98fc6cb9c06
for n in 1 2 3
do
  f=Qwen4-35B-A3B-Q4_K_M-0000${n}-of-00003.gguf
  if [ ! -f "work/full/$f" ]; then
    curl -fL --retry 3 -C - "$url/$f" -o "work/full/$f.part" || exit 1
    mv "work/full/$f.part" "work/full/$f" || exit 1
  fi
done
shasum -a 256 -c pos/qwen4.sha256 || exit 1
llama-server -m work/full/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf \
  --offline --host "$PWD/work/full/q4.sock" --no-webui --no-slots --no-mmproj \
  --reasoning off --no-context-shift --cache-ram 0 -c 8192 -np 1
```

最初のターミナルに戻って実行する。入力とする原本と文の集計は同じ版を使う。
未処理の原本だけを対象とし、出力先には新しいディレクトリを指定する。

```sh
python3 -m pos.full run "$db" "$ev" --model "$model" \
  --socket "$PWD/work/full/q4.sock" --limit 125610 --jobs 1
python3 -m pos.full status "$db"
python3 -m pos.full export "$db" "$ev" work/full/export
```

- `--reuse-answers` を省くと既存回答を使わずに新規推論できる。その場合は空の新しい DB 名と正の `--limit` を指定する。
- `--limit` は今回処理する原本数の上限。省略時は0。`--jobs N` のときはサーバーも
  `-np N` とし、`-c` に 8192 × N を指定する。複数スロットを使っても
  [各リクエスト](local.py)は共通の指示と原本1件だけ。直前の別の語の回答は渡さない。
- 通信前に SQLite に入力と制約のハッシュを保存し、各回答を検査してから個別に確定する。
  通常の再開は上の推論コマンドを繰り返す。未着手の原本が対象になる。
  `python3 -m pos.full recheck "$db"` で最後まで生成できた検査失敗分をオフラインで
  再検査できる。例えば用例の全角スペースは原回答に保存し、復元時だけ半角に直す。
  同じ語釈番号の中で品詞・形態から語彙関係まで詳細行の全項目が完全に一致した場合は
  `duplicate_profile` を記録して重複をまとめる。「以此為／以此为」では2つの語釈が
  それぞれ二重に生成されていた。語釈番号や用例などが異なる場合は別々に残す。
  元の検査エラーも DB に残す。
  `--retry-failed` は中断と失敗も再検査し、有効な回答がない場合のみ再送する。
  同じ DB を使う実行が終了してから再開する。`--retry-failed --failures-only` を
  併用した場合は、未着手の原本と実行中のリクエストを除き、失敗が確定した原本だけが対象。
  同じ ID を対象に複数の再試行プロセスを起動しない。
- `export` は全原本分の回答が必要。進捗を検査する場合は別の新規出力先に
  `--partial` を付ける。`missing.txt` は未検証の ID。件数・トークン数は `report.json`、
  復元後のデータは `entries.jsonl`、要確認項目は `review.jsonl` に入る。
- 原本を更新するときは、新しい DB に `--reuse-answers work/full/export/answers.jsonl.gz`
  を渡せる。旧版から変わっていない ID の回答を再検査する。入力の仕様や制約が変わり、
  回答と現行原本の整合がとれない場合は停止する。コーパスの集計の差し替えだけで
  回答を作り直す必要はない。

辞書と原本の加工データは MDBG 配布の CC-CEDICT に基づく。
[CC BY-SA 4.0](../LICENSE) で配布する。モデル本体と学習用の原文は含めない。

## タグを付けた実行記録と照合する

`pos.receipts` は回答が元の1件用リクエストに対応するかを検証する。
入力した繁体字、簡体字、声調を含む読み、語釈番号と本文を原本に照らし、
正常終了の記録・トークン数と、保存した回答の全フィールドを確認する。
インポートの記録だけでは確認済みにしない。取り込み元を含む全実行の DB が必要になる。
移行前の方式が一部の編集注記を事前に処理した件数や、失敗から復旧した件数は分けて集計する。

```sh
python3 -m pos.receipts pos/results/paired.jsonl.gz \
  work/phase1/v4.sqlite work/full/annotations.sqlite work/full/named.sqlite \
  work/full/update-20261221.sqlite
```

これはローカルの実行記録を持つ場合の検査。第三者はモデルや DB を使わずに
`pos.expand restore` で原本と回答の対応や出力を検証できる。
語義や用例についての言語学的な正しさまでは保証しない。

## 出力上限で中断した例

`竹` の原本には、竹を意味する拘束形態素と康熙字典の部首の2つの語釈がある。
旧制約では、Qwen4 が最初の語釈で品詞の列挙を続け、4,096トークンで生成が
中断した。この出力は採用していない。現在は1語釈の品詞候補の最大数を
指示文・出力制約・検査で4に揃えている。
終了理由が `length` の失敗を明示的に再試行する場合だけ、同じ入力で
語釈ごとの候補を1つに制限する。各語釈の詳細欄や、両方の見出しはそのまま残す。
この方法では複数の品詞を取りうる語釈の副次的な用法が抜ける可能性がある。
初回と再試行の回答および制約のハッシュを別々に保存し、集計の
`text_grammar_single` に復旧件数を残す。

## 生成欄の検査と保留

初期の回答の一部では JSON 全体が有効でも、用例の中に配列の括弧や生成中の
コメントが混入した。その後の新規リクエストには [GBNF](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)
で用例の文字を漢字、数字、一部の句読点、見出しを挿入する記号に限定した。
原本由来の英字などは見出しの復元時に入る。以前のリクエストは保存済みハッシュに
一致する制約で照合し、再送しない。

[出力時の検査](quality.py)は新旧どちらの回答に対しても行う。
構文の断片が残る用例、自分自身を指す同義語、同一の類義語と反義語などを
見つけたら、該当する欄と理由を `pending_fields` に退避する。
「相当于」「常与」「汉字写作」などで途切れた中国語の語釈も同じ扱いにする。
例えば「加在名词前表示」は保留し、「用手表示」は残す。
語釈は制約上32字で必ず閉じるため、ちょうど32字のものは文末が途中で
切れた可能性を示す `possible_truncation` として保留する。完全な語釈も一部含まれる。
漢字を含まない語釈、繰り返しが続く出力、複数字の見出しを二度以上含む用例や
連語も保留し、一字語が繰り返し現れるだけでは除外しない。語釈の欄に
`TW` などの分類記号だけが入る場合、用例欄に語釈、連語欄に文が入り込む例が
あったため、3欄をまとめて保留する。機械的に隣の欄に移すことはしない。
見出し語・ピンイン・原文の英語定義は変更しない。未加工のモデル回答は圧縮ファイルにも残す。
`report.json` の `generated_text.shown` は表示対象の件数で、
`withheld` は保留の件数。表示対象にも意味や用法の間違いは残りうる。

[個別に点検した箇所](reviewed.tsv)は、原本 ID、語釈番号、品詞、形態、対象欄、
生成した文字列のすべてが一致したときだけ保留する。例えば「竹」の不自然な連語や
「二」の計算が誤った用例はその欄だけを対象とする。「高爾夫」の競技を表す
語釈に対する言語名や団体名の提案は、用法ごと `pending_uses` に移し、
MeCab の学習候補から外す。同じ品詞を支持するほかの語釈があればその品詞を残す。
保留の理由は `note` または `reason` で確認できる。

初回リリース前に数値・固有名詞などを点検し、さらに34欄を保留した。
例えば「七分之一」の例文は 1/7 + 1/6 の結果が誤っていた。
「110」と「119」は[北京市通信管理局の案内](https://bjca.miit.gov.cn/zwgk/tzgg/art/2022/art_8d4eb93ee3424f30826c97ee400e8937.html)、
「对苯醌」と「对苯二酚」は[環境保護部の物質一覧](https://www.mee.gov.cn/gkml/hbb/bgth/201505/W020150513539731615404.pdf#page=51)
と照合し、異なる対象を指す類義語候補を外した。「劉翔」の例文はアテネ大会で
[世界記録に並んだ](https://worldathletics.org/download/download?filename=3d003f39-e9b1-4b17-8fd8-c8a6a697acb8.pdf&urlslug=2004#page=40)
ことを記録更新と取り違えていた。保留は表示する欄だけに適用し、英語の原文や学習したコストは変更していない。

[出典つきの編集注](usage-notes.tsv)は原本 ID と語釈番号ごとに適用される。
例えば「功夫病毒」で春節前後の一般的な風邪を指すとの生成結果があったため、
[用法についての研究](https://link.springer.com/chapter/10.1007/978-3-031-95345-3_4)に基づく
注を付けた。該当する生成用法は `pending_uses` に残す。編集注は検索時に
`編註` として表示する。短単位の提案も、復元した境界を両方の表記で確認できる。

原本と出典を照合して品詞を直した場合は、該当する語釈の品詞と形態を明記し、
補正前の判定を `model_pos` に残す。たとえば [把 bà](https://dict.revised.moe.edu.tw/dictView.jsp?ID=26&la=1&powerMode=0)
は道具の柄を指す名詞で、「一把刀」の量詞は別の読み `ba3` の項目に属する。
[嗎 má](https://zdic.net/hans/%E5%90%97) は「何」を指す疑問詞で、文末の助詞は軽声。
[差事 chà shì](https://zdic.net/hant/%E5%B7%AE%E4%BA%8B) は基準に達しないという形容詞で、
仕事や用事の意味は `chai1 shi5` に属する。編集注の `tag` と `form` が両方 `-` なら
品詞は変更しない。編集注の中文は MeCab の英語定義に混ぜない。
例として「淋溶層」の英文は「沖積層」の訳と重複している。
[土壌断面の解説](https://mool.imau.edu.cn/file/up_document/2023/11/4JDS8J3YrPobcyAE.pdf#page=13)
を確認して E 層という編集注を付けた。「島蓋部」の綴りも
[解剖用語集](https://fipat.library.dal.ca/wp-content/uploads/2021/08/FIPAT-TA2-Part-5.pdf#page=4)
と照合した。これらの原本側の問題は、英訳を出力する MeCab にも残る。

旧方式の回答を全件版に取り込む際にも同じ検査を通す。
たとえば「過來／过来」の先行試行は4語釈とも離合詞を選んでいた。
[漢典の過來](https://zdic.net/hans/%E8%BF%87%E6%9D%A5)と
[北京大学の構文資料](https://ccl.pku.edu.cn/ccgd/detail/2166)を参照し、
こちらに来る意味は `VERB.MAIN`、忙得過來や照顧不過來の補語は `VERB.RESULT` とした。
単独の試行ファイルから過去の成績を再現するときは当時の判定を使う。

品詞を変えずに語義に注記した例もある。表の「行」を常に横一列とする説明には
[台湾で縦の並びを指す用法](https://dict.revised.moe.edu.tw/dictView.jsp?ID=4898&ver=4)を補った。
「觀」の「勧める」は[漢典](https://zdic.net/hans/%E8%A7%80)が「勸」の通用字とする古い用法。
「飲食觀」「人生觀」の末尾とは区別する。原本の英訳はどちらもそのまま参照できる。

「第一」「第二」は [UD Chinese の序数の扱い](https://universaldependencies.org/zh/pos/ADJ.html)
を参考に、順番を表す語釈を `ADJ.ORD` とした。列挙に使う副詞の候補は残した。
「轉過頭來」の[過](https://dict.revised.moe.edu.tw/dictView.jsp?ID=4237&word=%3D%E9%81%8E)
は方向補語に使えるので、`guo4` に `VERB.DIR` の候補を設けた。
[來](https://dict.revised.moe.edu.tw/dictView.jsp?ID=3210)は「三年來」「十來個」の
時間や概数を表す語釈に、いつどこに置くのかを補足した。

生成結果が保留になった[熁](https://dict.variants.moe.edu.tw/dictView.jsp?ID=91186)と
[悜](https://dict.variants.moe.edu.tw/dictView.jsp?ID=85245&q=1)には、古い字書の記録から
前者を火であぶる動詞、後者を「慏悜」の構成要素とする注を付けた。
後者の英語の `obscure` を現代語の形容詞とは解釈しない。
[故宮](https://dict.revised.moe.edu.tw/dictView.jsp?ID=71489&la=0&powerMode=0)は、
旧王朝の宮殿を一般に指す `gu4 gong1` と、特定の宮殿などを指す `Gu4 gong1` を区別した。

## 全件の回答から学習し、配布用辞書を作る

推論時のコーパスのヒントはそのまま保存する。
[教師文を点検して作った別の学習用コピー](../corpus/corrections/PAIRED.md#文ごとに教師ラベルを見直す)と
見出しの回答を、辞書の学習時に組み合わせる。
[元のコーパスと1,200文の処理](../corpus/SCALE.md#再現)、
[CPP の入手](../corpus/POLYPHONES.md#再現手順)を済ませ、
`mecab`、`mecab-dict-index`、`mecab-cost-train`、`mecab-dict-gen` を PATH に置く。
ここでは保存済みの回答および学習済みの単語と語の組の差分を使う。

```sh
src=work/sources
corr=corpus/corrections
ans=pos/results/paired.jsonl.gz
t="$src/zh_gsd-ud-train.conllu"
s="$src/zh_gsdsimp-ud-train.conllu"
python3 -m corpus.revise work/screen-1200/annotations.jsonl work/revised \
  --add "$corr/directionals.mecab" --train-views "$t" "$s"
cmp work/revised/report.json corpus/results/revisions.json
train=work/revised/annotations.jsonl
python3 -m corpus.unigram apply "$corr/splits.json" work/prior.csv
python3 -m corpus.calibrate "$src" "$train" "$ans" work/study --scope all \
  --base-csv work/prior.csv --balance-punctuation --punctuation-train "$t" "$s" \
  --aligned --cpp-single --disambiguate
python3 -m corpus.correct apply "$corr/lexical.tsv" work/study/selected work/combined --compact
python3 -m corpus.units work/combined "$ans" "$t" "$s" work/units
python3 -m corpus.bundle work/units/dictionary "$train" "$ans" work/qwen4.zip \
  --punctuation-train "$t" "$s" --study work/study \
  --context "$corr/lexical.tsv" --units work/units/units.json --compact
```

- [学習](../corpus/train.py)は、同じ繁簡・読みから複数の品詞を出せるようにし、
  学習文に現れた品詞・形態の候補も残す。[並行する GSD](../corpus/aligned.py)からは
  両表記と大分類で候補が一通りに決まる連続区間も使う。対応が不明な語はまたがない。
  [読みの頻度](../corpus/POLYPHONES.md#一字の単語に使う学習用の読みを選ぶ)は
  CPP の訓練用から一字の単語になった対象位置を選ぶ。
  [周囲の品詞を使った読みの選択](../corpus/POLYPHONES.md#前後の品詞も使って同じ表記の候補を選ぶ)
  には CPP と GSD の訓練用、追加の文脈例を使う。
- [開発用データによる選択](../corpus/calibrate.py)の後、
  [語の組と短単位の学習値](../corpus/corrections/PAIRED.md)を順番に加える。
  学習後の接続 ID は辞書全体で決まる。別の版の CSV と行列を混ぜて使わない。
- [接続表の整理](../corpus/compact.py)では、辞書本体・未知語・文頭文末のどれも
  使っていない ID を外す。すべての接続先でコストが等しい行、すべての接続元で
  コストが等しい列だけをまとめる。文頭と文末の ID 0 は他と共有しない。
  [MeCab の読込処理](https://github.com/taku910/mecab/blob/master/mecab/src/connector.cpp)
  が初期値を 0 にするので、接続表に値 0 の記載を省ける。コンパイル後は
  [接続コストの参照順](https://github.com/taku910/mecab/blob/master/mecab/src/connector.h)
  に沿って、使用する全 ID の組で整理前の値と一致するか検査する。
  見出し101,408件を反映した途中版では、1,835万組以上が一致し、
  接続表のバイナリが39.3 MiB から31.9 MiB になった。全表記と分割例、開発用の文を
  合わせた201,092件で、第一候補も全候補の表記・コスト・素性も変わらなかった。
- [配布前の検査](../corpus/bundle.py)では、全原本の回答を検証し、表記・読み・
  英語の語釈・全品詞候補を CSV の各行と照合する。上の指定で、学習結果の選択時点から
  全接続 ID と単語コストの合成をやり直し、最終結果を照合する。
  配布用のソースだけで MeCab の4つのバイナリが同じ環境で一致することも確かめる。
  ZIP には辞書ソース、入力と学習結果のハッシュを含む記録、出典とライセンスを収録する。
  元のコーパス、ローカル DB、モデル本体は収録しない。
