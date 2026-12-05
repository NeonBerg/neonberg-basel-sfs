# OCR experiments

All OCR output is published as `ocr: true` with `verification_status: unverified`, and it should stay out of
default retrieval. No OCR result in this folder has been verified against a manual ground truth.

## 1. OCR recovery (commit `3e5ad5a`)

- **Engine:** Tesseract 5.4.0 (UB Mannheim build, Apache-2.0), fast models, 300 dpi, page segmentation mode 3.
- **Scope:** pages without a usable text layer: scans, sparse-text pages whose content is vector outlines, and
  garbled or image-backed pages.
- **Output:** 836 pages, 840 OCR chunks. Failed pages went from 229 to 103.
- **Nitish's filter:** keeps 715 of the 840 chunks, after removing junk (> 40% non-word tokens or < 50
  characters) and other languages.

## 2. Accuracy study (30-page sample, no full rerun)

**Vector-text pages.** We rendered native-text pages and used their text layer as an exact reference:

| Existing OCR | Result |
|---|---|
| Word recall / precision | 0.82 / 0.78 |
| Numbers exactly right, including separators and signs (recall / precision) | 0.88 / 0.84 |
| Character error rate | median 0.20, mean 0.33 (inflated by reading order in tables) |

**Scanned pages.** There is no exact reference. On 9 scans that Sid's pipeline also processed with Apple
Vision, our OCR shares only 39% of words and 63% of numbers with it. Two engines disagreeing this much
indicates poor accuracy on scans, but Apple Vision is not ground truth.

**Problems found:**
- **Language bug:** 728 pages were processed with a duplicated language list (for example `eng+eng+deu`), so
  French or Italian was often missing.
- **Rotation:** orientation detection finds 11 sideways pages. Rotating them raised confidence from about 50 to
  about 80.
- **Empty output:** 184 pages produced no usable text.

**Configurations compared:**

| Configuration | Vector pages: word / number recall | Scans: agreement with Apple Vision (words / numbers) |
|---|---|---|
| Existing (fast, 300 dpi, mode 3) | 0.82 / 0.88 | 0.39 / 0.63 |
| Best models, 4 languages, 400 dpi, mode 3, rotation fix | 0.82 / 0.89 | 0.42 / 0.78 |
| Same with mode 11 (sparse text) | 0.82 / 0.85, worse reading order | 0.60 / 0.94 |
| Mode 6 / mode 4, binarisation, preserved spaces | no gain or worse | – |

Confidence scores did not track accuracy. Conclusion: choose the configuration by page type, not one setting
for everything. None was applied to the corpus, because the manual references needed to confirm it were not
completed.

## 3. Region-based extraction of rotated and combination tables

- **Grid recovery:** pdfplumber recovers the ruled cell grid from vector lines even when the text layer is
  garbled.
- **Rotation:** each table is rotated to the orientation with the best measured OCR quality; 270° beat the
  alternatives by about 2× on the sample.
- **OCR pass:** one Tesseract pass (best models, 4 languages, 400 dpi, mode 6), with every word assigned to its
  cell, so rows and columns stay intact.
- **Symbol cells:** cells holding a symbol rather than text are found by pixel ink (> 4% dark pixels inside the
  cell) and written as `[mark]`. On the densest sample page this raised the share of cells with content from
  26% to 56% (158 marks); whole-page OCR had lost the table structure entirely.
- **Scans and drawings:** row-preserving OCR with column gaps marked ` | `.

**On the development-question pages** (16 candidate pages: 21 tables, 304 ink marks):
- **Missing facts:** it recovers 0 of the 16 facts missing from the expected pages, and 2 of the 3 facts that
  exist only in unverified text.
- **Ink detection:** it finds 15 marked cells that are empty in the corpus tables, on 4 pages. These are product
  relationships the corpus lacks; they went into the manual validation pack.

## 4. Limitations and open items

- **No ground truth:** the manual reference texts and facts for the 30-page and 14-page review sets were not
  completed, so no OCR accuracy figure here is final.
- **Not fixed:** the language-list bug and the rotation fix are not applied to the published OCR, because there
  has been no rerun.
- **Skip rule:** a first skip rule for covers and photos (fewer than 25 words, or fewer than 80 at low
  confidence) would skip 227 of 1,020 OCR pages but wrongly skips one priority page. It is not used.
- **No effect on development retrieval:** OCR does not change development-set retrieval at all (E3 = E2 in
  [corpus_comparison.md](corpus_comparison.md)).

Scripts: `scripts/ocr_region/` (shared helpers and the region-based prototype). They read the dataset and write
outputs only through environment variables, never into the repository.
