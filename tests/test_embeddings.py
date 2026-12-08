from __future__ import annotations

import numpy as np

from app.providers.embeddings import HashingEmbeddings


def test_hashing_embeddings_are_normalized_and_rank_lexically():
    provider = HashingEmbeddings(256)
    documents = provider.embed_documents(
        ["алгоритм и его свойства", "база данных SQL"]
    )

    assert documents.shape == (2, 256)
    norms = np.linalg.norm(documents, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)

    query = provider.embed_query("SQL запрос")
    scores = documents @ query[0]
    assert scores[1] > scores[0]
