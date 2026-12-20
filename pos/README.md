# 中国語の辞書用品詞体系 zh-lex-1

**1件は CC-CEDICT 原本の1行。出力は、その読みで使える品詞の集合。**
たとえば「研究」は「一項研究」では名詞、「研究問題」では動詞になり得る。
この段階では両方を保持する。文中の境界・品詞・読みの選択は後の課題とする。
このディレクトリは実験用で、配布用の `cedict.csv` と `dicrc` は変更しない。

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

[プロンプト](prompt.md)にタグ定義を挿入し、各見出しの JSON を独立に渡す。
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
