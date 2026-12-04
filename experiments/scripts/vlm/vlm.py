"""Qwen2.5-VL-7B-Instruct (Q4_K_M, llama.cpp llama-server, local GPU) transcription test. Private outputs only.
All model output is provenance=generated, verification_status=unverified.
  python -I vlm.py serve           # start server (background)
  python -I vlm.py run 1           # review page numbers (priority list) ...
  python -I vlm.py native 6        # n born-digital table pages with exact native reference
  python -I vlm.py report
"""
import base64
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DS, NUMRE, OUT, metrics, render  # noqa: E402

TOOLS = Path(os.environ["SFS_TOOLS_DIR"])                     # llama.cpp build + GGUF weights (outside the repo)
SERVER = TOOLS / "llama.cpp-b12464" / "llama-server.exe"
MODEL = TOOLS / "models/qwen2.5-vl-7b/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf"
MMPROJ = TOOLS / "models/qwen2.5-vl-7b/mmproj-Qwen2.5-VL-7B-Instruct-f16.gguf"
URL = "http://127.0.0.1:8088"
STORE = OUT / "vlm_outputs.json"
RULES = ("Copy every visible word, number, unit, sign (+, -, ±) and decimal separator exactly as printed (keep a decimal comma "
         "as a comma). Do not translate, correct, compute, infer, summarise or add anything that is not printed. "
         "Write [illegible] for text you cannot read with certainty.")
P_TABLE = ("Transcribe this technical table exactly as a Markdown table. " + RULES + " Keep the row and column structure; "
           "if a header cell spans several columns, repeat its text in each spanned column. A cell that only contains a "
           "symbol: write the symbol (●, ○, ×, ✓, –) or [mark] if unclear. Leave empty cells empty. After the table, copy any "
           "footnotes printed directly below it verbatim. Output nothing else.")
P_PAGE = ("Transcribe all text on this technical document page exactly, in reading order. " + RULES + " Render tables as "
          "Markdown tables (symbols as ●, ○, ×, ✓ or [mark]). For drawings, list only printed labels and dimensions, one per "
          "line, exactly as printed. Do not describe pictures. Output only the transcription.")


def serve():
    log = open(OUT / "llama_server.log", "w", encoding="utf-8")
    p = subprocess.Popen([str(SERVER), "-m", str(MODEL), "--mmproj", str(MMPROJ), "-ngl", "99", "-c", "16384",
                          "--host", "127.0.0.1", "--port", "8088", "--temp", "0", "-np", "1"], stdout=log, stderr=subprocess.STDOUT)
    for _ in range(240):
        try:
            if json.load(urllib.request.urlopen(URL + "/health", timeout=2)).get("status") == "ok":
                print("server ready pid", p.pid)
                return
        except Exception:
            time.sleep(1)
        if p.poll() is not None:
            print("server exited", p.returncode)
            return
    print("server not ready after 240 s")


def ask(img, prompt, max_side=1800, max_tokens=4096):
    if max(img.size) > max_side:
        f = max_side / max(img.size)
        img = img.resize((int(img.width * f), int(img.height * f)))
    b = io.BytesIO()
    img.convert("RGB").save(b, "PNG")
    body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {
        "url": "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()}}, {"type": "text", "text": prompt}]}],
            "temperature": 0, "max_tokens": max_tokens, "seed": 0}
    t = time.perf_counter()
    r = json.load(urllib.request.urlopen(urllib.request.Request(URL + "/v1/chat/completions", json.dumps(body).encode(),
                                                                {"Content-Type": "application/json"}), timeout=1800))
    return r["choices"][0]["message"]["content"], round(time.perf_counter() - t, 1), r.get("usage", {}), r["choices"][0].get("finish_reason")


def load_store():
    return json.load(open(STORE, encoding="utf-8")) if STORE.exists() else {}


def run_pages(nums):
    import pdfplumber
    B = json.load(open(OUT / "bench_outputs.json", encoding="utf-8"))
    R = json.load(open(OUT / "region_outputs.json", encoding="utf-8"))
    by_no = {r["review_no"]: r for r in R.values()}
    S = load_store()
    for no in nums:
        r = by_no[no]
        t = B["sample"][no - 1]
        path, page = DS / t["file_path"], t["page"]
        parts, meta = [], []
        if r["method"] == "vector_table_cells":
            img, _ = render(path, page, dpi=300, gray=False)
            sc = 300 / 72
            with pdfplumber.open(str(path)) as pdf:
                tabs = [tb for tb in pdf.pages[page - 1].find_tables() if len(tb.cells) >= 4]
            tabs = [tb for tb in tabs if len(tb.cells) >= 60 or sum(1 for rr in tb.extract() for v in rr if v and str(v).strip()) >= 0.2 * len(tb.cells)]
            for k, (tb, info) in enumerate(zip(tabs, r["tables"]), 1):
                crop = img.crop(tuple(int(v * sc) for v in tb.bbox)).rotate(info["rotation"], expand=True)
                txt, sec, usage, fin = ask(crop, P_TABLE)
                parts.append(f"<!-- table {k} | rotation {info['rotation']} -->\n{txt}")
                meta.append({"part": f"table {k}", "seconds": sec, "usage": usage, "finish": fin, "image": crop.size})
        else:
            img, _ = render(path, page, dpi=300, gray=False)
            img = img.rotate(-r.get("page_rotation", 0), expand=True)
            txt, sec, usage, fin = ask(img, P_PAGE)
            parts.append(txt)
            meta.append({"part": "page", "seconds": sec, "usage": usage, "finish": fin, "image": img.size})
        S[t["key"]] = {"review_no": no, "text": "\n\n".join(parts), "meta": meta, "model": MODEL.name,
                       "provenance": "generated", "verification_status": "unverified",
                       "source": {"file_path": t["file_path"], "page": page}}
        json.dump(S, open(STORE, "w", encoding="utf-8"), ensure_ascii=False)
        print(no, "seconds", sum(m["seconds"] for m in meta), "finish", [m["finish"] for m in meta],
              "tokens", [m["usage"].get("prompt_tokens") for m in meta], [m["usage"].get("completion_tokens") for m in meta])


