"""Apertus client (OpenAI-compatible CSCS / Keera gateway) with a deterministic on-disk cache.

Settings come from the environment / .env. The submission names (README) take precedence:
    LLM_NAME, LLM_BASE_URL, LLM_API_KEY      (fallback: APERTUS_MODEL, APERTUS_BASE_URL, APERTUS_API_KEY)
    APERTUS_MODEL_FAST                       (small model for light tasks, default apertus-v1-5-8b)

Reasoning models (`*-thinking`, e.g. LLM_NAME=apertus-v1-5-70b-thinking) write their reasoning inline between
<|inner_prefix|> and <|inner_suffix|>; chat() caches the raw reply and returns only the text after it.

Every call runs at temperature 0 with a fixed seed, and the reply is cached under a hash of the full
request (model, messages, max_tokens). The same request therefore always returns the same text, also
across runs. GPU compute nodes have no internet: set SFS_LLM_OFFLINE=1 there, so a cache miss raises
instead of hanging. Precompute the needed calls on a login node first (e.g. `python -m sfs_rag.rewrite`).
"""
import hashlib
import json
import os
import re

from . import config


def _env(*names, default=None):
    for n in names:
        v = os.getenv(n)
        if v:
            return v
    return default


BASE_URL = _env("LLM_BASE_URL", "APERTUS_BASE_URL", default="https://gateway.keera.ch/api/v1")
API_KEY = _env("LLM_API_KEY", "APERTUS_API_KEY")
# answer model; default: the reasoning model (better answer type and language on the test sets, ~2-3x slower;
# docs/PROJECT_SUMMARY.md §9.4). Set APERTUS_MODEL=apertus-v1-5-70b for the frozen freeze-v5 behaviour.
MODEL = _env("LLM_NAME", "APERTUS_MODEL", default="apertus-v1-5-70b-thinking")
MODEL_PLAIN = MODEL.replace("-thinking", "")  # same model without reasoning: query rewrites, answer fallback
MODEL_FAST = _env("APERTUS_MODEL_FAST", default="apertus-v1-5-8b")
SEED = 42
CACHE_FILE = config.ARTIFACTS / "llm_cache.jsonl"

_cache = None
_client = None


def _load_cache():
    global _cache
    if _cache is None:
        _cache = {}
        if CACHE_FILE.exists():
            for line in open(CACHE_FILE, encoding="utf-8"):
                e = json.loads(line)
                _cache[e["key"]] = e["reply"]
    return _cache


def _key(model, messages, max_tokens):
    blob = json.dumps({"model": model, "messages": messages, "max_tokens": max_tokens, "seed": SEED},
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


_THINK_END = "<|inner_suffix|>"


def strip_reasoning(reply: str) -> str:
    """Drop a reasoning model's inline reasoning. A reply cut off inside the reasoning returns ''."""
    if _THINK_END in reply:
        return reply.split(_THINK_END)[-1].strip()
    if "<|inner_prefix|>" in reply:
        return ""
    return reply


def chat(messages, model=None, max_tokens=512):
    """Deterministic chat completion: temperature 0, fixed seed, cached. Returns the reply text
    (without the reasoning, for *-thinking models; the cache keeps the raw reply)."""
    model = model or MODEL
    cache = _load_cache()
    key = _key(model, messages, max_tokens)
    if key in cache:
        return strip_reasoning(cache[key])
    if os.getenv("SFS_LLM_OFFLINE") == "1":
        raise RuntimeError("LLM cache miss in offline mode (SFS_LLM_OFFLINE=1): precompute this call on a "
                           "node with internet access first")
    global _client
    if _client is None:
        from openai import OpenAI

        assert API_KEY, "no API key: set LLM_API_KEY (or APERTUS_API_KEY) in .env"
        _client = OpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=300)
    r = _client.chat.completions.create(model=model, messages=messages, temperature=0, top_p=1,
                                        seed=SEED, max_tokens=max_tokens)
    reply = r.choices[0].message.content or ""
    cache[key] = reply
    config.ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps({"key": key, "model": model, "reply": reply}, ensure_ascii=False) + "\n")
    return strip_reasoning(reply)
