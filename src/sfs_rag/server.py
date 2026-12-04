"""Retrieval as a small HTTP service, for clusters where GPU nodes have no internet (Cineca Leonardo).

The GPU job runs the retriever (8B embedder, BM25, exact lookup, optional reranker) behind HTTP; the answer
pipeline runs where the Apertus gateway is reachable (login node, laptop) and calls it with RemoteRetriever.
On a single machine with both a GPU and internet, use Retriever directly and skip this.

    python -m sfs_rag.server [--port 8765]          # in a GPU job; writes artifacts/retrieval_server.json
    RemoteRetriever().search("question", k=8)       # anywhere that can reach the GPU node

API: POST /search {"query": str, "k": int, "rewrites": dict|null, "rerank": bool} -> {"hits": [...]}
     GET  /health -> {"ok": true, "records": n}
"""
import argparse
import json
import socket
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config

INFO_FILE = config.ARTIFACTS / "retrieval_server.json"


def serve(port: int):
    from .retrieve import Retriever

    R = Retriever()
    R.search("warm-up BS-6,1 Materialnummer", k=1)  # first CUDA call is slow (~14 s): do it before serving
    lock = threading.Lock()  # one GPU, one query at a time: keeps results and latency predictable

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self._send(200, {"ok": True, "records": len(R.recs)})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/search":
                return self._send(404, {"error": "not found"})
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                t = time.time()
                with lock:
                    hits = R.search(req["query"], k=int(req.get("k", 8)), rewrites=req.get("rewrites"),
                                    rerank=bool(req.get("rerank", False)))
                self._send(200, {"hits": hits, "seconds": round(time.time() - t, 3)})
            except Exception as e:  # report, keep serving
                self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def log_message(self, fmt, *args):
            print(f"[{time.strftime('%H:%M:%S')}] {self.address_string()} {fmt % args}", flush=True)

    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    host = socket.gethostname()
    json.dump({"url": f"http://{host}:{port}", "started": time.strftime("%Y-%m-%d %H:%M:%S")}, open(INFO_FILE, "w"))
    print(f"retrieval server ready at http://{host}:{port} ({len(R.recs)} records)", flush=True)
    httpd.serve_forever()


class RemoteRetriever:
    """Same search() interface as Retriever, served by `python -m sfs_rag.server` on a GPU node."""

    def __init__(self, url: str | None = None, timeout: float = 120):
        self.url = (url or json.load(open(INFO_FILE))["url"]).rstrip("/")
        self.timeout = timeout

    def health(self):
        with urllib.request.urlopen(self.url + "/health", timeout=10) as r:
            return json.loads(r.read())

    def search(self, query, k=10, rewrites=None, rerank=False):
        body = json.dumps({"query": query, "k": k, "rewrites": rewrites, "rerank": rerank}).encode("utf-8")
        req = urllib.request.Request(self.url + "/search", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            out = json.loads(r.read())
        if "error" in out:
            raise RuntimeError(out["error"])
        return out["hits"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    serve(ap.parse_args().port)


if __name__ == "__main__":
    main()