def run_native(n):
    B = json.load(open(OUT / "bench_outputs.json", encoding="utf-8"))
    res = {(x["key"], x["config"]): x for x in B["results"]}
    S = load_store()
    pages = [t for t in B["ref_pages"] if t["has_table"]][:n]
    for t in pages:
        img, _ = render(DS / t["file_path"], t["page"], dpi=300, gray=False)
        txt, sec, usage, fin = ask(img, P_PAGE)
        S["native:" + t["key"]] = {"text": txt, "seconds": sec, "finish": fin, "provenance": "generated", "verification_status": "unverified"}
        json.dump(S, open(STORE, "w", encoding="utf-8"), ensure_ascii=False)
        ref = B["native_refs"][t["key"]]
        md_free = re.sub(r"\|", " ", re.sub(r"^\s*\|?\s*-{3,}.*$", "", txt, flags=re.M))
        mv, mt = metrics(ref, md_free), metrics(ref, res[(t["key"], "C9_best_4lang_400dpi")]["text_raw"])
        print("native page", t["category"], f"{sec}s", "| VLM word R/P %.3f/%.3f num R/P %s/%s" % (mv["word_recall"], mv["word_precision"], mv["num_exact_recall"], mv["num_exact_precision"]),
              "| C9 word R/P %.3f/%.3f num R/P %s/%s" % (mt["word_recall"], mt["word_precision"], mt["num_exact_recall"], mt["num_exact_precision"]))


def report():
    B = json.load(open(OUT / "bench_outputs.json", encoding="utf-8"))
    R = json.load(open(OUT / "region_outputs.json", encoding="utf-8"))
    res = {(x["key"], x["config"]): x["text_raw"] for x in B["results"]}
    S = load_store()
    tot = {"vlm_numbers": 0, "supported_any": 0, "in_region": 0, "in_c9": 0, "in_sid": 0, "vlm_only": 0,
           "tess_numbers": 0, "tess_numbers_in_vlm": 0, "illegible": 0, "vlm_marks": 0, "ink_marks": 0}
    rows = []
    for key, v in S.items():
        if key.startswith("native:"):
            continue
        nums = lambda s: re.findall(r"(?<![\w.,])" + NUMRE.pattern + r"(?![\w])", s or "")
        vn = nums(v["text"])
        reg, c9, sid = R[key]["text"], res[(key, "C9_best_4lang_400dpi")], B["sid_ocr"].get(key, "")
        pools = {"region": set(nums(reg)), "c9": set(nums(c9)), "sid": set(nums(sid))}
        tn = set(nums(reg)) | set(nums(c9))
        sup = [x for x in vn if any(x in p for p in pools.values())]
        only = [x for x in vn if not any(x in p for p in pools.values())]
        tot["vlm_numbers"] += len(vn)
        tot["supported_any"] += len(sup)
        tot["in_region"] += sum(x in pools["region"] for x in vn)
        tot["in_c9"] += sum(x in pools["c9"] for x in vn)
        tot["in_sid"] += sum(x in pools["sid"] for x in vn)
        tot["vlm_only"] += len(only)
        tot["tess_numbers"] += len(tn)
        tot["tess_numbers_in_vlm"] += len(tn & set(vn))
        tot["illegible"] += v["text"].count("[illegible]")
        tot["vlm_marks"] += len(re.findall(r"●|○|×|✓|\[mark\]", v["text"]))
        tot["ink_marks"] += R[key]["text"].count("[mark]")
        rows.append({"review_no": v["review_no"], "vlm_numbers": len(vn), "supported": len(sup), "vlm_only": len(only),
                     "vlm_only_values": " ".join(only[:40]), "tess_numbers": len(tn), "tess_in_vlm": len(tn & set(vn)),
                     "seconds": sum(m["seconds"] for m in v["meta"])})
    import csv
    if rows:
        with open(OUT / "vlm_number_support.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: r["review_no"]))
    print(json.dumps(tot))
    for r in sorted(rows, key=lambda r: r["review_no"]):
        print({k: v for k, v in r.items() if k != "vlm_only_values"})


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "serve":
        serve()
    elif cmd == "run":
        run_pages([int(x) for x in sys.argv[2:]])
    elif cmd == "native":
        run_native(int(sys.argv[2]))
    else:
        report()
