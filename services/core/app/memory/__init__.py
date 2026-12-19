"""Independent four-layer long-term memory engine (Phase 2 WP-2.2).

Zero GPL source reuse: written from scratch using stdlib `sqlite3` (WAL + FTS5) and `numpy`.
"""

from app.memory.archivist import MemoryArchivist
from app.memory.decay import (
    DecayParams,
    compute_retention,
    is_frozen,
    reinforce_state,
)
from app.memory.embeddings import (
    DimensionMismatchError,
    EmbeddingAdapter,
    GeminiEmbeddingAdapter,
    LocalBgeM3Adapter,
    NullEmbeddingAdapter,
    OllamaBgeM3Adapter,
    build_embedding_adapter,
)
from app.memory.engine import FourLayerMemoryEngine
from app.memory.store import (
    EpisodeRecord,
    FactRecord,
    MemoryStore,
    ProfileRecord,
    RecallResult,
    tokenize_for_fts,
)

__all__ = [
    "DecayParams",
    "DimensionMismatchError",
    "EmbeddingAdapter",
    "EpisodeRecord",
    "FactRecord",
    "FourLayerMemoryEngine",
    "GeminiEmbeddingAdapter",
    "LocalBgeM3Adapter",
    "MemoryArchivist",
    "MemoryStore",
    "NullEmbeddingAdapter",
    "OllamaBgeM3Adapter",
    "ProfileRecord",
    "RecallResult",
    "build_embedding_adapter",
    "compute_retention",
    "is_frozen",
    "reinforce_state",
    "tokenize_for_fts",
]
