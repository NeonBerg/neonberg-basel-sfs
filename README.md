# Hack Apertus Basel — Challenge Partner: SFS

**Team NeonBerg** · SFS Product Knowledge Assistant

A sovereign, multilingual assistant that answers SFS flat-roof fastening questions from the 819 SFS documents
(DE / EN / FR / IT), cites document and page for every fact, and says clearly when something is not documented
or out of scope. Answers come from **Apertus v1.5** (70B reasoning model for answers, 8B for query rewrites); retrieval
uses open-weight models (Qwen3-Embedding-8B + BM25 + exact product-code lookup + Qwen3-Reranker-0.6B) on one GPU.
No cloud service besides the Apertus gateway. Answers are deterministic: temperature 0, fixed seed, request cache.

**Jump to:** [How to run it](#-how-to-run-it) · [Technical report](technical_report.md) ·
[Pipeline, setup and findings](docs/PIPELINE.md) · [Project summary](docs/PROJECT_SUMMARY.md) ·
[Web UI](ui/README.md) · [UI ↔ API contract](docs/UI_HANDOFF.md)

```
question ─▶ language + fixed routes (price, wind load)        login node / laptop (internet)
         ─▶ query rewrite (Apertus)                           │
         ─▶ hybrid retrieval + reranker ◀── HTTP ──▶ GPU node: sfs_rag.server (8B embedder, BM25, reranker)
         ─▶ whole pages / tables as context
         ─▶ answer (Apertus 70B) ─▶ number check against cited sources ─▶ rule-based confidence label
         ─▶ answer + sources (document, page) + confidence + response time
```

## 🚀 How to run it

Full instructions, cluster notes and measured results: [docs/PIPELINE.md](docs/PIPELINE.md) (§5 setup, §8 answer
pipeline, §10 web app). Short version, as run on Cineca Leonardo (GPU nodes have no internet, so Apertus calls run
on the login node and retrieval runs as an HTTP service in a GPU job):

```bash
# 1. Setup (login node). Python >= 3.12; installs torch, the pipeline requirements and downloads the models.
bash scripts/setup_env.sh                      # see PIPELINE.md §5 for VENV_DIR / HF_HOME / TORCH_INDEX
cp .env.example .env                           # then set LLM_API_KEY (see Environment below)
bash scripts/fetch_corpus.sh                   # team's extracted corpora -> data/ (git-ignored)

# 2. Index (GPU job): optional Docling table rebuild, then records + embeddings + retrieval eval
sbatch jobs/tables_cineca.sbatch               # optional, needs .venv-docling (requirements-docling.txt)
sbatch jobs/embed_cineca.sbatch

# 3. Serve retrieval (GPU job, 4 h); writes its URL to artifacts/retrieval_server.json
sbatch jobs/serve_cineca.sbatch

# 4a. One question (login node)
PYTHONPATH=src .venv/bin/python -m sfs_rag.answer "Bis zu welcher Länge gibt es die BS-6,1?"

# 4b. A question file -> answers + sources + response times (.xlsx and .jsonl), e.g. SFS's final set
PYTHONPATH=src .venv/bin/python -m sfs_rag.batch questions.xlsx --out artifacts/answers/final

# 4c. Web app (login node): API + the built React UI on 127.0.0.1:8800
PYTHONPATH=src .venv/bin/python -m sfs_rag.app
#     on your laptop:  ssh -N -L 8800:localhost:8800 <user>@login05-ext.leonardo.cineca.it
#     then open http://localhost:8800   (API docs: http://localhost:8800/api/docs)
```

On a single machine with both a GPU and internet, skip step 3: `sfs_rag.answer`, `sfs_rag.batch` and
`sfs_rag.app` then use the retriever in-process. On Cineca, run `unset PYTHONPATH` first if `module load python`
is active.

**Web UI.** `ui/` is a React + Vite + TypeScript + Tailwind app (single questions, question-file batches with
Excel/JSONL export, sources, confidence, stage timings). Its build in `ui/dist/` is committed because the cluster
has no Node.js; `sfs_rag.app` serves it from the same origin as the API. Development: [ui/README.md](ui/README.md).

**Evaluation.** `sfs_rag.eval_retrieval`, `sfs_rag.eval_multilingual` and `sfs_rag.eval_answers` (gold pages for
the practice questions in `eval/dev_gold.json`); results and history in [docs/PIPELINE.md](docs/PIPELINE.md) §8–9
and [docs/PROJECT_SUMMARY.md](docs/PROJECT_SUMMARY.md).

---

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
| `src/` | Your code: `src/sfs_rag/` (retrieval, answer pipeline, batch runner, web API, evaluation) |

Added by NeonBerg:

| Path | What it is |
| --- | --- |
| `ui/` | Web UI (React + Vite); `ui/dist/` is the committed build served by `sfs_rag.app` |
| `docs/` | `PIPELINE.md` (setup, results), `PROJECT_SUMMARY.md`, `UI_HANDOFF.md` (API contract), data workflow review |
| `jobs/` | Slurm jobs for Cineca Leonardo (tables, embeddings, retrieval server, evaluation) and NHR@FAU Alex |
| `scripts/` | Environment setup, dataset download, corpus fetch |
| `eval/` | Gold source pages for the practice questions |
| `requirements-pipeline.txt`, `requirements-docling.txt` | Pinned Python dependencies |

## Environment

- Include instructions for running the project in your technical report.
- Use the following environment variables:
```
LLM_NAME — name and version of the model
LLM_BASE_URL — endpoint base URL
LLM_API_KEY — your API key
```

NeonBerg: the pipeline reads these from the environment or `.env` (copy `.env.example`); they take precedence over
the older `APERTUS_*` names. Defaults: `LLM_NAME=apertus-v1-5-70b-thinking`,
`LLM_BASE_URL=https://gateway.keera.ch/api/v1`. `APERTUS_MODEL_FAST` (default `apertus-v1-5-8b`) is used for light
tasks. Never commit `.env`.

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
