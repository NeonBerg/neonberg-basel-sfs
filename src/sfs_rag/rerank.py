"""Cross-encoder reranking with Qwen3-Reranker (reads question and passage together)."""
import torch

from . import config

INSTRUCTION = ("Given a question about SFS flat-roof fastening products (fasteners, sleeves, stress plates, "
               "tools), judge whether the document passage contains the answer")


class Reranker:
    def __init__(self, device=None):
        from sentence_transformers import CrossEncoder

        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
        self.model = CrossEncoder(config.RERANK_MODEL, device=self.device, model_kwargs={"dtype": dtype})

    def score(self, query: str, passages: list[str], batch_size: int = 16) -> list[float]:
        """Relevance logits (higher = more relevant), one per passage, in input order."""
        if not passages:
            return []
        s = self.model.predict([(query, p) for p in passages], prompt=INSTRUCTION, batch_size=batch_size,
                               convert_to_numpy=True, show_progress_bar=False)
        return [float(x) for x in s]
