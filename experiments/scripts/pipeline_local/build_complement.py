"""Baseline (Sid + Kushal OCR, pinned, unchanged) + complementary records from our corpus (E2 records, Nitish schema).

  python build_complement.py --mode e5|e6|e5e6 --out <dir> [--report-only]

E5: + our 4 manually validated fact chunks (development-question-guided manual corrections; disclosed).
E6: + our verified native records that carry evidence ABSENT from the baseline, selected by general criteria only:
    - same PDF page in the baseline has no records (page gap), or the doc is missing from the baseline (doc gap), or
    - novelty: >= 50% of the record's numbers (min 3) or >= 50% of its words (min 20 tokens) do not occur in any baseline
      record of the same doc+page.
    Excluded: product_variant (ours are imported from Sid -> already in the baseline), validated_fact (E5), office
    records (page None; Sid covers office files at finer granularity), exact text duplicates of baseline records.
Citations: when the doc exists in the baseline, title/category/citation are taken from the baseline records of that doc
(one citation convention per document); embed_text is rebuilt the same way as Nitish's make_record.
Conflicts (E5/E6): numbers of an added record vs numbers of baseline records on the same page -> counts only; baseline
records are never removed (they cannot be shown wrong without manual review).
Seeds <out>/embeddings.npy + meta with the baseline vectors and the E2 vectors of added records whose embed_text is
unchanged, so sfs_rag.embed only embeds what is new. Counts only on the console."""
import argparse
import collections
import hashlib
import json
import os
import re
from pathlib import Path

import numpy as np

A = Path(os.environ["SFS_LOCAL_ARTIFACTS"]) / "qwen3-emb-0.6b"            # local artifact root (outside the repo)
BASE, OURS = A / "pinned-full", A / "ours-e2"
NUM = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
WORD = re.compile(r"[a-zäöüßàâçéèêëîïôûùœ]{3,}")


def nums(s):
    return {x.replace(",", ".") for x in NUM.findall(s or "")}


def words(s):
    return set(WORD.findall((s or "").lower()))


def tkey(text):
    return hashlib.sha1(re.sub(r"\s+", " ", text).strip().lower().encode()).hexdigest()


def load(d):
    return [json.loads(l) for l in open(d / "records.jsonl", encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["e5", "e6", "e5e6"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    base, ours = load(BASE), load(OURS)
    st = collections.Counter()
    page_n, page_w, base_docs, doc_meta = collections.defaultdict(set), collections.defaultdict(set), set(), {}
    for r in base:
        base_docs.add(r["doc_id"])
        doc_meta.setdefault(r["doc_id"], (r["title"], r["category"], r["version"]))
        if r["page"] is not None:
            page_n[(r["doc_id"], r["page"])] |= nums(r["text"])
            page_w[(r["doc_id"], r["page"])] |= words(r["text"])
    base_hash = {r.get("text_hash") or tkey(r["text"]) for r in base}

    added = []
    for r in ours:
        kind = r["kind"]
        want_vf = a.mode in ("e5", "e5e6") and kind == "validated_fact"
        want_native = a.mode in ("e6", "e5e6") and kind in ("text", "table")
        if not (want_vf or want_native):
            continue
        tag = "vf" if want_vf else "native"
        st[f"{tag}_considered"] += 1
        if tkey(r["text"]) in base_hash:
            st[f"{tag}_skip_exact_duplicate_of_baseline"] += 1
            continue
        key = (r["doc_id"], r["page"])
        if want_native:
            if r["page"] is None:
                st["native_skip_office"] += 1
                continue
            n, w = nums(r["text"]), words(r["text"])
            if r["doc_id"] not in base_docs:
                reason = "doc_gap"
            elif key not in page_n:
                reason = "page_gap"
            elif len(n) >= 3 and len(n - page_n[key]) / len(n) >= 0.5:
                reason = "novel_numbers"
            elif len(w) >= 20 and len(w - page_w[key]) / len(w) >= 0.5:
                reason = "novel_words"
            else:
                st["native_skip_already_covered"] += 1
                continue
            st[f"native_{reason}"] += 1
            st[f"native_{reason}_{kind}"] += 1
            st[f"native_cat_{r['category']}"] += 1
        # conflicts: numbers on the same page present in one source but not the other (counts only)
        if key in page_n:
            n = nums(r["text"])
            st[f"{tag}_numbers_total"] += len(n)
            st[f"{tag}_numbers_not_in_baseline_page"] += len(n - page_n[key])
            st[f"{tag}_records_on_page_with_baseline_records"] += 1
        r = dict(r)
        if r["doc_id"] in doc_meta:                                    # one citation convention per document
            title, cat, ver = doc_meta[r["doc_id"]]
            where = f"p. {r['page']}" if r["page"] else r["locator"]
            changed = title != r["title"]
            r.update(title=title, category=cat, citation=f"{title}, {where}", embed_text=f"{title} | {where}\n{r['text']}")
            st[f"{tag}_title_harmonised_changed_embed_text"] += changed
        r["complement_source"] = "ours@8af5279"
        r["complement_reason"] = tag if want_vf else reason
        added.append(r)
    st["added_total"] = len(added)
    st["records_out"] = len(base) + len(added)

    # embedding cost: reuse baseline vectors + E2 vectors where (id, embed_text hash) is unchanged
    h = lambda s: hashlib.sha1(s.encode("utf-8")).hexdigest()
    cache_ids, cache_h, vecs = [], [], []
    for d in (BASE, OURS):
        meta = json.load(open(d / "embeddings.meta.json"))
        E = np.load(d / "embeddings.npy")
        cache_ids += meta["ids"]
        cache_h += meta["hashes"]
        vecs.append(E)
    cached = set(zip(cache_ids, cache_h))
    need = [r for r in added if (r["id"], h(r["embed_text"])) not in cached]
    st["added_reusing_e2_vectors"] = len(added) - len(need)
    st["added_needing_new_embedding"] = len(need)
    print(json.dumps(dict(sorted(st.items())), indent=1))
    if a.report_only:
        return
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    recs = sorted(base + added, key=lambda r: r["id"])
    with open(out / "records.jsonl", "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    E = np.concatenate(vecs)
    json.dump({"model": json.load(open(BASE / "embeddings.meta.json"))["model"], "dim": int(E.shape[1]),
               "ids": cache_ids, "hashes": cache_h}, open(out / "embeddings.meta.json", "w"))
    np.save(out / "embeddings.npy", E)                                 # seed cache; sfs_rag.embed rewrites it in record order


if __name__ == "__main__":
    main()
