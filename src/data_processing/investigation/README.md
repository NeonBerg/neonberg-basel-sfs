# SFS dataset investigation (Phase 1)

Read-only scripts that measure the SFS document collection before we design extraction.
They never modify the dataset. All results are written **outside the repository**.

## Data-handling policy

The SFS dataset is for Hack Apertus use only (see `DISCLAIMER_READ_FIRST.txt` in the download).
The scripts follow an aggregate-only policy:

| Location | Content | Who may read it |
|---|---|---|
| `<out>/private/` | per-file CSVs (paths, metadata), logs, Markdown extraction samples | data owner only |
| `<out>/public/`  | aggregate JSON (counts, distributions, pseudonymous dir labels `D01..`) | shareable |
| stdout | aggregate progress only | shareable |
| stderr | redirected (file-descriptor level) into `private/logs/` | data owner only |

Before writing a public JSON, `common.write_public_json` checks it against every file and directory
name in the dataset. If any name matches, the JSON is withheld and moved to `private/`.

## Setup

```powershell
conda activate neonberg-sfs          # Python 3.12
pip install -r src/data_processing/investigation/requirements.txt
$env:SFS_DATASET_DIR = "<path to extracted dataset root>"
$env:SFS_PRIVATE_OUT = "<private output dir OUTSIDE the repo>"
```

## Run (in order; each pass reads `private/` outputs of the previous ones)

```powershell
python -I src/data_processing/investigation/pass1_inventory.py                 # inventory, signatures, SHA-256, duplicates
python -I src/data_processing/investigation/pass2_pdf.py --workers 3           # every PDF page (pypdfium2) + pdfplumber sample
python -I src/data_processing/investigation/pass3_other.py --workers 3         # images, xlsx, docx, pptx, txt/srt
python -I src/data_processing/investigation/pass4_benchmark.py --per-stratum 12 # stratified extraction benchmark
```

`--dataset` / `--out` override the environment variables. Use `pass2_pdf.py --limit 20` for a smoke test.
Use 2–4 workers on a 16 GB laptop.

## What is measured where

| Pass | Corpus-wide | Sample-based |
|---|---|---|
| 1 | file count/size/depth, magic-byte format, SHA-256 duplicates, integrity markers, language tokens in names | — |
| 2 | pages, text chars, garbled ratio, image/path objects, image coverage, page class, page labels, printed numbers, language, ID-like tokens | ruled tables, multi-column, heading signals (≤ N evenly spaced pages/doc) |
| 3 | image dimensions/EXIF/decode, dHash near-duplicates, image↔PDF evidence signals, spreadsheet/Word/PowerPoint/transcript structure | — |
| 4 | Office → Markdown conversion time | pypdfium2 vs pdfplumber agreement, table extraction, render cost per stratum |

Known heuristic limits (also recorded in each public JSON): table detection uses ruling lines,
so it misses borderless tables and can count boxed layouts as tables. langdetect is unreliable
on short or technical text. The multi-column signal can fire on tables. The visual image type
is a coarse colour heuristic, not a classifier.
