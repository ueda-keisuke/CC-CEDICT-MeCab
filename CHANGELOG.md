# CC-CEDICT-MeCab releases

[GitHub Releases](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases) · [Install](README.md#install) · [Rebuild](#rebuild)

## [1.0.0](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/releases/tag/v1.0.0) · 2026-12-22 UTC

[Release notes](releases/v1.0.0/README.md) · [SHA-256](releases/v1.0.0/SHA256SUMS) · [Evaluation](corpus/EVALUATION.md)

- First numbered release. The [2020 dictionary](https://github.com/ueda-keisuke/CC-CEDICT-MeCab/tree/61e2794c475313adf241b739fcde8acb4520c1ea) had no version tag.
- Updated the [CC-CEDICT source](https://www.mdbg.net/chinese/dictionary?page=cc-cedict) to 2026-12-21 04:22:23 UTC.
  The dictionary keeps distinct readings and both writing systems. CSV fields preserve commas and quotes.
- Added POS and form candidates, short-unit segmentation, learned word and connection costs, and contextual reading preferences.
  This version has 125,610 source entries, 232,166 dictionary rows and 2,947 entries with no POS assignment.
- Packaged the compiled MeCab data, rebuildable dictionary sources and experimental lexical annotations separately.
  Each ZIP has a versioned directory, `VERSION`, `manifest.json`, checksums for its payload, licensing and usage notes.

## Versioning

The [VERSION](VERSION) file identifies the dictionary. Git tags use `vMAJOR.MINOR.PATCH`.
The date identifies the upstream dictionary snapshot. MeCab's `-D` reports the format of the
binary dictionary (102 in this release). Neither identifies the learned word or connection costs.

We use [semantic versioning](https://semver.org/) for the interface described in the [README](README.md#examples).
The public interface covers the eight MeCab feature fields, their order and the documented output modes.
Token boundaries, first-choice readings, tags for individual words, internal IDs and costs can change.
Pin the version to reproduce analyses. The experimental JSONL schema can change between releases.

| Change | Increment |
|---|---|
| Remove a public output mode or incompatibly change the feature layout | Major |
| Update the upstream snapshot, retrain broadly or add compatible functionality | Minor |
| Correct individual entries or fix compatible packaging and implementation errors | Patch |

<a id="rebuild"></a>
## Rebuild the three assets offline

Use the release tag, Python 3.10+ and a little-endian build of MeCab 0.996 with `mecab-dict-index` on `PATH`.
No model, training corpus, Git history or credentials are required. The output directory must be new.

```sh
python3 -m unittest
v=$(cat VERSION)
python3 -m corpus.release "work/dist/v$v"
(cd "work/dist/v$v" && shasum -a 256 -c SHA256SUMS)
cmp "work/dist/v$v/SHA256SUMS" "releases/v$v/SHA256SUMS"
```

We built 1.0.0 on macOS arm64 using CPython 3.15.3 and zlib 1.2.12.
The packaging tool checks the evaluated [source ZIP](pos/results/qwen4.zip), rebuilds the binary files,
tests the decoder and restores all entries and review flags. It writes only the listed assets.
Compression and compiler versions may affect bytes on another system. To compare the uncompressed
payload, use `files` in each manifest. `input_archive_sha256` identifies the source ZIP in Git.
`SHA256SUMS` covers the downloadable ZIPs.

We tested the compiled package with the MeCab CLI, [mecab-python3](https://pypi.org/project/mecab-python3/) 1.0.12 and
[fugashi](https://pypi.org/project/fugashi/) 1.5.2 on macOS arm64. All three produced the same surfaces and raw
features for 250,044 tokens in 11,348 inputs from the [evaluation](corpus/EVALUATION.md).
This checks agreement between clients. See the evaluation for accuracy.

For a new version, update `VERSION` and the four-language instructions, build into a fresh directory
and save its checksums with the release notes in `releases/vMAJOR.MINOR.PATCH/`.
Use an annotated tag for the tested commit. Upload the three ZIPs and checksums to a draft,
verify the downloads, then publish. Corrections go into another version.
