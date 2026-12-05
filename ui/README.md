# NeonBerg SFS assistant: web UI

React 19 + Vite + TypeScript + Tailwind CSS 4 + shadcn/ui. A static frontend for the FastAPI backend in
`src/` (owned by the pipeline team). Only this folder belongs to the UI.

## Commands (Node 20+)

```bash
cd ui
npm ci                 # install exactly what package-lock.json pins
npm run dev:mock       # http://localhost:5173, synthetic fixtures, no backend (amber "MOCK MODE" banner)
npm run dev            # http://localhost:5173, /api proxied to http://localhost:8800 (live backend)
npm test               # unit tests: contract parser, live client, mock fixtures (use this, not bare `npx vitest`:
                       #   it fixes a Windows lowercase-drive-letter cwd that breaks Vitest)
npm run smoke -- http://localhost:8800              # contract smoke test against a running backend
npm run build          # typecheck + production build into dist/ + bundle check
```

`VITE_MOCK=1 npm run dev` is equivalent to `npm run dev:mock`.

## Deployment

`dist/` is committed because Leonardo has no Node.js. FastAPI serves it as static files from the same origin
as the API, for example:

```python
app.mount("/", StaticFiles(directory="ui/dist", html=True), name="ui")   # after the /api routes
```

- Asset paths are relative (`base: "./"`); API calls go to `/api/...` on the same origin; no CDN; the Inter
  font is bundled.
- The production build always uses the live API. Mock code is only bundled when built with `VITE_MOCK=1`, and
  `npm run build` fails if mock fixtures, external URLs, dev-proxy targets or secret markers appear in `dist/`
  (`scripts/check-bundle.mjs`).

## Features

- **Single question:** the composer sends `POST /api/ask` (Enter sends, Shift+Enter adds a line, Esc stops
  waiting). The answer card shows `body` (Markdown, line breaks kept), a type-specific notice, confidence,
  language, `timings_s.total`, the sources, a collapsible list of searched pages (`retrieved`) and a copy
  button for the full `answer`.
- **Batch questions** (sidebar, or the paperclip / "Multiple questions" buttons in the composer): paste one
  question per line, or upload a question file:
  - `.xlsx`: active sheet, header row 1, a `Question` column (also Questions/Frage/Fragen) and an optional `ID`
  - `.jsonl`: one object per line with `Question`/`question` and optional `ID`/`id`
  - `.txt`: one question per line

  Missing IDs become `Q001`, `Q002`, … numbered by row/line, as `src/sfs_rag/batch.py` does. Uploading only
  previews the questions; **Start processing** sends them **one at a time** through `POST /api/ask` (there is
  no batch endpoint), keeps failed questions as `ERROR: …` rows and can stop after the current question.
  Single questions are blocked while a batch runs, so the retrieval server never gets two requests at once.
- **Exports** (built in the browser, same format as `batch.py`): Excel sheet `Answers` with ID, Question, Answer
  (full `answer` text), Sources (one citation per line), Confidence, Type, Response time (s), Started; and
  JSONL with the full API record plus `id`, `started`, `response_time_s`. Response time is measured in the
  browser, from request to response.

## API contract (see `src/api/types.ts`)

`POST /api/ask {question}` and `GET /api/health` are used; errors are non-200 with `detail`. `GET /api/examples`
is supported by the client but not shown (the example section was removed on request).
Citation markers like `[3, 5]` in the answer are shown as written; they are not indexes into `sources`.

## Mock mode

Fixtures in `mock/fixtures.ts` are invented (QX-/ZR- products, 99xxxxx numbers, `synthetic/...` files). Free
text gets a generic answer; tags trigger states:
`#error` (500), `#invalid` (422), `#network`, `#slow` (12 s), `#clarify`, `#price`, `#scope`, `#none`, `#low`,
`#table`. Health can be forced with `?mock_health=degraded|down|error`. Mock mode always labels itself
("MOCK MODE" banner, "Mock environment · backend not connected") and never claims a real backend. The
production build never falls back to mock data: without a backend it shows "Backend unreachable" and real
request errors.

## shadcn/ui

`npx shadcn@latest add <component>` works, but the CLI currently writes `import { cn } from "cn"` and installs
an unrelated `cn` package: change the import to `@/lib/utils` and run `npm uninstall cn`.
