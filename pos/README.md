# 中国語の辞書用品詞体系 zh-lex-1

**1件は CC-CEDICT 原本の1行。出力は、その読みで使える品詞の集合。**
たとえば「研究」は「一項研究」では名詞、「研究問題」では動詞になり得る。
この段階では両方を保持する。[文の注釈と学習](../corpus/README.md)では文脈に応じて一つを選ぶ。
全125,610件の[処理結果と検索方法](FULL.md)と[指示文](paired.md)を参照。
語釈ごとの用例や類義語などは [MeCab 用の品詞](FULL.md#全件の回答から学習し配布用辞書を作る)
とは別に保存する。[先行実験](ENRICHMENT.md)では、品詞の判定と用例の生成の順番も比較した。

**以下は品詞・形態だけを付与した初期実験。** [語釈番号を固定する方式](#語釈番号を固定する方式)で原本1行ずつ処理した。
[Qwen4 による比較と保存済み回答](results/README.md)では、同じ5件をまとめて
順番を変えたときに何が変わるかも確認した。
[100件の開発セット](#100件の開発セットと実行方法)と[ローカル推論](#ローカル推論)から再実行できる。

## 根拠と判断

### 1. 品詞の単位

[中国語 UD の総論](https://universaldependencies.org/zh/index.html)の17大分類を採る。
[中国語 Treebank の品詞指針](https://catalog.ldc.upenn.edu/docs/LDC2010T07/ctb-posguide.pdf)
の構文テストと、[Sinica から UD への変換研究](https://aclanthology.org/2022.law-1.4/)
を参考に、辞書で有用な区別を下位分類に残す。文脈で決まるタグを単一の辞書見出しに固定しない。
**UD、CTB、Sinica のいずれとも完全互換ではない。**

[全58ラベルと定義](inventory.json)が正本。タグをピリオドで分解し、
足りない位置を `*` で埋め、4列目を形態上の区別に使う。日本語の見出しは説明用。

| 例 | f[0] 大分類 | f[1] 下位分類 | f[2] 詳細 | f[3] 形態 |
|---|---|---|---|---|
| 研究（研究する） | VERB | MAIN | * | WORD |
| 研究（研究） | NOUN | COMMON | * | WORD |
| 研究生 | NOUN | COMMON | HUMAN | WORD |
| 銀行 | NOUN | COMMON | ORG | WORD |
| 北京大學 | PROPN | NAME | ORG | WORD |
| 個（量詞） | NOUN | CLF | NOM | WORD |
| 了（完了相） | AUX | ASPECT | PERF | WORD |
| 了（状況変化） | PART | FINAL | * | WORD |
| 睡覺 | VERB | MAIN | * | SEP |
| 蜘 | X | MORPH | * | BOUND |
| 畫蛇添足 | VERB | MAIN | * | IDIOM |

`WORD` は通常形、`SEP` は離合詞の連続形、`BOUND` は拘束用法、
`PREFIX/SUFFIX` は接辞、`IDIOM` は成語、`PHRASE` はその他の定型句。
語の長さだけでは判定しない。名詞の意味分類は普通名詞と名前を区別した上で、
人、言語、組織など比較的確認しやすい範囲に絞る。兼類を認めるが、
全動詞に名詞候補を足さない。推定頻度、生成例文、他動性、地域、文体は
今回の一致判定から外す。英訳だけでは中国語の項構造や出現率を安定して確定できない。

### 2. 判断が割れる境界

| 問題 | この辞書での判断と判定例 |
|---|---|
| 量詞 | [UD NOUN](https://universaldependencies.org/zh/pos/NOUN.html) に合わせ、三隻鳥の隻は `NOUN.CLF.NOM`、去兩次の次は `EVENT`、公斤は `UNIT`。抽象的な動作名でも名詞の個数を数えるなら NOM。回数を数えるなら EVENT。 |
| 在・上・被 | [UD ADP](https://universaldependencies.org/zh/pos/ADP.html) を採用。他在北京の在は主動詞、他在北京工作は介詞、他在工作は進行副詞。桌上は後置詞、独立した場所は場所名詞。被他批評は `ADP.PASS`、被批評は `AUX.PASS`。 |
| 是・了 | [UD 総論](https://universaldependencies.org/zh/index.html) と [VERB 個別ページ](https://universaldependencies.org/zh/pos/VERB.html) に差がある。名詞述語と主語を結ぶ是は `AUX.COP` に統一。看了三本書の了は完了相、下雨了は状況変化。了 liao3 は別の見出し。 |
| 的・地・得 | 軽声をそれぞれ `PART.STRUCT.ATTR/ADV/COMP` とする。連体・所有・名詞化の的は辞書では統合し、強調の文末用法を分ける。得 dei3 は義務の助動詞。[UD PART](https://universaldependencies.org/zh/pos/PART.html) 参照。 |
| 指示詞・序数 | [UD DET](https://universaldependencies.org/zh/pos/DET.html) に従い、名詞を限定する這と独立した這を区別。[UD ADJ](https://universaldependencies.org/zh/pos/ADJ.html) に合わせ序数は `ADJ.ORD`。形容詞が単独で述語になっても動詞に変えない。 |
| 離合詞 | [CTB 分割指針 §動詞と名詞の結合](https://catalog.ldc.upenn.edu/docs/LDC2009T24/treebank/chinese-treebank-segmentation.pdf#page=17) を参照。見面は SEP、見過面は非連続なので同じ MeCab ノードでは表せない。看得見のような可能補語の挿入だけでは SEP としない。 |
| 補語・接辞 | 方向・結果を表す後続成分は機能を優先して `VERB.DIR/RESULT`。完了を表す好もこの規約。明示的な接辞は `X.AFFIX`。空間的な桌上の上など、独立した後置詞機能を優先する場合を除く。 |
| 成語 | 成語も動作・状態などの機能で分類する。疑問文全体など単一の機能を付けられない定型表現は `X.FIXED`。不明な項目を X に逃がさない。 |

### 3. CC-CEDICT 固有の処理

[MDBG 配布版](https://www.mdbg.net/chinese/dictionary?page=cc-cedict)の v1 出力を使用。
[編集規則](https://cc-cedict.org/wiki/syntax_v2)ではスラッシュとセミコロンに役割があるが、
旧来の訳語の列挙も混在する。スラッシュ区切りに1から番号を付け、これを
**語義の個数とみなさず、根拠を指す番号**とする。同じ品詞・形態なら複数番号を統合する。

- `CL:...` は見出しに対する量詞情報。「銀行」に量詞の品詞は付かない。
  本文内の括弧に埋め込まれた CL は本文ごと除去しない。
- [拘束形式の編集規則](https://cc-cedict.org/wiki/bound_forms)を反映し、
  `(bound form)` は該当部分だけに適用する。意味がある隘と、蜘蛛に現れるという情報だけの蜘を区別する。
  このラベルは話し言葉を中心とした記述なので、書き言葉の候補を機械的に削除しない。
- 別読み注記や参照先の語義から読みを新設しない。たとえば行 heng2 は道行の構成部分。
  単なる異体字・参照先だけなら保留し、後で参照先の表記と読みを確認する。
  「亦作」の英訳自体が "also written as" になる例があるため、文字列の先頭だけで全ての別表記を消さない。
- [教育部『重編國語辭典修訂本』の觀](https://dict.revised.moe.edu.tw/dictView.jsp?ID=4352&la=0&powerMode=0)
  と[人生觀](https://dict.revised.moe.edu.tw/dictView.jsp?ID=135914)も照合。
  `guan1` は「見方」の名詞と動詞、`guan4` は道観等、`Guan4` は姓として原本の行を保つ。
  `飲食觀` の正しい読みを選べるかは別に評価する。

### 4. 実測で確認した限界

次の集計は原本 2026-12-20 と [UD Chinese GSD](https://universaldependencies.org/treebanks/zh_gsd/index.html)
r2.19 の**学習部分だけ**を使用。Wikipedia 由来で、別規約から変換された繁体字データ。
[GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/index.html) は同じ文から作られており、
独立な評価用データとして足さない。コーパス本体は再配布しない。

```sh
curl -fL https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSD/r2.19/zh_gsd-ud-train.conllu -o /tmp/zh_gsd-ud-train.conllu
python3 -m pos.audit /tmp/zh_gsd-ud-train.conllu
```

学習ファイル SHA-256 は `e49c17c615b3492073825a5c2abcd68b5087d58686db0f314553ba103d3c65e9`。
整数IDの語を取り、FORM を繁簡両方の辞書表記と正規化なしで照合した。

| 範囲 | 異なり表記 | 延べトークン |
|---|---:|---:|
| 学習部分 | 17,613 | 98,614 |
| 辞書表記に一致 | 11,586 | 75,374 |
| うち複数 UPOS が観測された表記 | 1,585 | 38,619 |
| さらに原本が1行しかない表記 | 1,305 | 20,423 |

原本の行数だけでは兼類の検出に足りない。研究は NOUN 42 / VERB 36、學習は
NOUN 7 / VERB 10、在は ADP 882 / VERB 445 / ADV 24、了は AUX 607 / PART 38。
ただし個々の発音は未照合で、この集計を辞書の正答率や読み別の頻度には使えない。
的には SCONJ が1,922例、第一には NUM が97例、被は全334例が AUX。
この設計とは規約が異なるため、比較時は変換表か別集計が必要となる。

コーパスなしの `python3 -m pos.audit` でも全行を点検できる。
原本125,603件に対しスラッシュ区切り199,607部分、CL: を含む1,537件、
明示的な拘束形式583件。単純な参照だけに一致する7,267件は
[検査コード](annotation.py)の正規表現による下限的な拾い上げで、全異体字の総数ではない。

### 5. 出力の検証と学習時の注意

[語釈別の指示文](by_part.md)と比較用の[直接生成の指示文](prompt.md)に
同じタグ定義を挿入する。語釈別の回答も正規化して次の形式にそろえる。
モデルが自由に表記、ピンイン、語釈を書き直せない構造にした。
`analyses` は候補、`notes` は注記、`unresolved` は保留の番号。
`review` の USAGE は語釈に明記されない慣用的な兼類、REFERENCE は参照待ち、
UNCERTAIN は要再検討を示す。フラグは見出し単位。複数候補があるだけで保留にはしない。
スキーマ適合は語彙判断の正しさを保証しない。[ガイドラインへの追従研究](https://aclanthology.org/2024.findings-acl.478/)
は他領域での結果であり、この辞書でのモデル性能を推定する根拠にはしない。

[MeCab の学習仕様](https://taku910.github.io/mecab/learn.html)では
`eval-size` が先頭からの一致列数を決める。現行の4では、
同じ表層・同じ4列の「觀」名詞の guan1 と guan4 が区別できない。
読みを教師信号にする実験では既知語の5列目まで、繁簡の別も必要なら7列目までを
一致対象にする案を比較し、教師データと `rewrite.def`、`feature.def` を合わせて設計する。
`eval-size` だけを変えても読みの得点は学習されない。未知語は別設定で扱う。
英訳や見出しIDを接続状態に含めない。

## 100件の開発セットと実行方法

[pilot.jsonl](pilot.jsonl) は、この設計を試すために AI が作成した**暫定ラベル**。
独立した人手正解、未知データでの精度測定、外部モデルの推論結果のいずれでもない。
各行にグループ、原本の行、提案した回答、日本語の判断メモを格納した。
原本は [MDBG 版 CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict)
の2026-12-20版から抽出し、ラベルとメモを追加したもの。[CC BY-SA 4.0](../LICENSE) で配布する。

- 意図的に選んだ80件は同形異読など15件、内容語15件、機能語など25件、
  名詞句と数量表現15件、語構成10件。原本の行単位なので同じ表記の異読も1件ずつ数える。
- 残り20件はこの80件と例示見出しを除き、改行を除いた原文の前に
  `zh-lex-1\n` を付け、UTF-8の SHA-256 昇順で先頭から抽出した。
  [テスト](../test_pos_pilot.py)で元のスナップショットから再現する。
  直接生成の入出力例4件と語釈別の入出力例7件はこの100件に含めない。
  判断規則の設計には100件の一部を使用している。

| 集計 | 件数 |
|---|---:|
| 根拠となる部分 / 注記 / 保留 | 259 / 9 / 4 |
| 品詞・形態の候補 | 177 |
| 複数候補の行 / 複数の大分類を持つ行 | 39 / 31 |
| この標本で使った大分類 / ラベル / 形態 | 15 / 51 / 7 |
| 要確認の行 | 16（UNCERTAIN 9、USAGE 4、REFERENCE 3） |

未使用の7ラベルは `PRON.OTHER`、`DET.OTHER`、`DET.INT`、`PROPN.NAME.OTHER`、
`INTJ.SOUND`、`PUNCT`、`SYM`。後二者は主に将来の文アノテーション用。
保留した4部分は了 liao3 の異体字参照、被の皮肉用法、孫吳、心拙口夯。
後二者は参照しかない。發の量詞については[教育部の發](https://dict.revised.moe.edu.tw/dictView.jsp?ID=1532)
も参照したが、弾の個数と発射回数の区別は文脈例で再確認する。

### モデル入力と採点

リポジトリのルートで実行する。標準ライブラリだけで動き、API は呼び出さない。
`export` と `preview` は既存のディレクトリへの上書きを拒否する。

```sh
work=$(mktemp -d)
python3 -m pos.pilot export "$work/requests"
```

共通の指示文は `system.txt`、JSON Schema は `schema.json`。
`inputs.jsonl` の各行は `id` と `input` のみ。1リクエストにつき1行の
`input` を JSON で渡し、送信側で `id` と応答を結合する。
`id` は正規化した入力 JSON の SHA-256 の先頭24桁。語釈の変化でも変わる。
プロンプトやモデルの識別子を含まないので、実験ごとに使用した Git コミット、
モデル、設定、費用、失敗と再試行の件数を別に記録する。

回答は次の形の JSON Lines で100件用意する。下の例は「研究」用。

```json
{"id":"8041f99ea2d92b33ae0ed6c7","answer":{"analyses":[{"tag":"NOUN.COMMON","form":"WORD","parts":[1,2]},{"tag":"VERB.MAIN","form":"WORD","parts":[4,5]}],"notes":[3],"unresolved":[],"review":[]}}
```

```sh
python3 -m pos.pilot score "$work/answers.jsonl" > "$work/comparison.json"
```

IDの欠落・重複・混入、余計なフィールド、重複したJSONキー、根拠番号の欠落・範囲外、
明らかな注記の品詞化、同じ候補の重複などはエラーになる。
採点時は順序を無視し、(ID, ラベル) 単位の micro 適合率・再現率・F1 と、
集合が完全一致した見出し数を返す。分母ゼロは null。
大分類、細分類までのタグ、品詞と形態の組、根拠番号を含めた割当、レビューコードを別々に比較する。
`differences` が示す過不足は人が確認すべき差であり、直ちに誤りとはみなさない。
特に全保留を成功扱いせず、保留率と候補の再現率を確認する。
次段階のモデル選定には、開発に使わない別標本を人が独立に判定し、
不一致を裁定してから使う。[データ品質管理の調査研究](https://aclanthology.org/2024.cl-3.1/)も参照。

### 実際にどの候補を落とすか

[40文の対比例](contrasts.tsv)は、タグの違いが分かるように作成した開発用の例。
角括弧の文字列、読み、品詞、形態を指定し、`contrasts` で該当候補が辞書に残るかを調べる。
たとえば「我[在]北京。」「我[在]北京工作。」「我[在]看書。」は、同じ読みの
主動詞・介詞・進行副詞を区別する。「飲食[觀]」では guan4 の名詞があっても
guan1 の名詞がなければ欠落とする。結果には不足した候補を文とともに出す。

これらの文はモデルの入力に含めない。角括弧は確認箇所であり、正解とする単語境界ではない。
「白发」が一語として解析されても「发」の候補は独立に点検する。
この指標は過剰な候補を罰しないので、候補集合の適合率・再現率と併記する。
文中の一位候補や分割精度は測っていない。
補語・離合詞・受身の判断は、[UD の方向補語](https://universaldependencies.org/zh/dep/compound-dir.html)、
[程度補語](https://universaldependencies.org/zh/dep/compound-ext.html)、
[動賓複合語](https://universaldependencies.org/zh/dep/compound-vo.html)、
[短い受身](https://universaldependencies.org/zh/dep/aux-pass.html)も参照。

### 語釈番号を固定する方式

候補と根拠番号をモデルにまとめさせると、番号の捏造や省略が起き得る。
[`--by-part` の指示文](by_part.md)では、1回の依頼は原本1行のまま、
**必要な語釈番号をすべて必須キーにした個別スキーマ**を使う。
モデルには各番号の品詞と形態を選ばせ、[Python側](by_part.py)で
同一候補を集約し、共通の検証・採点に渡す。

```sh
python3 -m pos.pilot export "$work/parts" --by-part
python3 -m pos.pilot score "$work/part-answers.jsonl" --by-part
```

各行に `id`、`input`、`schema` が入る。IDは呼び出し側で保持する。
たとえば「研究」は3番の CL を除き、回答の `answer` に次の構造を要求する。

```json
{
  "1": [{"tag":"NOUN.COMMON","form":"WORD"}],
  "2": [{"tag":"NOUN.COMMON","form":"WORD"}],
  "4": [{"tag":"VERB.MAIN","form":"WORD"}],
  "5": [{"tag":"VERB.MAIN","form":"WORD"}],
  "review": []
}
```

- 独立した CL と発音注記、参照のみの部分、特定の複合語に限る用法、明示された姓は規則で振り分ける。
  単純な参照の処理は保留の記録まで。語義や品詞の転記は行わない。
  `see you next time` のような訳語は参照先の形式に合わないので判定に残す。
- 明示された拘束形と成語はその部分の形態を制限し、明示的な量詞の語釈は量詞の下位分類に絞る。
  品詞ごとに許可する形態をまとめ、JSON Schema の `anyOf` で選べる組を制限する。
  たとえば名詞と `SUFFIX` の組は生成できない。同じ組の重複などは応答後にも検査する。
  分類不能なら `DEFER` を単独で返して保留する。別名の注記になり得る部分だけで `NOTE` が使える。
  これらは変換時の指示であり、MeCab の品詞には含めない。
- 原本全体では125,603件のうち8,544件を規則だけで振り分け、初回のモデル入力は117,059件。
  この100件では93件を送信対象とし、7件は採点時に規則から復元する。
  7件は姓3件、意味の独立しない拘束形式2件、参照保留2件。
  規則で処理した分をモデルの正解として数えない。

### ローカル推論

[`llama-server`](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
の Unix ソケットを指定する。重みのダウンロード、サーバー起動、外部送信は
[`pos.local`](local.py) では行わない。次の例では1つ目の端末でサーバーを起動し、
2つ目で同じ `work` のパスを使う。分割 GGUF なら `model` は最初のファイル。

```sh
llama-server --offline --no-webui --no-mmproj --no-slots --host "$work/llama.sock" \
  -m "$model" -c 8192 -np 1 -t 4 --reasoning off
```

```sh
python3 -m pos.local "$work/llama.sock" "$work/run" --by-part
python3 -m pos.pilot score "$work/run/answers.jsonl" --by-part
```

直接生成との比較では両コマンドから `--by-part` を外し、出力先を変える。
各呼び出しは新しい会話で、スキーマ制約あり、温度0、seed 17、出力上限1,024トークン。
共通プロンプトはキャッシュ可能。正解・コメント・グループ・他の項目の回答は渡さない。
`report.json` の `scores_on_valid_calls` は規則だけで処理した行を除く。
`comparison_of_valid` はそれを含める。どちらも検査通過分だけを比較するので、
必ず全件数とエラー数も見る。不正回答は `errors` に記録し、終了コードを1とする。
完全な一括採点は欠落 ID がある間は失敗する。

比較実験では入力を最大5件ずつにまとめる。送信対象を安定した ID で昇順に並べ、
5件ごとに区切る。逆順では組み合わせを保ったまま、各組の中だけを反転する。
回答の外側のキーは A〜E。グループのキーに欠落・重複があれば対応を推測せず組全体を棄却し、
個々の語釈判定に問題があればその見出しだけを棄却する。

```sh
python3 -m pos.local "$work/llama.sock" "$work/fwd" --by-part --groups-of-five forward
python3 -m pos.local "$work/llama.sock" "$work/rev" --by-part --groups-of-five reverse
```

### MeCab で候補を確認

```sh
python3 -m pos.pilot preview "$work/dic"
mecab-dict-index -d "$work/dic" -o "$work/dic" -f utf-8 -t utf-8
printf '研究\n觀\n了\n' | mecab -r /dev/null -d "$work/dic" -a
python3 -m unittest -v
```

暫定ラベルから繁簡の表層を展開し、確認用の小辞書を作る。各候補の f[4:8] は
原本由来のままで、語釈欄はその行全体。候補別の根拠番号は JSONL に残す。
参照だけの2件は3表層行分の品詞を未設定にする。小辞書内で単語コストを計算し、接続コストはすべて0にするため、
この小辞書の一位出力は品質判定に使わない。

保存済みのモデル回答で組み立てる場合は次のコマンドを使う。正解側の候補は補わない。

```sh
python3 -m pos.pilot preview "$work/qwen" --by-part --answers pos/results/single.jsonl
mecab-dict-index -d "$work/qwen" -o "$work/qwen" -f utf-8 -t utf-8
printf '研究\n在\n學習\n睡覺\n' | mecab -r /dev/null -d "$work/qwen" -a -Olex
```

実験用の `-Olex` は表層、数値品詞ID、素性全体をタブで区切る。
最後の欄は [MeCab の出力指定](https://taku910.github.io/mecab/format.html)の
`%H` による CSV で、語釈内のカンマや引用符も復元できる。
[`pos-id.def`](pos-id.def) で58ラベルに2〜59を割り当てた。
たとえば「研究」は名詞が2、動詞が16、「研究生」は人を表す名詞で3。
形態は素性の4列目に残す。未設定と未知語は1。
[MeCab の実装](https://github.com/taku910/mecab/blob/master/mecab/src/dictionary_rewriter.cpp)
は上から最初に一致する規則を採るため、細分類を親より先に置く。
この ID はバインディングの `node.posid` で参照できる。左右の接続IDやコストは変わらない。

MeCab 0.996 で両方の小辞書をコンパイルし、各126表層形について
暫定ラベル版238行とモデル回答版229行の全候補の数値品詞IDと素性を再取得して照合した。
以下の衝突数は暫定ラベル版での集計。
表層と先頭4列だけで異読が衝突するのは行の2組、觀と观の各1組。
この100件では5列にすると衝突はなくなる。全辞書での保証はない。
テストは `mecab` と `mecab-dict-index` がともに PATH 上にあるときに
コンパイルと全候補の再照合も行う。さらに、標本で使わなかったラベルも含め、
許可した品詞と形態の全226通りを合成した辞書で数値品詞IDと素性の対応を検査する。
