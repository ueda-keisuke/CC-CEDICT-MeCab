# CC-CEDICT-MeCab 1.0.0

[繁體中文](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/blob/v1.0.0/README.md#hant) · [简体中文](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/blob/v1.0.0/README.md#hans) · [日本語](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/blob/v1.0.0/README.md#ja) · [English](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/blob/v1.0.0/README.md#en)

| Download | MiB | 內容 · 内容 · 用途 · Contents |
|---|---:|---|
| [**UTF-8**](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/cc-cedict-mecab-1.0.0-utf8.zip) | 17.62 | 已編譯詞典 · 已编译词典 · すぐ使える辞書 · Ready for MeCab 0.996 |
| [Source](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/cc-cedict-mecab-1.0.0-source.zip) | 58.76 | 詞典原始檔 · 词典源文件 · 辞書ソース · CSV, definitions and learned costs |
| [Annotations](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/cc-cedict-mecab-1.0.0-annotations.zip) | 20.98 | 研究用自動標註 · 研究用自动标注 · 研究用の自動注釈 · Experimental JSONL |
| [SHA256SUMS](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/download/v1.0.0/SHA256SUMS) | | SHA-256 · 3 ZIPs |

```sh
unzip -q cc-cedict-mecab-1.0.0-utf8.zip
dic=./cc-cedict-mecab-1.0.0-utf8
echo '我在北京大學學習中文。' | mecab -r /dev/null -d "$dic" -Owakati
# 我 在 北京 大學 學習 中文 。
echo '他們只好抱團取暖。' | mecab -r /dev/null -d "$dic" -Osimplified
# 他们 只好 抱团取暖 。
```

- **繁體中文** · 首次編號發行。採用短單位斷詞，保留成語與同形異讀。解壓縮 UTF-8 版即可搭配 MeCab 離線使用。研究用的中文釋義、例句與詞義關係尚未逐條校訂。
- **简体中文** · 首个带版本号的发行版。优先按短单位分词，保留成语和同形异读。解压 UTF-8 版即可配合 MeCab 离线使用。研究用的中文释义、例句和词义关系尚未逐条校对。
- **日本語** · 初のバージョン付き配布です。短単位を優先し、成語と異読を保持します。UTF-8 版は展開して MeCab とオフラインで使えます。研究用の語釈・用例・類義語は全件を人手で校閲していません。
- **English** · First numbered release. The dictionary favors short tokens while retaining idioms and alternative readings. Unzip the UTF-8 dictionary to use it offline with MeCab. The research annotations include machine-generated explanations, examples and word relations that may be inaccurate.

## Data and evaluation

[CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) · 2026-12-21 · 125,610 entries · 122,663 with POS candidates · 232,166 MeCab rows

[Qwen4](https://huggingface.co/Qwen/Qwen4-35B-A3B) processed each entry with both spellings. The dictionary includes costs learned from corpus annotations and 1,660 boundary examples. The model is only used during preparation. 2,947 entries retain their original spellings, pinyin and English definitions without a POS tag.

| [Test](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/blob/v1.0.0/corpus/EVALUATION.md) | 2020 | 1.0.0 |
|---|---:|---:|
| GSD 繁 · segmentation F1 | 77.85% | **84.43%** |
| GSDSimp 简 · segmentation F1 | 77.98% | **84.58%** |
| PUD · segmentation F1 | 81.44% | **85.31%** |
| CPP · polyphone accuracy with tone | 77.97% | **96.62%** |

The scores reflect all changes since 2020. On PUD, recall for words missing from all three dictionaries in the comparison remains 24.99%, the same as the short-unit baseline. GSD and GSDSimp use parallel sentences.

Tested on macOS arm64 with MeCab 0.996, `mecab-python3` 1.0.12 and `fugashi` 1.5.2. The compiled data uses little-endian format 102. For other builds, compile the source ZIP using `mecab-dict-index`. Each archive includes a `VERSION`, a manifest, usage notes and attribution.

[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) · © CC-CEDICT contributors, published by MDBG · [Credits and corpus sources](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/blob/v1.0.0/corpus/README.md)
