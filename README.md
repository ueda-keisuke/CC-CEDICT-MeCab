# CC-CEDICT-MeCab

A MeCab dictionary for Mandarin Chinese segmentation, pinyin, English
definitions and conversion between traditional and simplified characters.

The bundled [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict)
snapshot published by MDBG on 2026-12-20 contains 125,603 entries.
The generated dictionary contains 203,749 rows. Both the source data and
the converted dictionary are licensed under [CC BY-SA 4.0](LICENSE).

## Regenerate or update

Run either command from the repository root with Python 3. No third-party
Python packages are required.

```sh
# Rebuild cedict.csv offline from the bundled cedict_ts.u8
python3 cedict_to_csv.py

# Download the latest MDBG v1 export and regenerate both files
python3 cedict_to_csv.py --update
```

The converter checks the entry format and the count in the source header
before replacing either file. Run `python3 -m unittest` to check the converter
and verify that the CSV matches the bundled source. Rebuild the MeCab
binaries after each update.

## Build and use

With MeCab installed, run the following from the repository root.
If `mecab-dict-index` is outside your PATH, use its full path, e.g.
`"$(brew --prefix mecab)/libexec/mecab/mecab-dict-index"` on Homebrew.

```sh
mecab-dict-index -d . -o . -f utf-8 -t utf-8
```

Only MeCab and the compiled dictionary with `dicrc` are needed at runtime.

```text
$ echo '武汉市' | mecab -d .
武汉	,,,,Wu3 han4,武漢,武汉,see 武漢市|武汉市[Wu3 han4 Shi4]/
市	,,,,shi4,市,市,market/city/municipality (administrative unit)/(literary) to trade; to buy and sell goods/
EOS

$ echo '武汉市解除离汉离鄂通道管控措施' | mecab -d . -Otraditional
武漢 市 解除 離 漢 離 鄂 通道 管控 措施

$ echo '近期自煮防疫已成了最新飲食觀' | mecab -d . -Osimplified
近期 自 煮 防疫 已 成了 最新 饮食 观
```

## Candidates and costs

Each source entry produces one row per distinct spelling. Entries sharing
a spelling remain separate. Run `echo '行' | mecab -d . -a` to see all three
readings (`hang2`, `heng2`, `xing2`).

The 12 CSV fields are surface, left ID, right ID, cost, four POS placeholders,
pinyin, traditional spelling, simplified spelling and English definition.
Use a CSV parser for the file. The default MeCab display uses unescaped
commas, including commas within definitions.

The default dictionary favors [short lexical units](pos/SHORT.md).
It prefers 北京 / 大学 and 研究 / 生命, while retaining 研究生 on its own
and protecting marked idioms such as 守株待兔. All original entries,
including long candidates, are still accessible with `mecab -a`.
Run `python3 cedict_to_csv.py --legacy-costs` to restore the old
length-only costs. Rebuild the binaries after changing the CSV.

Earlier entries sharing a spelling receive a one-point penalty to
retain the previous converter's preference for the last entry.
All connection costs are zero and POS fields are unset in the base CSV.
Readings and character conversions can therefore be incorrect in context.

## Experimental lexical annotation

The [Mandarin POS design](pos/README.md) and [local Qwen4 pilot](pos/results/README.md)
are documented in Japanese. The recommended [prompt](pos/by_part.md) uses
one source entry per request and requires a decision for each numbered gloss.
See the [tag inventory](pos/inventory.json) for the English definitions.
Re-score the saved answers without a model or network connection.

```sh
python3 -m pos.pilot score pos/results/single.jsonl --by-part
```

The pilot uses provisional labels and leaves the distributed CSV unchanged.
