# CC-CEDICT-MeCab

[繁體中文](#hant) · [简体中文](#hans) · [日本語](#ja) · [English](#en)

```text
我在北京大學學習中文。 → 我 在 北京 大學 學習 中文 。
研究生命的起源。       → 研究 生命 的 起源 。
请把门打开。           → 请 把 门 打开 。
门上的把手坏了。       → 门 上 的 把手 坏 了 。
守株待兔               → 守株待兔
```

<a id="hant"></a>
## 繁體中文

[編譯](#build) · [使用範例](#examples) · [修正斷詞](#corrections) · [更新](#update) · [實驗結果](#experiments)

這是一套以 [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) 為基礎的 MeCab 現代漢語詞典。
支援繁體字與簡體字，可斷詞、查詢以數字標示聲調的漢語拼音和英語釋義，也可逐詞轉換繁簡字形。
MDBG 於 2026-12-20 發布的詞典有 125,603 筆詞條，轉換後共有 203,749 列 MeCab 資料。

- 編譯後只需 MeCab 和詞典目錄即可離線使用。`-Owakati` 用於斷詞，`-Otraditional` 轉繁體，
  `-Osimplified` 轉簡體。未登錄詞和標點保留原文。
- 預設採用[短單位](pos/SHORT.md)，將「北京大學」切成「北京／大學」，保留「研究生」和「守株待兔」。
  用 `-a` 可查看較長的詞和其他讀音。多音字或一對多的繁簡對應仍可能選錯。
- 隨附詞典從 224 句斷詞修正範例學得 1,759 組非零接續成本。若想改善某處斷詞，
  可用空格標出期望的詞界，再加入不同用法的例句重新訓練。
  預設詞典的詞性欄仍留空。另有先標註語料、再逐條補充詞彙資料的 Qwen4 實驗。

<a id="hans"></a>
## 简体中文

[编译](#build) · [使用示例](#examples) · [修正分词](#corrections) · [更新](#update) · [实验结果](#experiments)

这是一套基于 [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) 的 MeCab 现代汉语词典。
支持简体字和繁体字，可分词、查询带声调数字的汉语拼音和英语释义，也可逐词转换简繁字形。
MDBG 于 2026-12-20 发布的词典收录了 125,603 个词条，转换后共有 203,749 行 MeCab 数据。

- 编译后只需 MeCab 和词典目录即可离线使用。`-Owakati` 用于分词，`-Osimplified` 转简体，
  `-Otraditional` 转繁体。未登录词和标点保留原文。
- 默认采用[短单位](pos/SHORT.md)，将“北京大学”切分为“北京／大学”，保留“研究生”和“守株待兔”。
  用 `-a` 可查看较长的词和其他读音。多音字或一对多的简繁对应仍可能选错。
- 自带词典从 224 句分词修正示例中学到了 1,759 组非零连接代价。想改进某处的分词时，
  可以用空格标出期望的词界，再加入体现不同用法的例句重新训练。
  默认词典的词性栏仍未填写。另有先标注语料、再逐条补充词汇信息的 Qwen4 实验。

<a id="ja"></a>
## 日本語

[ビルド](#build) · [使用例](#examples) · [分割の修正](#corrections) · [更新](#update) · [実験結果](#experiments)

[CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) を使った現代中国語の MeCab 辞書です。
繁体字と簡体字に対応し、分かち書き、声調番号付きピンインと英訳の表示、単語ごとの繁簡変換ができます。
MDBG が2026年12月20日に配布した原本125,603件から、MeCab 用に203,749行を生成しています。

- ビルド後は MeCab と辞書ディレクトリだけでオフライン実行できます。`-Owakati` で分かち書き、
  `-Otraditional` で繁体字、`-Osimplified` で簡体字に変換します。未知語と句読点は元の表記を保ちます。
- 標準は[短単位](pos/SHORT.md)です。「北京／大学」と分け、「研究生」「守株待兔」は一語のまま残します。
  長い見出しや異なる読みも `-a` で確認できます。文脈によって読みや変換先を誤ることがあります。
- 同梱辞書は224文の修正例から1,759組の非ゼロの接続コストを学習しました。
  分割を直すには、希望の区切りを空白で示し、同じ語の別の使い方も添えて再学習できます。
  標準辞書の品詞欄は未設定です。コーパスの注釈を先に作り、原本1件ずつの語彙情報を補う
  Qwen4 の実験版もあります。

<a id="en"></a>
## English

[Build](#build) · [Examples](#examples) · [Correct segmentation](#corrections) · [Update](#update) · [Experiments](#experiments)

A MeCab dictionary for modern Mandarin based on [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict).
It segments traditional and simplified text, displays pinyin with tone numbers and English definitions,
and converts character forms word by word. The MDBG release dated 2026-12-20 contains 125,603 entries
and produces 203,749 MeCab rows.

- After compilation, only MeCab and the dictionary directory are needed offline. Use `-Owakati` for
  segmentation, `-Otraditional` for traditional characters and `-Osimplified` for simplified characters.
  Unknown words and punctuation keep their original spelling.
- The default [short units](pos/SHORT.md) split 北京大学 into 北京 and 大学 while keeping 研究生
  and 守株待兔 intact. Use `-a` to inspect longer words and alternative readings.
  The first choice can be wrong when pronunciation or spelling depends on context.
- The bundled dictionary uses 1,759 nonzero connection costs learned from 224 corrected sentences.
  To change a boundary, mark it with a space and retrain with examples of contrasting uses.
  The bundled POS fields are unset. A separate Qwen4 experiment annotates corpus sentences
  before enriching individual dictionary entries.

<a id="build"></a>
## 編譯 · 编译 · ビルド · Build

[MeCab 0.996](https://taku910.github.io/mecab/) · UTF-8 · [Homebrew](https://formulae.brew.sh/formula/mecab) / [Debian](https://packages.debian.org/trixie/mecab-utils)

```sh
# macOS · Homebrew
brew install mecab
export PATH="$(brew --prefix mecab)/libexec/mecab:$PATH"
```

```sh
# Debian
sudo apt install mecab mecab-utils
export PATH="/usr/lib/mecab:$PATH"
```

在專案根目錄執行。 / 在项目根目录执行。 / リポジトリ直下で実行します。 / Run from the repository root.

```sh
mkdir -p work/base
mecab-dict-index -d . -o work/base -f utf-8 -t utf-8
cp dicrc work/base/
```

<a id="examples"></a>
## 使用範例 · 使用示例 · 使用例 · Examples

```sh
echo '我在北京大学学习中文。' | mecab -r /dev/null -d work/base -Owakati
# 我 在 北京 大学 学习 中文 。

echo '我在北京大学学习中文。' | mecab -r /dev/null -d work/base -Otraditional
# 我 在 北京 大學 學習 中文 。

echo '我在北京大學學習中文。' | mecab -r /dev/null -d work/base -Osimplified
# 我 在 北京 大学 学习 中文 。

echo '飲食觀' | mecab -r /dev/null -d work/base
# 飲食 → yin3 shi2
# 觀   → guan1

echo '行' | mecab -r /dev/null -d work/base -a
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

<a id="corrections"></a>
## 修正斷詞 · 修正分词 · 分割の修正 · Correct segmentation

[訓練範例 / 训练示例 / 追加例 / Sample](corpus/corrections/extra.example) · [学習と評価の詳細 / Training guide](corpus/corrections/README.md)

- 每行一句，用空格分隔已收錄的漢字詞。將 `--add` 後的路徑換成自己的檔案，每次使用新的輸出目錄。
- 每行一句，用空格分隔已收录的汉字词。将 `--add` 后的路径换成自己的文件，每次使用新的输出目录。
- 既存の漢字語を空白で区切り、1行に1文を書きます。`--add` に自分のファイルを指定し、出力先は毎回変えてください。
- Write one sentence per line with spaces between known Han words. Pass your file to `--add` and
  choose a new output directory for each run. The bundled dictionary stays intact.

```sh
python3 -m corpus.correct train work/my-dic --add corpus/corrections/extra.example
echo '他用力拉开门。' | mecab -r /dev/null -d work/my-dic/before -Owakati
# 他用 力 拉开 门 。
echo '他用力拉开门。' | mecab -r /dev/null -d work/my-dic/after -Owakati
# 他 用力 拉开 门 。
echo '這筆錢不能挪作他用。' | mecab -r /dev/null -d work/my-dic/after -Owakati
# 這 筆 錢 不能 挪 作 他用 。
```

Python 3.10+ · `mecab` · `mecab-dict-index` · `mecab-cost-train` · `mecab-dict-gen` · [MeCab training](https://taku910.github.io/mecab/learn.html)

<a id="update"></a>
## 更新與測試 · 更新与测试 · 更新とテスト · Updates and tests

Python 3.10+ · 標準函式庫 / 标准库 / 標準ライブラリ / standard library

| 指令 / 命令 / コマンド / Command | 繁體中文 | 简体中文 | 日本語 | English |
|---|---|---|---|---|
| `python3 cedict_to_csv.py` | 離線重建 | 离线重建 | 同梱原本から再生成 | Regenerate offline |
| `python3 cedict_to_csv.py --update` | 下載最新原檔並重建 | 下载最新源文件并重建 | 最新原本を取得して再生成 | Fetch MDBG v1 and regenerate |
| `python3 cedict_to_csv.py --no-corrections` | 移除斷詞修正 | 去掉分词修正 | 分割修正を外す | Disable learned connections |
| `python3 cedict_to_csv.py --source-order` | 再還原讀音順序 | 再还原读音顺序 | さらに読みを原本順に戻す | Also restore source order for readings |
| `python3 cedict_to_csv.py --legacy-costs` | 舊版詞長成本 | 旧版词长代价 | 従来の長さ優先 | Restore length-only costs |
| `python3 -m unittest` | 執行測試 | 运行测试 | テスト | Run tests |

`cedict.csv` + `matrix.def` → [請一起重新編譯 / 请一起重新编译 / 両方を再ビルド / Rebuild both together](#build)

<a id="experiments"></a>
## 實驗結果 · 实验结果 · 実験結果 · Experiments

[UD Chinese PUD r2.19](https://universaldependencies.org/treebanks/zh_pud/index.html) · 1,000 sentences · 21,415 tokens · [測定方法 / Evaluation](corpus/SCALE.md)

| 繁體中文 | 简体中文 | 日本語 | English | F1 |
|---|---|---|---|---:|
| 詞長優先 | 词长优先 | 長さ優先 | Length only | 81.30% |
| 短單位 | 短单位 | 短単位 | Short units | 82.20% |
| **隨附詞典** | **自带词典** | **配布版** | **Bundled** | **82.98%** |
| 再加入詞性與語料訓練 | 再加入词性和语料训练 | 品詞とコーパス学習も併用 | Experimental POS and corpus training | 83.44% |

- 各組使用同一版 CC-CEDICT。Qwen4 標註了 1,200 句，採用其中 1,049 句。繁簡不重複計數。
  每次處理一筆詞條的全部釋義與兩種字形。已試作 388 筆，上表的實驗版使用其中 132 筆的候選詞性。
- 各组使用同一版 CC-CEDICT。Qwen4 标注了 1,200 句，采用其中 1,049 句。简繁不重复计数。
  每次处理一个词条的全部释义和两种字形。已试做 388 个词条，表中的实验版使用其中 132 个的候选词性。
- 同じ版の CC-CEDICT を使用。Qwen4 で1,200文に注釈を付け、1,049文を学習に採用しました。
  繁簡は二重に数えず、原本1件の全語釈と両表記を一度に扱います。辞書側の試行は388原本で、
  表の実験版にはそのうち132原本の候補を使いました。全件の処理は未実施です。
- All rows use the same CC-CEDICT snapshot. Qwen4 annotated 1,200 sentences and 1,049 passed screening.
  Each sentence counts once across scripts. A lexical request covers all glosses and both spellings of
  one source entry. The pilot covers 388 entries, of which 132 supplied candidates for this experiment.

| 資料 / ドキュメント / Documentation | 內容 / 内容 / 内容 / Scope |
|---|---|
| [コーパスと学習](corpus/README.md) · [繁簡の比較](corpus/PARALLEL.md) | Sentence annotation, attribution and paired script trials |
| [品詞体系](pos/README.md) · [Tag inventory](pos/inventory.json) | 17 major categories, 58 tags, 7 forms |
| [原本ごとの拡張](pos/ENRICHMENT.md) · [Prompt](pos/bound.md) · [Qwen4 pilot](pos/results/EXPANDED.md) | Per-gloss annotation, offline replay and resume |
| [読みと字形](corpus/POLYPHONES.md) · [短単位](pos/SHORT.md) | Reading preferences, script conversion and segmentation |

## 授權 · 许可 · ライセンス · License

[CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) © CC-CEDICT contributors,
published by MDBG. Based on CEDICT © 1997, 1998 Paul Andrew Denisowski.

原始詞典與轉換後的詞典 / 原始词典及转换后的词典 / 辞書の原本と加工版 / Source and converted dictionaries
— [CC BY-SA 4.0](LICENSE) · [License terms](https://creativecommons.org/licenses/by-sa/4.0/)

[語料來源 / 语料来源 / コーパスの出典 / Corpus sources and licenses](corpus/README.md) · [CPP](corpus/POLYPHONES.md) · [PUD](corpus/SCALE.md)
