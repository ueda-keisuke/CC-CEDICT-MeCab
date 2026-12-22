# CC-CEDICT-MeCab

[繁體中文](#hant) · [简体中文](#hans) · [日本語](#ja) · [English](#en)

[**v1.0.0**](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/tag/v1.0.0) · [安裝 / 安装 / 導入 / Install](#install) · [更新記錄 / 更新记录 / 変更履歴 / Changelog](CHANGELOG.md) · [評測 / 评测 / 評価 / Results](#experiments)

| v1.0.0 · 2026-12-22 UTC | 繁體中文 | 简体中文 | 日本語 | English |
|---|---|---|---|---|
| [**UTF-8 ZIP · 17.62 MiB**](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/cc-cedict-mecab-1.0.0-utf8.zip) | 已編譯詞典 | 已编译词典 | コンパイル済み辞書 | Ready for MeCab |
| [Source ZIP · 58.76 MiB](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/cc-cedict-mecab-1.0.0-source.zip) | 詞典原始檔 | 词典源文件 | 辞書ソース | Rebuild locally |
| [JSONL ZIP · 20.98 MiB](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/cc-cedict-mecab-1.0.0-annotations.zip) | 研究用自動標註 | 研究用自动标注 | 研究用の自動注釈 | Experimental annotations |

[SHA256SUMS](releases/v1.0.0/SHA256SUMS) · MeCab 0.996 · UTF-8 · CC-CEDICT 2026-12-21 · [CC BY-SA 4.0](LICENSE)

```text
我在北京大學學習中文。 → 我 在 北京 大學 學習 中文 。
研究生命的起源。       → 研究 生命 的 起源 。
我只要一碗面。         → 我 只 要 一 碗 面 。
只要你同意就行。       → 只要 你 同意 就 行 。
他們只好抱團取暖。     → 他們 只好 抱團取暖 。
```

<a id="hant"></a>
## 繁體中文

[安裝](#install) · [使用範例](#examples) · [查詞](#lookup) · [修正斷詞](#corrections) · [更新](#update) · [評測](#experiments)

這套 MeCab 現代漢語詞典支援繁體字和簡體字。可斷詞、標註詞性、顯示帶聲調數字的拼音與英語釋義，
並依上下文逐詞轉換繁簡字形。解壓縮[已編譯詞典](#install)後，只需 MeCab 和詞典目錄即可離線使用。

- 以 [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) 2026-12-21 版為基礎。
  先標註語料，再將每筆詞條的繁簡字形、讀音和各項釋義一起送給 Qwen4。125,610 筆都有回覆。
  結合語料後，122,663 筆有詞性候選，其餘 2,947 筆仍保留字形、讀音和原釋義。
- 優先採用短單位。「北京大學」切成「北京／大學」，「研究生」與「守株待兔」保留為一詞。
  如需調整，可用空格標出詞界，再用自己的例句訓練。
- 可用 `-a` 查看其他讀音與較長的候選詞。中文釋義、例句和量詞可另行查詢。
  自動標註尚未逐條人工校訂，多音字、詞性和繁簡轉換仍可能出錯。

<a id="hans"></a>
## 简体中文

[安装](#install) · [使用示例](#examples) · [查词](#lookup) · [修正分词](#corrections) · [更新](#update) · [评测](#experiments)

这套 MeCab 现代汉语词典支持简体字和繁体字。可以分词、标注词性、显示带声调数字的拼音和英语释义，
并根据上下文逐词转换简繁字形。解压[已编译词典](#install)后，只需 MeCab 和词典目录即可离线使用。

- 基于 [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) 2026-12-21 版。
  先标注语料，再将每个词条的繁简字形、读音和各项释义一起交给 Qwen4。125,610 个词条都有回复。
  结合语料后，122,663 个词条有候选词性，其余 2,947 个仍保留字形、读音和原释义。
- 优先采用短单位。“北京大学”切分为“北京／大学”，“研究生”和“守株待兔”保留为一个词。
  要调整分词，可以用空格标出词界，再用自己的例句训练。
- 使用 `-a` 可查看其他读音和更长的候选词。中文释义、例句和量词可单独查询。
  自动标注尚未逐条人工校对，多音字、词性和简繁转换仍可能出错。

<a id="ja"></a>
## 日本語

[導入](#install) · [使用例](#examples) · [語彙検索](#lookup) · [分割の修正](#corrections) · [更新](#update) · [評価](#experiments)

繁体字と簡体字に対応した現代中国語の MeCab 辞書です。分かち書き、品詞、声調番号付きピンイン、英訳の表示、
単語ごとの繁簡変換ができます。[コンパイル済み辞書](#install)を展開すれば、MeCab と辞書だけでオフラインで使えます。

- [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) の2026年12月21日版を使用。
  先にコーパスを注釈し、原本1件ごとに繁体字・簡体字・読み・各語釈をまとめて Qwen4 に渡しました。
  全125,610件に回答があり、コーパスと合わせて122,663件に品詞候補が付きました。
  残りの2,947件も表記・読み・語釈を保持しています。
- [短単位](pos/SHORT.md)を優先し「北京／大学」と分け、「研究生」「守株待兔」は一語にします。
  区切りを変えたいときは、希望の分割を空白で示した例文を使って追加学習できます。
- 長い見出しや異読は `-a` で確認できます。中国語の語釈、用例、量詞は別途検索できます。
  自動注釈は全件を人手で校閲していません。文脈によって読み・品詞・変換先を誤ることがあります。

<a id="en"></a>
## English

[Install](#install) · [Examples](#examples) · [Lookup](#lookup) · [Correct segmentation](#corrections) · [Update](#update) · [Evaluation](#experiments)

A MeCab dictionary for modern Mandarin. It segments traditional and simplified Chinese, assigns parts of speech,
returns pinyin with tone numbers and English definitions, and converts between scripts word by word.
Unzip the [compiled dictionary](#install) and use it offline with MeCab alone.

- We annotated corpus sentences first, then processed the 2026-12-21
  [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) release with Qwen4. Each request covered
  one entry, including both spellings, the reading and the individual glosses. All 125,610 entries received an answer.
  Combining these results with the corpus gave us POS candidates for 122,663 entries. The remaining 2,947 keep their original
  spellings, readings and definitions.
- [Short units](pos/SHORT.md) split 北京大学 into 北京 and 大学 while keeping 研究生 and 守株待兔 intact.
  You can train different boundaries with your own space-separated sentences.
- Use `-a` to inspect longer candidates and alternative readings. Chinese explanations, examples and
  classifiers are available through the separate lookup tool. The annotations have not had a full human review.
  Readings, tags and script choices can be wrong in context.

<a id="install"></a>
## 安裝 · 安装 · 導入 · Install

[MeCab 0.996](https://taku910.github.io/mecab/) · UTF-8 · [Homebrew](https://formulae.brew.sh/formula/mecab) / [Debian](https://packages.debian.org/trixie/mecab-utils)

```sh
# macOS · Homebrew
brew install mecab
export PATH="$(brew --prefix mecab)/libexec/mecab:$PATH"
```

```sh
# Debian
sudo apt install mecab mecab-utils unzip curl git
export PATH="/usr/lib/mecab:$PATH"
```

### A · 已編譯詞典 · 已编译词典 · コンパイル済み辞書 · Compiled dictionary

- 解壓縮後可直接使用。已在 macOS arm64 測試。其他環境若無法載入，請用下方的原始檔編譯。
- 解压后可直接使用。已在 macOS arm64 测试。其他环境若无法加载，请用下方的源文件编译。
- 展開後すぐに使えます。macOS arm64 で動作確認済みです。読み込めない環境では下のソースからビルドしてください。
- Unzip and run with MeCab. Tested on macOS arm64. The data is little-endian. If your build cannot load it, use the source ZIP below.

```sh
url=https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0
dic=cc-cedict-mecab-1.0.0-utf8
curl -fLO "$url/$dic.zip" && unzip -q "$dic.zip"
cat "$dic/VERSION"
# 1.0.0
echo '我在北京大学学习中文。' | mecab -r /dev/null -d "$dic" -Owakati
# 我 在 北京 大学 学习 中文 。
```

[`VERSION`](VERSION) = 1.0.0 · [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) = 2026-12-21 · `mecab -D` = 102 (檔案格式 / 文件格式 / 辞書ファイル形式 / binary format)

<a id="build"></a>
### B · 自行編譯 · 自行编译 · 手元でビルド · Build from source

- 僅在需要自行編譯時執行。已包含訓練好的成本。請整套使用同一版本的檔案。
- 仅在需要自行编译时运行。已包含训练好的代价。请使用同一版本的整套文件。
- 自分でビルドする場合だけ実行します。学習済みのコストを含みます。同じ版のファイル一式を使ってください。
- Optional local build. The source ZIP includes learned costs. Keep its 232,166-row CSV, connection matrix and configuration together.

```sh
url=https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0
dic=cc-cedict-mecab-1.0.0-source
curl -fLO "$url/$dic.zip" && unzip -q "$dic.zip"
mecab-dict-index -d "$dic" -o "$dic" -f utf-8 -t utf-8
echo '我在北京大学学习中文。' | mecab -r /dev/null -d "$dic" -Owakati
# 我 在 北京 大学 学习 中文 。
```

<a id="examples"></a>
## 使用範例 · 使用示例 · 使用例 · Examples

```sh
echo '我吃了一碗面。' | mecab -r /dev/null -d "$dic" -Otraditional
# 我 吃 了 一 碗 麵 。

echo '他們只好抱團取暖。' | mecab -r /dev/null -d "$dic" -Osimplified
# 他们 只好 抱团取暖 。

echo '飲食觀' | mecab -r /dev/null -d "$dic"
# 飲食 → NOUN.COMMON · yin3 shi2
# 觀   → NOUN.COMMON · guan1

printf '%s\n' '她写了三行字。' '今天去也行。' | \
  mecab -r /dev/null -d "$dic" -O '' -F '%m[%f[4]] ' -U '%m ' -E '\n'
# 她[ta1] 写[xie3] 了[le5] 三[san1] 行[hang2] 字[zi4] 。[]
# 今天[jin1 tian1] 去[qu4] 也[ye3] 行[xing2] 。[]

echo '行' | mecab -r /dev/null -d "$dic" -a
# xing2 / heng2 / hang2
```

| cedict.csv | 繁體中文 | 简体中文 | 日本語 | English |
|---|---|---|---|---|
| 1–4 | 詞形、左 ID、右 ID、成本 | 词形、左 ID、右 ID、代价 | 表層形、左 ID、右 ID、コスト | Surface, left ID, right ID, cost |
| 5–8 | 詞性與形式 | 词性与形式 | 品詞と形態 | POS and form |
| 9–11 | 拼音、繁體、簡體 | 拼音、繁体、简体 | ピンイン、繁体字、簡体字 | Pinyin, traditional, simplified |
| 12 | 英語釋義 | 英语释义 | 英訳 | English definition |

英語釋義可能含逗號，請用 CSV 解析器讀取檔案。 / 英语释义可能含逗号，请用 CSV 解析器读取文件。<br>
英訳にカンマを含むため、ファイルには CSV パーサーを使ってください。 / Parse the file with a CSV reader.
The default MeCab display can contain unescaped commas.

<details>
<summary>Python · mecab-python3 1.0.12 · fugashi 1.5.2</summary>

```python
import MeCab

args = "-r /dev/null -d ./cc-cedict-mecab-1.0.0-utf8"
print(MeCab.Tagger(args + " -Owakati").parse("我在北京大学学习中文。").strip())
# 我 在 北京 大学 学习 中文 。
```

```python
import fugashi

tagger = fugashi.GenericTagger("-r /dev/null -d ./cc-cedict-mecab-1.0.0-utf8")
print([(w.surface, w.feature[4]) for w in tagger("飲食觀")])
# [('飲食', 'yin3 shi2'), ('觀', 'guan1')]
```

</details>

<a id="lookup"></a>
## 查詞 · 查词 · 語彙検索 · Lookup

Python 3.10+ · 標準函式庫 / 标准库 / 標準ライブラリ / standard library

- [研究用 JSONL](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/cc-cedict-mecab-1.0.0-annotations.zip) 可直接解壓縮。以下查詞、訓練與更新指令請在專案根目錄執行。
- 研究用 JSONL 可以直接解压。以下查词、训练和更新命令请在项目根目录执行。
- 研究用 JSONL は展開してそのまま読めます。以下の検索・追加学習・更新コマンドはリポジトリ直下で実行します。
- Unzip the research archive to read `entries.jsonl` directly. For the lookup, training and update commands below, use the repository root.

```sh
git clone --depth 1 --branch v1.0.0 https://github.com/ueda-keisuke/CC-CEDICT-MeCab.git
cd CC-CEDICT-MeCab
```

```sh
python3 -m pos.lookup 手推車 手推车
python3 -m pos.lookup 行 --pinyin hang2
python3 -m pos.lookup 研究 --evidence pos/results/evidence.jsonl
# UD GSD · NOUN × 42 · VERB × 36
python3 -m pos.lookup 行 --json
```

- 同一筆的兩種字形只顯示一次。異讀分列。MeCab 顯示該詞條的全部英語釋義，查詞工具另列各義項的詞性、中文釋義和例句。
- 同一词条的两种字形只显示一次。不同读音分开列出。MeCab 显示该词条的全部英语释义，查词工具另列各义项的词性、中文释义和例句。
- 同じ原本の両表記は1件にまとめ、異読は分けます。MeCab ではその原本の英訳をすべて表示し、検索では語義別の品詞や中国語の語釈・用例も表示します。
- Each entry appears once, even if you request both spellings. MeCab returns every English gloss for the selected entry. Lookup adds POS candidates, Chinese explanations and examples by sense.

[全詞典匯出 / 导出全部词条 / 全件を復元 / Restore all entries](pos/FULL.md) · [Answers](pos/results/paired.jsonl.gz) · [Corpus counts](pos/results/evidence.jsonl)

```sh
python3 -m pos.expand restore pos/results/paired.jsonl.gz work/enriched --scope all \
  --evidence pos/results/evidence.jsonl
wc -l work/enriched/entries.jsonl work/enriched/review.jsonl
# 125610 work/enriched/entries.jsonl
#  35505 work/enriched/review.jsonl
```

- 請使用新的輸出目錄。⚑ 和 `review.jsonl` 標示需核對的項目，包含斷詞分歧和編註。這些筆數無法直接換算成錯誤率。
- 请使用新的输出目录。⚑ 和 `review.jsonl` 标出需要核查的项目，包括分词分歧和编注。条目数不能直接换算成错误率。
- 出力先は新しいディレクトリを指定します。⚑ と `review.jsonl` は分割案の相違や編集注なども含むため、件数から誤り率は求められません。
- Choose a fresh output directory. The ⚑ marker and `review.jsonl` include boundary disagreements and editorial notes. Their count does not measure the error rate.

<a id="corrections"></a>
## 修正斷詞 · 修正分词 · 分割の修正 · Correct segmentation

Python 3.10+ · `mecab` · `mecab-dict-index` · `mecab-cost-train` · `mecab-dict-gen` · [MeCab training](https://taku910.github.io/mecab/learn.html)

[訓練範例 / 训练示例 / 追加例 / Sample](corpus/corrections/institutions.example) · [学習と評価の詳細 / Training guide](corpus/corrections/README.md)

- 比方說，想把大學全名當作一詞，可用下列例句另外訓練。每行一句，以空格分隔詞典裡的漢字詞，繁簡擇一即可。
- 比如，想把大学全名作为一个词，可以用以下例句单独训练。每行一句，用空格分隔词典里的汉字词，简繁任选一种。
- 大学名全体を一語にしたい場合の追加学習例です。辞書にある漢字語を空白で区切り、1行に1文、繁簡の片方だけを指定します。
- This optional example keeps university names together. Write one sentence per line with spaces between known Han words. Use one spelling per sentence.

```sh
python3 -m corpus.adapt work/my-dic --add corpus/corrections/institutions.example
echo '我在北京大學學習中文。' | mecab -r /dev/null -d work/my-dic/before -Owakati
# 我 在 北京 大學 學習 中文 。
echo '我在北京大學學習中文。' | mecab -r /dev/null -d work/my-dic/after -Owakati
# 我 在 北京大學 學習 中文 。
```

- 將 `--add` 後的路徑改為自己的檔案。每次都從原版 ZIP 開始，在新的目錄下產生詞典和 `report.json`。
- 把 `--add` 后的路径换成自己的文件。每次都从原版 ZIP 开始，在新目录下生成词典和 `report.json`。
- `--add` に自分のファイルを指定します。毎回、元の ZIP から新しい出力先に辞書と `report.json` を生成します。
- Pass your own file to `--add`. Each run starts from the original ZIP and writes both dictionaries and `report.json` to a new directory.

<a id="update"></a>
## 更新與測試 · 更新与测试 · 更新とテスト · Updates and tests

[差異 / 差异 / 前版との差分 / Changes](pos/results/update.json) · [再開 / 继续处理 / 再開手順 / Resume](pos/FULL.md#新規推論と再開)

- 可先下載 MDBG v1 原檔比較差異。12 月 21 日新增 7 筆、修訂 4 筆，只有這 11 筆需要重新查詢 Qwen4。
- 可以先下载 MDBG v1 原文件比较差异。12 月 21 日新增 7 条、修改 4 条，只需将这 11 条交给 Qwen4。
- MDBG v1 の原本を別に取得して比較できます。12月21日の更新では追加7件・変更4件だけを Qwen4 に送りました。
- Preview an MDBG v1 update in a separate file. The December 21 release reused 125,599 answers. Only 7 additions and 4 revisions needed new calls.

```sh
mkdir -p work
curl -fL https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz -o work/next.gz
python3 -m pos.updates cedict_ts.u8 work/next.gz
python3 -m unittest
```

<a id="base"></a>
### 無詞性對照版 · 无词性对照版 · 品詞なしの比較用辞書 · Baseline without POS

- 根目錄的對照版共 203,761 列，接續成本由 224 個斷詞範例訓練而得。`--update` 會覆寫原檔，並重建 CSV 和接續矩陣。Qwen4 ZIP 保持原樣。
- 根目录的对照版共 203,761 行，连接代价由 224 个分词示例训练得出。`--update` 会覆盖原文件，重新生成 CSV 和连接矩阵。Qwen4 ZIP 保持不变。
- 以下は直下の比較用辞書です。203,761行で、224例から接続コストを学習しました。`--update` は原本を置き換え、CSV と接続表を再生成します。Qwen4 版の ZIP は更新されません。
- The root dictionary has 203,761 rows and connection costs learned from 224 examples. `--update` replaces the source and regenerates the root CSV and matrix. The Qwen4 ZIP remains unchanged.

```sh
mkdir -p work/base
mecab-dict-index -d . -o work/base -f utf-8 -t utf-8
cp dicrc work/base/
```

| 指令 / 命令 / コマンド / Command | 繁體中文 | 简体中文 | 日本語 | English |
|---|---|---|---|---|
| `python3 cedict_to_csv.py` | 離線重建 | 离线重建 | 同梱原本から再生成 | Regenerate offline |
| `python3 cedict_to_csv.py --update` | 下載最新原檔並重建 | 下载最新源文件并重建 | 最新原本を取得して再生成 | Fetch MDBG v1 and regenerate |
| `python3 cedict_to_csv.py --no-corrections` | 移除斷詞修正 | 去掉分词修正 | 分割修正を外す | Disable learned connections |
| `python3 cedict_to_csv.py --source-order` | 再還原讀音順序 | 再还原读音顺序 | さらに読みを原本順に戻す | Also restore source order for readings |
| `python3 cedict_to_csv.py --legacy-costs` | 舊版詞長成本 | 旧版词长代价 | 従来の長さ優先 | Restore length-only costs |

<a id="experiments"></a>
## 評測 · 评测 · 評価 · Evaluation

[測定方法 / Methods](corpus/EVALUATION.md) · [Test results](corpus/results/evaluation.json) · [Benchmarks](corpus/results/benchmark.json)

| UD Chinese r2.19 | 句 / 文 / Sentences | [2020](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/tree/61e2794c475313adf241b739fcde8acb4520c1ea) F1 | [Baseline](#base) F1 | [Qwen4](#install) F1 | Qwen4 joint F1 (UPOS) |
|---|---:|---:|---:|---:|---:|
| [GSD](https://universaldependencies.org/treebanks/zh_gsd/index.html) 繁 | 496 | 77.85% | 81.57% | **84.43%** | 69.37% |
| [GSDSimp](https://universaldependencies.org/treebanks/zh_gsdsimp/index.html) 简 | 496 | 77.98% | 81.63% | **84.58%** | 69.51% |
| [PUD](https://universaldependencies.org/treebanks/zh_pud/index.html) | 1,000 | 81.44% | 82.98% | **85.31%** | 74.70% |

- 前三欄 F1 衡量斷詞，最後一欄要求詞界和詞性都正確。GSD 與 GSDSimp 是同一批句子的兩種字形。
  在 PUD，三套詞典都未收錄的詞，對照版與 Qwen4 版的召回率同為 24.99%。
- 前三列 F1 衡量分词，最后一列要求词界和词性都正确。GSD 与 GSDSimp 是同一批句子的两种字形。
  在 PUD 中，三套词典都未收录的词，对照版与 Qwen4 版的召回率均为 24.99%。
- 最初の3つは分割 F1、右端は分割と品詞大分類がともに正しい場合の F1 です。GSD と GSDSimp は同じ文の繁簡です。
  PUD で3辞書に共通する未知語の再現率は、比較用と Qwen4 版でともに24.99%でした。
- The first three F1 scores measure word boundaries. The last also requires a matching POS tag. GSD and GSDSimp are parallel texts.
  On PUD, recall for words missing from all three dictionaries was 24.99% for both the baseline and Qwen4.

| MeCab 0.996 · macOS arm64 | [CPP](corpus/POLYPHONES.md) 多音字 / Reading accuracy¹ | 字/秒 · chars/s | Peak RSS | Binaries |
|---|---:|---:|---:|---:|
| 2020 | 77.97% | 6,025,865 | 11.78 MiB | 24.84 MiB |
| Baseline | 91.08% | 5,497,638 | 13.11 MiB | 27.68 MiB |
| Qwen4 | **96.62%** | 4,720,698 | 55.26 MiB | 79.20 MiB |

¹ 9,356 字 · 含聲調 / 含声调 / 声調を含む / Tone included

[Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) · [Q4_K_M](pos/qwen4.sha256) · [詞條處理記錄 / 词条处理记录 / 照合記録 / Verification](pos/results/receipts.json)

- Qwen4 標註了 1,200 句，其中 1,049 句通過檢查。另以 1,660 個斷詞例訓練詞與詞的接續成本。
  表中的差異反映詞典和訓練方法的整體變化。執行 MeCab 時不載入 Qwen4。
- Qwen4 标注了 1,200 句，其中 1,049 句通过检查。另用 1,660 个分词示例训练词与词之间的连接代价。
  表中的差异反映词典和训练方法的整体变化。运行 MeCab 时无需加载 Qwen4。
- Qwen4 で1,200文に注釈を付け、検査を通った1,049文を使いました。別に1,660例で語の接続コストを学習しました。
  数値の差には辞書と学習方法の変更全体が影響します。解析時に Qwen4 は読み込みません。
- Qwen4 annotated 1,200 sentences and 1,049 passed screening. We also trained word-pair costs on 1,660 examples.
  These scores reflect all dictionary and training changes together. MeCab runs without loading Qwen4.

| 資料 / ドキュメント / Documentation | 內容 / 内容 / Scope |
|---|---|
| [コーパスと学習](corpus/README.md) · [繁簡の比較](corpus/PARALLEL.md) | Sentence annotation, sources and paired script trials |
| [品詞体系](pos/README.md) · [Tag inventory](pos/inventory.json) | 17 major categories, 58 tags, 7 forms |
| [全件の処理](pos/FULL.md) · [Prompt](pos/paired.md) · [Loop](pos/full.py) | One request per entry, all senses, verification and reuse |
| [読みと字形](corpus/POLYPHONES.md) · [短単位](pos/SHORT.md) · [修正例](corpus/corrections/PAIRED.md) | Reading, script conversion and segmentation training |

## 授權 · 许可 · ライセンス · License

[CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) © CC-CEDICT contributors,
published by MDBG. Based on CEDICT © 1997, 1998 Paul Andrew Denisowski.

原始詞典與轉換後的詞典 / 原始词典及转换后的词典 / 辞書の原本と加工版 / Source and converted dictionaries
— [CC BY-SA 4.0](LICENSE) · [License terms](https://creativecommons.org/licenses/by-sa/4.0/)

[語料來源 / 语料来源 / コーパスの出典 / Corpus sources and licenses](corpus/README.md) · [CPP](corpus/POLYPHONES.md) · [PUD](corpus/SCALE.md)
