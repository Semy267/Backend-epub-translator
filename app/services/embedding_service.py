import math
import hashlib
from typing import Sequence
from app.core.config import settings


def cosine_similarity(vec1: Sequence[float], vec2: Sequence[float]) -> float:
    """
    Computes the cosine similarity between two float vectors.
    Returns a score between -1.0 and 1.0 (typically 0.0 to 1.0 for normalized embeddings).
    """
    if not vec1 or not vec2:
        return 0.0

    length = min(len(vec1), len(vec2))
    dot_product = sum(vec1[i] * vec2[i] for i in range(length))
    norm_a = math.sqrt(sum(x * x for x in vec1[:length]))
    norm_b = math.sqrt(sum(y * y for y in vec2[:length]))

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    similarity = dot_product / (norm_a * norm_b)
    return max(-1.0, min(1.0, similarity))


def deterministic_hash_embedding(text: str, dim: int = 1536) -> list[float]:
    """
    High-quality deterministic feature hashing embedding for offline/test environments.
    Produces a unit-normalized vector preserving word frequency similarity.
    """
    if not text or not text.strip():
        return [0.0] * dim

    words = text.lower().strip().split()
    vector = [0.0] * dim

    for idx, word in enumerate(words):
        # Derive primary bucket and sign from SHA-256
        h = int(hashlib.sha256(word.encode("utf-8")).hexdigest(), 16)
        bucket = h % dim
        sign = 1.0 if ((h >> 16) % 2 == 0) else -1.0
        # Positional decaying weight
        vector[bucket] += sign * (1.0 + 1.0 / (idx + 1))

        # Word bigram hashing for phrase context
        if idx > 0:
            bigram = f"{words[idx-1]}_{word}"
            h_bi = int(hashlib.md5(bigram.encode("utf-8")).hexdigest(), 16)
            b_bi = h_bi % dim
            vector[b_bi] += 1.5

    # L2 normalize
    norm = math.sqrt(sum(x * x for x in vector))
    if norm > 0.0:
        vector = [round(x / norm, 6) for x in vector]

    return vector


class EmbeddingService:
    def __init__(self):
        self.default_dim = 1536

    def generate_embedding(
        self,
        text: str,
        provider: str | None = None,
        api_key: str | None = None,
    ) -> list[float]:
        """
        Generates embedding vector.
        Attempts cloud provider (OpenAI text-embedding-3-small) if API key available,
        falling back cleanly to deterministic local vectorization.
        """
        if not text or not text.strip():
            return [0.0] * self.default_dim

        chosen_provider = (provider or "auto").lower()
        key = api_key or settings.OPENAI_API_KEY

        if chosen_provider in ["openai", "auto"] and key:
            try:
                from openai import OpenAI
                client = OpenAI(api_key=key, base_url=settings.OPENAI_BASE_URL or "https://api.openai.com/v1")
                res = client.embeddings.create(
                    input=text.strip(),
                    model="text-embedding-3-small",
                )
                if res and res.data:
                    return res.data[0].embedding
            except Exception:
                pass

        # Clean fallback to deterministic local embedding
        return deterministic_hash_embedding(text, dim=self.default_dim)
