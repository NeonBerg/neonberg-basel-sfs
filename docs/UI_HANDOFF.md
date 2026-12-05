# NeonBerg SFS assistant: demo UI brief

The assistant answers SFS flat-roof product questions in DE, EN, FR and IT and cites its sources. The backend
already works. This brief covers the web UI for the hackathon demo and video (Hack Apertus Basel, submission
Sat 5 Dec, 14:30).

## 1. The setup and why

The backend runs on the Cineca Leonardo cluster. Its login nodes **have no Node.js**, so you build the
frontend on your laptop and commit the **built static files**. On the cluster, a small Python server serves
those files and the API from one port. We open it in a browser through an SSH tunnel.

```
 Browser (laptop) ──ssh tunnel──▶ login node: FastAPI on 127.0.0.1:8800
                                     ├─ GET  /          → ui/dist (your build)
                                     ├─ POST /api/ask   → answer pipeline ──▶ Apertus LLM (internet)
                                     └─ GET  /api/...                    └─▶ retrieval server (GPU node)
```

## 2. Tech stack

| Part | Choice |
|---|---|
| Frontend | **React + Vite + TypeScript + Tailwind CSS** (shadcn/ui optional) |
| Backend (we build it) | Python 3.12 + FastAPI + uvicorn |
| Hosting | FastAPI serves `ui/dist/` at `/` and the API under `/api/*`. The page and the API share an origin, so there is no CORS. |

## 3. Repo layout

Repo: https://github.com/NeonBerg/neonberg-basel-sfs, branch `feature/pipeline`.

```
neonberg-basel-sfs/
  src/sfs_rag/app.py       ← backend (we write it)
  ui/                      ← YOUR Vite + React project
    package.json
    vite.config.ts
    src/...
    mock/ask.json          ← 8 REAL responses (list), one per answer type and language, for offline development
    dist/                  ← build output, COMMITTED (the cluster cannot build it)
```

## 4. Rules (or it won't work on the cluster)

1. **Use relative API paths only:** `fetch("/api/ask")`. Never use `http://localhost:...` or another host.
2. **Set `base: "./"`** in `vite.config.ts`.
3. **Load nothing from a CDN at runtime.** Bundle fonts and icons, because the demo must not depend on outside
   services.
4. **Commit `ui/dist/`** after `npm run build`, and remove `dist` from `ui/.gitignore` if Vite added it.
5. **Keep the UI inside `ui/`.** Don't touch `src/`. Ask us if you need an API change.

Suggested `vite.config.ts`:

```ts
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "./",
  server: {
    // live backend: open the SSH tunnel first (see section 7)
    proxy: { "/api": "http://localhost:8800" },
  },
});
```

Without the tunnel, use mock data, for example with a `VITE_MOCK=1` switch that reads `mock/ask.json`
instead of calling `/api/ask`.

## 5. API contract

### `POST /api/ask`

Request:

```json
{ "question": "Was sind die Unterschiede zwischen isofast, isotak und isoweld?" }
```

Response (an illustrative example, shortened; the field names and types are exact):

```json
{
  "question": "Was sind die Unterschiede zwischen isofast, isotak und isoweld?",
  "language": "DE",
  "type": "answer",
  "confidence": "high",
  "body": "isofast® ist ein vollmetallisches System … [3, 5, 7].\n\nisotak® … [3, 6, 8].\n\nisoweld® … [3, 4, 6, 8].",
  "answer": "<body>\n\nQuellen: SFS Flachdach-Katalog 2025 | DE, p. 23; …\n\nKI Konfidenz: Hoch",
  "sources": [
    { "citation": "SFS Flachdach-Katalog 2025 | DE, p. 23", "file": "FR Infos/…/Flachdach-Katalog_2025_DE.pdf", "page": 23 },
    { "citation": "SFS Catalogue Etanchéité 2025 | FR, p. 53", "file": "…", "page": 53 }
  ],
  "unsupported_numbers": [],
  "retrieved": ["SFS Flachdach-Katalog 2025 | DE, p. 23", "…"],
  "timings_s": { "rewrite": 0.6, "retrieve": 0.9, "generate": 3.4, "total": 5.1 },
  "model": "…",
  "prompt_version": "…"
}
```

