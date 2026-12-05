# Hack Apertus Basel — Challenge Partner: SFS

`team name`

Template repository for [Hack Apertus](https://hackapertus.ch/) submissions.
Every project keeps the same layout, so organizers and judges find the same
things in the same place.

Submissions must use the v1.5 Apertus model family.
The submission must comply with the [HackApertus T&C](https://hackapertus.ch/terms-and-conditions) and the [model and challenge requirements](https://hackapertus.notion.site/basel-challenges-model-requirements)

## 🎯 The Challenge

SFS Product Knowledge Assistant -
Trusted answers from technical product documentation

## 🔧 Resources & Tools

Check our resources & tools page for detailed information:
[Resources & Tools](https://hackapertus.notion.site/basel-resources-tools)

| Models           | URL                                      |
|------------------|------------------------------------------|
| Apertus v1.5 8B  | [huggingface.co/swiss-ai/Apertus-v1.5-8B](https://huggingface.co/swiss-ai/Apertus-v1.5-8B)  |
| Apertus v1.5 70B | [huggingface.co/swiss-ai/Apertus-v1.5-70B](https://huggingface.co/swiss-ai/Apertus-v1.5-70B) |

## 📂 SFS Dataset

Download: **https://we.tl/t-kNrVE1Boqb4Vxx0g** (zip, 1.05 GB, 819 files; link valid until 10 Dec 2026)

- PDF, Word, Excel and PowerPoint documents in their original format; training videos are provided as transcripts (.txt/.srt).
- Personal and commercial data are blacked out in the documents.
- Read `DISCLAIMER_READ_FIRST.txt` in the zip before use: Hack Apertus use only, no other use without written approval of SFS Group Schweiz AG.
- **Do not commit the documents, extracted text or embeddings to your repository.** Link to this download instead.

### Build and query the private SQLite corpus

From the repository root, with the original dataset directory alongside the repository, use Python 3.11+ with SQLite FTS5:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r src/corpus_requirements.txt
.venv/bin/python src/sfs_corpus.py build \
  --source ../SFS_HackApertus_Basel_2026 --out ../sfs-private/sfs-corpus.sqlite
.venv/bin/python src/sfs_corpus.py stats ../sfs-private/sfs-corpus.sqlite
.venv/bin/python src/sfs_corpus.py search ../sfs-private/sfs-corpus.sqlite 'Knauf Aquapanel sleeve minimum distance'
.venv/bin/python src/sfs_corpus.py lookup ../sfs-private/sfs-corpus.sqlite 'BS-6.1x300'
```

The database contains the original file inventory in `documents`, citable text and table rows in `cited_evidence`, parsed product-range rows in `product_variants`, explicit material labels from product sheets in `product_materials`, and the isoweld workbook's tests in `pull_through_tests`. Search returns ranked JSON with the source path and locator for each hit. Lookup accepts a material number, variant code, or family code. For analysis, query the database using SQLite or open it in a SQLite viewer. For example, this query finds A4 stainless steel products and gives their sources:

```sql
SELECT m.family, m.source_label, e.source, e.locator
FROM product_materials m
JOIN cited_evidence e ON e.id = m.evidence_id
WHERE m.material_group = 'stainless steel' AND m.grade = 'A4'
ORDER BY m.family;
```

This query counts workbook entries by membrane type and thickness:

```sql
SELECT membrane_type, thickness_mm, COUNT(*) AS records
FROM pull_through_tests
GROUP BY membrane_type, thickness_mm
ORDER BY membrane_type, thickness_mm;
```

To use the corpus in Apertus, import `open_corpus`, `search`, and `lookup` from `src/sfs_corpus.py`. Pass retrieved excerpts and their source locators to the model. Ask it to answer in the question's language, cite the evidence for each technical claim, and say when the evidence is insufficient or project details are missing. Keep practice questions and answers out of the search index and use them to measure retrieval and answer quality.

Search uses local keyword ranking. The typed variants cover tables matching the product-range parser. PDF text and the original source are available for other product tables. The build logs unextractable PDF pages in `extraction_issues` and inventories photos for later review. PDF citations use the physical page position, counting from 1. Formulas in the pull-through workbook are represented by their cached results, with the original worksheet and cell range available for verification.

The SQLite file contains extracted SFS content. Keep it in the private data folder alongside the source directory and follow the dataset's terms for use and retention.

### Use the Markdown and JSONL dataset in a pipeline

This branch contains the [approved Markdown and JSONL snapshot](sfs-corpus/INDEX.md). It includes one Markdown card per source file, grouped by category. To follow links to original files locally, place the authorized `SFS_HackApertus_Basel_2026` dataset directory next to the repository. The build commands below produce a separate local export.

The [corpus validation summary](docs/corpus-validation-summary.json) records coverage and validation totals for the prepared dataset.

| File | How to use it |
| --- | --- |
| `manifest.json` | Schema version, category counts, and extraction coverage |
| `documents.jsonl` | One row per source, including category, original folders, SHA-256, extractive excerpts, and canonical ID for duplicate files |
| `chunks.jsonl` | Embedding input. Use `text` and keep `id`, `document_id`, `source_path`, `locator`, and `category` in your index. Start with records whose `review_required` is false. |
| `products.jsonl`, `images.jsonl` | Join by product and document IDs. Filename matches indicate related media, and the original image files stay in the source directory. |
| `variants.jsonl`, `materials.jsonl`, `pull_through_tests.jsonl` | Typed facts for filtering and exact lookup. Each record links back to a citable chunk. |
| `tables.jsonl` | Worksheet cells with cached values, formulas and merge ranges. PDF grid records include a page, cell boxes in PDF points and a review flag. PDF grid blanks may belong to merged cells. |
| `ocr.jsonl`, `review.jsonl` | OCR lines with confidence and normalized coordinates, and an inventory of sources that need visual review |

For retrieval, embed the JSONL chunks once. Use Markdown to browse and inspect the sources. Keep the original language and preserve units and locator fields. Use the typed records for dimensions, material numbers, and test values. For sources marked for review, check the visual source before relying on numbers, symbols, or row and column associations.

With the SQLite corpus already built, regenerate the export to a new directory from the repository root:

```sh
.venv/bin/python src/corpus_tables.py \
  --database ../sfs-private/sfs-corpus.sqlite --source ../SFS_HackApertus_Basel_2026 \
  > ../sfs-private/tables-stage.jsonl
# Optional local OCR on macOS. Omit --ocr if Apple Vision is unavailable.
swiftc -o /tmp/sfs-ocr-pages src/ocr_pages.swift
.venv/bin/python src/corpus_ocr.py \
  --database ../sfs-private/sfs-corpus.sqlite --source ../SFS_HackApertus_Basel_2026 \
  --engine /tmp/sfs-ocr-pages > ../sfs-private/ocr-stage.jsonl
.venv/bin/python src/corpus_export.py \
  --database ../sfs-private/sfs-corpus.sqlite --source ../SFS_HackApertus_Basel_2026 \
  --tables ../sfs-private/tables-stage.jsonl --ocr ../sfs-private/ocr-stage.jsonl \
  --out ../sfs-private/pipeline-new
.venv/bin/python src/corpus_validate.py \
  --export ../sfs-private/pipeline-new --source ../SFS_HackApertus_Basel_2026
```

### Practice set: training and test questions with golden answers

15 real questions in DE, EN, FR and IT, each with a golden answer, must-have facts, must-not-say facts and the source document + page. They include "not in the documents", out-of-scope and clarifying-question cases.

- `practice_set/SFS_training_set_10.xlsx` (+ `.jsonl`): 10 questions to build and tune your assistant
- `practice_set/SFS_test_set_5.xlsx` (+ `.jsonl`): 5 questions to test it; do not tune on them
- `practice_set/SFS_extra_training_set_10.xlsx` (+ `.jsonl`): 10 more real questions with answers reviewed as correct by SFS experts (no must-have facts or page references)

### Final assessment

SFS keeps a separate final question set that is not shared. At the end of the hackathon, when your bot is ready, you receive the final questions without answers. Run them through your bot and hand the answers (with sources and response time) back to the SFS mentor, who scores them for the final presentation.

## The structure

Keep the files and directories as shown below — don't rename or move them.

| Path | What it is |
| --- | --- |
| `README.md` | The submission requirements |
| `technical_report.md` | The deeper write-up: architecture, evaluation, limitations |
| `challenge_description.md` | Complete Challenge description incl. deliverables 
| `LICENSE` | Apache-2.0 |
| `src/` | Your code |

## Environment

- Include instructions for running the project in your technical report.
- Use the following environment variables:
```
LLM_NAME — name and version of the model
LLM_BASE_URL — endpoint base URL
LLM_API_KEY — your API key
```

## 📦 Submission Requirements & Deliverables

The submission must:
1. follow the template repo and include all prerequisite files and definitions
2. run end-to-end when judges try to run it

### Git repo (URL)
- Create your repo from this template (**Use this template**).
- Keep the layout as it is: don't rename or move its files.
- Set the repo to PUBLIC (Settings --> Collaborators --> Manage Visibility)
- Submit the URL of YOUR Git repo.

### Technical Report (pdf)
- Update [technical_report.md](technical_report.md) in this repository with all the details for your submission.
- Upload a pdf of your technical report to the root of the repo, named as `TeamName_Report.pdf`.
- Format: pdf, max. 6 pages w/o references
- Submit the pdf of the technical report.

### Demo video (URL)
- Max. 2 min demo video of your prototype
- Add the link to the **Demo** field at the top of [technical_report.md](technical_report.md)
- Submit the URL of the video.

### Pitch deck (pdf)
- Max. 10 slides

## Getting started

1. Click **Use this template** to create your own repository.

## License

All Hack Apertus projects are open-sourced. Please check our Terms & Conditions for specific licensing details (6. What you build is open source): https://hackapertus.ch/terms-and-conditions

## Support

### FAQ
💡 https://hackapertus.ch/faq

### Contact

💬 In case you have questions, join the conversation on Discord. Alternatively, send an email to “hello@hackapertus.ch”.
