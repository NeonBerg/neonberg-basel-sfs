"""Paths and settings, overridable through .env / environment variables."""
import os
from pathlib import Path

from dotenv import load_dotenv

REPO = Path(__file__).resolve().parents[2]
load_dotenv(REPO / ".env")

def _path(env, default):
    p = Path(os.getenv(env, default))
    return p if p.is_absolute() else REPO / p


DATA = _path("SFS_CORPUS_DIR", "data")
SID_CORPUS = DATA / "sfs-corpus"
KUSHAL_CHUNKS = sorted((DATA / "kushal" / "verified-corpus").glob("chunks.part-*.jsonl"))
ARTIFACTS = _path("SFS_ARTIFACTS", "artifacts")
RECORDS = ARTIFACTS / "records.jsonl"
EMBEDDINGS = ARTIFACTS / "embeddings.npy"
EMBED_META = ARTIFACTS / "embeddings.meta.json"

os.environ.setdefault("HF_HOME", str(REPO / ".hf_cache"))
EMBED_MODEL = os.getenv("SFS_EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")
RERANK_MODEL = os.getenv("SFS_RERANK_MODEL", "Qwen/Qwen3-Reranker-0.6B")

# Languages the assistant answers in; chunks in other languages (DoP translations, manuals) are dropped.
KEEP_LANGUAGES = {"EN", "DE", "FR", "IT", "UNKNOWN"}
