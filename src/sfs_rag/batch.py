"""Batch runner: answer a list of questions and write answers + sources + response times.

For SFS's final question set (handed out without answers at the end of the hackathon).

    python -m sfs_rag.batch questions.xlsx            # .xlsx (column 'Question', optional 'ID'), .jsonl or .txt
    python -m sfs_rag.batch questions.xlsx --out artifacts/answers/final

Writes <out>.jsonl (full records incl. retrieved passages and timings) and <out>.xlsx (one row per question:
ID, Question, Answer, Sources, Confidence, Type, Response time). Response time is measured per question,
wall clock, from question in to answer out. Answers are cached: a rerun of the same questions returns the
same answers instantly, so measure response times on the first run.
"""
import argparse
import json
import time
from pathlib import Path

from . import config
from .answer import Assistant


def read_questions(path: Path) -> list[tuple[str, str]]:
    if path.suffix.lower() == ".xlsx":
        import openpyxl

        ws = openpyxl.load_workbook(path, read_only=True).active
        rows = list(ws.iter_rows(values_only=True))
        head = [str(c or "").strip().lower() for c in rows[0]]
        qcol = next(i for i, h in enumerate(head) if h in ("question", "questions", "frage", "fragen"))
        icol = head.index("id") if "id" in head else None
        out = []
        for n, r in enumerate(rows[1:], 1):
            if r[qcol] and str(r[qcol]).strip():
                out.append((str(r[icol]) if icol is not None and r[icol] else f"Q{n:03d}", str(r[qcol]).strip()))
        return out
    if path.suffix.lower() == ".jsonl":
        out = []
        for n, line in enumerate(open(path, encoding="utf-8"), 1):
            if line.strip():
                r = json.loads(line)
                out.append((str(r.get("ID") or r.get("id") or f"Q{n:03d}"), r.get("Question") or r["question"]))
        return out
    return [(f"Q{n:03d}", l.strip()) for n, l in enumerate(open(path, encoding="utf-8"), 1) if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("questions", type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=True,
                    help="rerank retrieval candidates with the cross-encoder (default on; --no-rerank to skip)")
    args = ap.parse_args()
    out = args.out or config.ARTIFACTS / "answers" / f"{args.questions.stem}-{time.strftime('%Y%m%d-%H%M%S')}"
    out.parent.mkdir(parents=True, exist_ok=True)

    qs = read_questions(args.questions)
    A = Assistant(rerank=args.rerank)
    results = []
    with open(out.with_suffix(".jsonl"), "w", encoding="utf-8") as f:
        for qid, q in qs:
            started = time.strftime("%Y-%m-%dT%H:%M:%S")
            t = time.time()
            try:
                a = A.answer(q)
            except Exception as e:  # keep going; the row shows the error
                a = {"question": q, "answer": f"ERROR: {type(e).__name__}: {e}", "type": "error", "sources": [],
                     "confidence": "", "timings_s": {}}
            a.update(id=qid, started=started, response_time_s=round(time.time() - t, 2))
            results.append(a)
            f.write(json.dumps(a, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{qid}  {a['response_time_s']:6.2f}s  {a['type']:14} {a['confidence']:6}  {q[:70]}", flush=True)

    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Answers"
    ws.append(["ID", "Question", "Answer", "Sources", "Confidence", "Type", "Response time (s)", "Started"])
    for a in results:
        ws.append([a["id"], a["question"], a["answer"], "\n".join(s["citation"] for s in a["sources"]),
                   a["confidence"], a["type"], a["response_time_s"], a["started"]])
    wb.save(out.with_suffix(".xlsx"))
    times = sorted(a["response_time_s"] for a in results)
    print(f"\n{len(results)} questions | response time p50={times[len(times)//2]:.1f}s "
          f"p95={times[min(len(times)-1, int(len(times)*0.95))]:.1f}s max={times[-1]:.1f}s")
    print("wrote", out.with_suffix(".jsonl"), "and", out.with_suffix(".xlsx"))


if __name__ == "__main__":
    main()
