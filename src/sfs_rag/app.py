"""Demo web app: the answer pipeline behind a small API, plus the UI page. Contract: docs/UI_HANDOFF.md.

Runs on the login node (it calls Apertus over the internet and the GPU retrieval server inside the cluster):

    sbatch jobs/serve_cineca.sbatch                       # GPU retrieval server, writes artifacts/retrieval_server.json
    unset PYTHONPATH; PYTHONPATH=src .venv/bin/python -m sfs_rag.app [--port 8800]
    # laptop:  ssh -N -L 8800:localhost:8800 <user>@login05-ext.leonardo.cineca.it   -> http://localhost:8800

Serves ui/dist (the built React UI) at / when it exists, else the basic page next to this file (ui_basic.html).
Every question and answer is appended to artifacts/ui_log.jsonl.
"""
import argparse
import json
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .answer import Assistant, language_of
from .server import INFO_FILE, RemoteRetriever

UI_DIST = config.REPO / "ui" / "dist"
BASIC_PAGE = Path(__file__).with_name("ui_basic.html")
LOG_FILE = config.ARTIFACTS / "ui_log.jsonl"

# Demo questions: training / extra-training set (never the 5 test questions) plus fixed-route cases.
EXAMPLES = [
    {"label": "DE · BS-6,1 Länge & Materialnummer",
     "question": "Bis zu welcher Länge gibt es die BS-6,1 und welche Materialnummer hat die 300 mm?"},
    {"label": "EN · isofast vs isotak vs isoweld",
     "question": "What is the difference between isofast, isotak and isoweld?"},
    {"label": "DE · Drehzahl & Gerät BS-6,1",
     "question": "Welche Drehzahl und welches Gerät empfiehlt SFS zum Setzen der BS-6,1 in Holz?"},
    {"label": "FR · Jeu d'aimants isoweld",
     "question": "Qu'est-ce que le jeu d'aimants isoweld et à quoi sert-il ?"},
    {"label": "IT · Valore di estrazione (non documentato)",
     "question": "Qual è il valore di estrazione della BS-6,1 su calcestruzzo?"},
    {"label": "DE · Preis (Webshop / Verkauf)",
     "question": "Was kostet die BS-6,1×100 pro 100 Stück?"},
    {"label": "DE · Windsoglast (nicht im Umfang)",
     "question": "Welche Windsoglast habe ich auf einem 24 m hohen Gebäude in Zone 2?"},
]


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class _State:
    """One Assistant, rebuilt when the GPU job restarts (new URL in retrieval_server.json); one question at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.assistant = None
        self.info_mtime = None

    def assistant_for_request(self) -> Assistant:
        if not INFO_FILE.exists():  # single machine with GPU + internet: retriever in-process
            if self.assistant is None:
                try:
                    self.assistant = Assistant()
                except Exception as e:
                    raise HTTPException(503, f"No retrieval: start jobs/serve_cineca.sbatch ({e}).")
            return self.assistant
        mtime = INFO_FILE.stat().st_mtime
        if self.assistant is None or mtime != self.info_mtime:
            self.assistant = Assistant(retriever=RemoteRetriever())
            self.info_mtime = mtime
        return self.assistant

    def retrieval_ok(self) -> bool:
        try:
            return bool(INFO_FILE.exists() and RemoteRetriever(timeout=5).health().get("ok"))
        except Exception:
            return False


state = _State()
app = FastAPI(title="NeonBerg SFS assistant", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.exception_handler(RequestValidationError)
def _bad_request(request, exc):  # one plain message instead of pydantic's error list (contract: detail is a string)
    return JSONResponse({"detail": "Send JSON {\"question\": \"...\"} with 1-2000 characters."}, status_code=422)


@app.get("/api/health")
def health():
    return {"ok": True, "retrieval": state.retrieval_ok()}


@app.get("/api/examples")
def examples():
    return EXAMPLES


@app.post("/api/ask")
def ask(req: Ask):
    question = req.question.strip()
    if not question:
        raise HTTPException(422, "Empty question.")
    with state.lock:
        assistant = state.assistant_for_request()
        t0 = time.time()
        try:
            out = assistant.answer(question)
        except Exception as e:  # retrieval server gone, gateway error, ...
            state.assistant = None
            raise HTTPException(502, f"Answer pipeline failed: {type(e).__name__}: {e}")
    out.pop("reasoning", None)  # internal; kept out of the UI
    entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "wall_s": round(time.time() - t0, 3), **out}
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return out


if (UI_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=UI_DIST, html=True), name="ui")
else:
    @app.get("/", include_in_schema=False)
    def basic_page():
        return FileResponse(BASIC_PAGE)


def main():
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1", help="127.0.0.1: reachable only through an SSH tunnel")
    ap.add_argument("--port", type=int, default=8800)
    args = ap.parse_args()
    language_of("Bis zu welcher Länge gibt es die BS-6,1?")  # load the language detector before the first request
    print(f"UI: {'ui/dist' if (UI_DIST / 'index.html').exists() else 'basic page'}; "
          f"http://{args.host}:{args.port}  (API docs: /api/docs)", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
