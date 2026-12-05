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
PAGES = ARTIFACTS / "pages.jsonl"           # full page text in reading order, for the answer context
TABLES = ARTIFACTS / "tables.jsonl"         # PDF tables rebuilt by Docling (sfs_rag.tables)
TABLE_TEXT = ARTIFACTS / "table_text.jsonl"  # full text per table, for the answer context
RAW_DATASET = _path("SFS_RAW_DIR", "../sfs_dataset/extracted/SFS_HackApertus_Basel_2026")  # original files
DOCLING_MODELS = _path("DOCLING_MODELS", ".hf_cache/../docling_models")
EMBEDDINGS = ARTIFACTS / "embeddings.npy"
EMBED_META = ARTIFACTS / "embeddings.meta.json"

os.environ.setdefault("HF_HOME", str(REPO / ".hf_cache"))
# lingua (language detection) runs on a Rust thread pool sized to all cores; on a shared 128-core login node
# that made each detection take 0.3-6.5 s instead of ~1 ms. One thread gives the same languages.
os.environ.setdefault("RAYON_NUM_THREADS", "1")
EMBED_MODEL = os.getenv("SFS_EMBED_MODEL", "Qwen/Qwen3-Embedding-8B")
RERANK_MODEL = os.getenv("SFS_RERANK_MODEL", "Qwen/Qwen3-Reranker-0.6B")

# Languages the assistant answers in; chunks in other languages (DoP translations, manuals) are dropped.
KEEP_LANGUAGES = {"EN", "DE", "FR", "IT", "UNKNOWN"}
