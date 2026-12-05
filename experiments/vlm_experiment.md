# Local vision-language model: Qwen2.5-VL-7B-Instruct (stopped)

**Goal:** test whether a local vision-language model transcribes rotated combination tables better than
region-based Tesseract with pixel-ink marks. The organisers confirmed that a pretrained model may be used locally
for data preparation. There was no fine-tuning and no API call, and every output was labelled generated and
unverified.

**Stop condition, agreed in advance:** test one complex rotated combination table first, and stop if the model
cannot run reliably or does not extract better.

## Setup

| Item | Value |
|---|---|
| Runtime | llama.cpp b12464, CUDA 13 build (native support for Blackwell GPUs), `llama-server` on localhost |
| Model | Qwen2.5-VL-7B-Instruct Q4_K_M GGUF + f16 vision projector (ggml-org conversion); SHA-256 of both files checked against the published hashes |
| Settings | all layers on GPU, 16k context, temperature 0, fixed seed |
| VRAM | 7.4–7.7 GB of 8.2 GB |
| Speed | about 90 s for a whole table, about 70 s per strip of rows |

Download notes: the vision projector download stalled twice. It was resumed with `curl -C -` and connection and
speed timeouts, without re-downloading the main weights.

## Result on the test page (rotated combination table, 17 rows × 49 columns)

| Test | Outcome |
|---|---|
| Small table on the same page | Transcribed normally |
| Large table, whole | Header row correct: 48 numbers, all also found by Tesseract. Then the output degenerated into one 1,928-cell filler row until the output limit. |
| Large table in strips (header + 4 data rows) | All 3 strips hit the output limit; only 3 usable data rows, 2 with the wrong column count |
| Symbol marks (the product relationships) | Model: 0. Pixel-ink detection: 158 on the page, 42 in the compared rows. Mark agreement (Jaccard): 0.0 |
| Numbers not supported by any independent source | 2 of 54, possible hallucinations |

## Decision

The stop condition was met, so the other 13 priority pages were not processed. The model files stay installed
for possible later use, and no further inference was run during the hackathon. For dense combination tables,
region-based Tesseract with pixel-ink marks remains the better method. The model was not tested on scans or
drawings without a dense grid.

Scripts: `scripts/vlm/`. They reference the runtime and weights only through environment variables; no weights
are in the repository.
