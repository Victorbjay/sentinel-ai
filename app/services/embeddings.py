import asyncio
import hashlib
import logging
import math
import os
import re
import threading
from typing import Any, List, Optional
from app.core.config import settings

logger = logging.getLogger(__name__)

FALLBACK_BACKEND = "fallback-hash"

_model_lock = threading.Lock()
_cached_model: Optional[Any] = None
_model_initialized = False


def _get_embedding_model():
    """
    Thread-safe lazy loader for the lightweight ONNX-based FastEmbed multilingual model (384-dim).
    Defaults to sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
    for English, Pidgin, Hausa, Yoruba, and Igbo coverage.
    """
    global _cached_model, _model_initialized
    if _model_initialized:
        return _cached_model

    with _model_lock:
        if _model_initialized:
            return _cached_model
        try:
            from fastembed import TextEmbedding

            model_name = settings.EMBEDDING_MODEL_NAME
            # The Docker image pre-downloads the model into FASTEMBED_CACHE_PATH so startup needs no network.
            cache_dir = os.environ.get("FASTEMBED_CACHE_PATH")
            logger.info(f"Loading FastEmbed model: {model_name}")
            kwargs: dict[str, Any] = {"model_name": model_name, "cache_dir": cache_dir}
            if settings.EMBEDDING_THREADS is not None:
                kwargs["threads"] = settings.EMBEDDING_THREADS
            _cached_model = TextEmbedding(**kwargs)
        except Exception as e:
            logger.warning(f"FastEmbed unavailable ({e}); falling back to deterministic hash embeddings.")
            _cached_model = None
        _model_initialized = True
        return _cached_model


def embedding_backend() -> str:
    """Active backend name, so health checks and the explainer can flag a degraded deployment."""
    if _get_embedding_model() is None:
        return FALLBACK_BACKEND
    return f"fastembed:{settings.EMBEDDING_MODEL_NAME}"


def semantic_model_available() -> bool:
    return _get_embedding_model() is not None


def _fallback_deterministic_embedding(text: str, dim: int = 384) -> List[float]:
    """Deterministic L2-normalized token-hash fallback when ONNX model is unavailable."""
    vec = [0.0] * dim
    words = re.findall(r"\w+", text.lower())
    if not words:
        return vec

    for word in words:
        digest = hashlib.blake2b(word.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "big")
        idx1 = h % dim
        idx2 = (h * 31) % dim
        vec[idx1] += 1.0
        vec[idx2] += 0.5

    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


def generate_embedding(text: str) -> List[float]:
    """
    Generates an L2-normalized 384-dimensional semantic embedding for the given text.
    """
    if not text or not text.strip():
        return [0.0] * settings.EMBEDDING_DIMENSION

    model = _get_embedding_model()
    if model is not None:
        try:
            # fastembed returns a generator of numpy arrays
            embeddings = list(model.embed([text]))
            if embeddings:
                vec = embeddings[0].tolist()
                norm = math.sqrt(sum(x * x for x in vec))
                if norm > 0:
                    vec = [x / norm for x in vec]
                return vec
        except Exception as e:
            logger.warning(f"FastEmbed inference error ({e}); using fallback.")

    return _fallback_deterministic_embedding(text, settings.EMBEDDING_DIMENSION)


async def generate_embedding_async(text: str) -> List[float]:
    """Non-blocking wrapper that offloads ONNX embedding inference to a worker thread."""
    return await asyncio.to_thread(generate_embedding, text)
