"""Hybrid retrieval: dense (Qwen3-Embedding, GPU) + BM25 + exact product/material-number lookup, fused with RRF."""
import json
import re
from collections import defaultdict

import numpy as np
import torch

from . import config
from .textutil import MATNO_RE, norm_code

QUERY_INSTRUCTION = (
    "Instruct: Given a question about SFS flat-roof fastening products (fasteners, sleeves, stress plates, "
    "tools), retrieve the document passage that answers it\nQuery: "
)
_TOKEN_RE = re.compile(r"[a-z0-9äöüßàâçéèêëîïôûùœ]+(?:[./\-x][a-z0-9]+)*")


def tokenize(text: str) -> list[str]:
    """Lowercase tokens; keeps product codes whole ('bs-6.1x300') and also emits their parts."""
    t = text.lower().replace("×", "x")
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)
    toks = []
    for m in _TOKEN_RE.findall(t):
        toks.append(m)
        if any(c in m for c in "./-x") and len(m) > 3:
            toks.extend(p for p in re.split(r"[./\-]", m) if p)
            base = re.sub(r"x\d+$", "", m)  # 'bs-6.1x300' -> also 'bs-6.1'
            if base != m:
                toks.append(base)
    return toks


class Retriever:
    def __init__(self, device=None, load_dense=True):
        import bm25s

        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.recs = [json.loads(l) for l in open(config.RECORDS, encoding="utf-8")]
        if load_dense:
            meta = json.load(open(config.EMBED_META))
            assert meta["ids"] == [r["id"] for r in self.recs], "records changed: re-run sfs_rag.embed"
        self.bm25 = bm25s.BM25()
        self.bm25.index([tokenize(r["embed_text"]) for r in self.recs], show_progress=False)
        self.by_matno = defaultdict(list)
        self.by_product = defaultdict(list)
        for i, r in enumerate(self.recs):
            for m in r["material_numbers"]:
                self.by_matno[m].append(i)
            for p in r["products"]:
                self.by_product[p].append(i)
        self.known_products = sorted(self.by_product, key=len, reverse=True)
        self.model = None
        if load_dense:
            from .embed import load_model

            self.model = load_model(self.device)
            self.emb = torch.from_numpy(np.load(config.EMBEDDINGS)).to(self.device,
                                                                         dtype=torch.float16 if self.device == "cuda" else torch.float32)

    # ---- individual retrievers ----
    def dense(self, query, k=100):
        q = self.model.encode([query], prompt=QUERY_INSTRUCTION, normalize_embeddings=True, convert_to_tensor=True)
        scores = (self.emb @ q.to(self.emb.dtype).T).squeeze(1).float()
        top = torch.topk(scores, k)
        return top.indices.tolist(), top.values.tolist()

    def sparse(self, query, k=100):
        docs, scores = self.bm25.retrieve([tokenize(query)], k=k, show_progress=False)
        return docs[0].tolist(), scores[0].tolist()

    def products_in(self, query):
        nq = norm_code(query)
        found = []
        for p in self.known_products:
            if p in nq and not any(p in f for f in found):
                found.append(p)
        return found

    def exact(self, query, k=50):
        """Records containing a material number from the query, then records tagged with a queried product."""
        hits = []
        for m in MATNO_RE.findall(query):
            hits += self.by_matno.get(m, [])
        for p in self.products_in(query):
            hits += self.by_product.get(p, [])[: k * 4]
        seen, out = set(), []
        for i in hits:
            if i not in seen:
                seen.add(i)
                out.append(i)
        # prefer structured product rows and product sheets among exact hits
        out.sort(key=lambda i: (self.recs[i]["kind"] != "product_variant",
                                self.recs[i]["category"] not in ("product_sheets", "catalogues")))
        return out[:k]

    # ---- fusion ----
    def search(self, query, k=10, rrf_k=60, weights=(1.0, 1.0, 0.7), return_parts=False):
        parts = {}
        lists = []
        if self.model is not None:
            d, _ = self.dense(query)
            parts["dense"] = d
            lists.append((d, weights[0]))
        s, _ = self.sparse(query)
        parts["bm25"] = s
        lists.append((s, weights[1]))
        e = self.exact(query)
        parts["exact"] = e
        lists.append((e, weights[2]))
        fused = defaultdict(float)
        for lst, w in lists:
            for rank, i in enumerate(lst):
                fused[i] += w / (rrf_k + rank + 1)
        for i in fused:
            r = self.recs[i]
            if r["trust"] == "ocr":
                fused[i] *= 0.8
            if r["superseded"]:
                fused[i] *= 0.7
        ranked = sorted(fused, key=fused.get, reverse=True)[:k]
        hits = [dict(self.recs[i], score=fused[i]) for i in ranked]
        return (hits, parts) if return_parts else hits