| Field | Meaning | Show it? |
|---|---|---|
| `body` | Answer text alone, without the sources and confidence lines | **Yes, main content** |
| `answer` | Full text as SFS expects it, with sources and the confidence line | Use for a "copy answer" button |
| `language` | `DE`, `EN`, `FR` or `IT` (the answer is in the question's language) | Small tag |
| `type` | `answer`, `clarify`, `not_documented` or `out_of_scope` | **Yes, each needs its own look** (see below) |
| `confidence` | `high`, `medium` or `low` | **Yes, as a badge** |
| `sources` | Cited documents with page numbers | **Yes, as a list or cards** |
| `unsupported_numbers` | Numbers in the answer that no cited source contains | If not empty, show a small warning |
| `retrieved` | All pages the search found | Optional, in a collapsible "searched pages" section |
| `timings_s.total` | Response time in seconds | Yes, small text ("5.1 s") |
| `model`, `prompt_version` | Debug information | No, or in a footer |

Bracket markers such as `[3, 5]` in `body` are citation markers. For now, render them as they are or as small
superscripts. They are **not** indexes into `sources`.

What each `type` means (judges score these cases as well):

| `type` | Meaning | Suggested look |
|---|---|---|
| `answer` | Normal answer | Default |
| `clarify` | The bot asks a question back, for example "which product?" | Question style; keep the input focused for the reply |
| `not_documented` | The documents don't contain it, or it's a price (referred to the web shop or sales) | Neutral notice: "Not in the SFS documents" |
| `out_of_scope` | Not an SFS product question, or wind-load calculations | Info notice |

Labels for each language (the backend already puts these in `answer`):

| | Sources | Confidence | high / medium / low |
|---|---|---|---|
| DE | Quellen | KI Konfidenz | Hoch / Mittel / Niedrig |
| EN | Sources | AI confidence | High / Medium / Low |
| FR | Sources | Confiance IA | Élevée / Moyenne / Faible |
| IT | Fonti | Confidenza IA | Alta / Media / Bassa |

Errors: a non-200 status with `{ "detail": "message" }` (always a string): 422 bad input, 502 pipeline failure,
503 retrieval server not running. Show a friendly error and keep the question text.

### `GET /api/health`

```json
{ "ok": true, "retrieval": true }
```

`retrieval: false` means the GPU search server is down. Show a small status dot, such as "Backend ready".

### `GET /api/examples`

```json
[
  { "label": "DE · BS-6,1 Länge & Materialnummer", "question": "Bis zu welcher Länge gibt es die BS-6,1 und welche Materialnummer hat die 300 mm?" },
  { "label": "FR · Jeu d'aimants isoweld", "question": "Qu'est-ce que le jeu d'aimants isoweld et à quoi sert-il ?" }
]
```

Seven examples today; the questions in `mock/ask.json` are the same ones (plus one `clarify` case).

Show these as clickable chips that fill in and send the question. They also drive the demo video.

## 6. What the UI needs (in priority order)

1. A question input with send on Enter and a clear loading state. Answers take **2 to 17 s**, so use a
   spinner or skeleton and possibly step text: "Searching documents…" then "Writing answer…".
2. The answer card: `body` (keep line breaks), a confidence badge, a language tag and the response time.
3. The sources list: document name and page for each source.
4. Example question chips from `/api/examples`.
5. A distinct look for `no_answer`, `clarify`, `not_documented` and `out_of_scope`.
6. Show the `language` tag as given (`DE`, `EN`, `FR`, `IT`).
7. Nice to have: chat-style history of the session, a copy button, a collapsible "searched pages" section,
   and a health dot.
8. No login or settings. It is a single page.

Design: clean and professional, suitable for a construction-products company. Light theme, with SFS-style
red (#E30613) as a sparing accent. It must look good at 1920×1080 (screen recording) and on a laptop.

## 7. Working against the real backend (optional)

The backend only runs while we have the cluster job up, so tell us when you need it. Then:

```bash
ssh -N -L 8800:localhost:8800 <cineca-user>@login05-ext.leonardo.cineca.it
```

Run `npm run dev`, and Vite forwards `/api` to the tunnel. This needs a Cineca account; if you don't have one,
use the mock data.

Interactive API docs: http://localhost:8800/api/docs. A plain reference page (no build) is served at `/` until
`ui/dist/` exists: `src/sfs_rag/ui_basic.html`.

## 8. Handing it back

```bash
cd ui && npm run build
git add ui/ && git commit -m "Demo UI" && git push
```

On the cluster we run `git pull` and restart the app, and your UI is live at http://localhost:8800.
