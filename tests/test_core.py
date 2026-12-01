import numpy as np
import pytest

from app.core import FaceIndex
from app.core.engine import l2_normalize
from app.core.imaging import (
    InvalidImageError,
    decode_image,
    embedding_from_bytes,
    embedding_to_bytes,
)
from tests.conftest import RED, make_image


def vec(*values: float) -> np.ndarray:
    return l2_normalize(np.array(values, dtype=np.float32))


def test_index_search_threshold_and_removal():
    index = FaceIndex()
    assert index.search(vec(1, 0, 0), 0.5) is None

    index.add(1, person_id=10, embedding=vec(1, 0, 0))
    index.add(2, person_id=10, embedding=vec(0.9, 0.1, 0))
    index.add(3, person_id=20, embedding=vec(0, 1, 0))
    assert len(index) == 3 and index.person_count == 2

    match = index.search(vec(0, 1, 0.05), 0.5)
    assert match.person_id == 20 and match.similarity > 0.99
    assert index.search(vec(0, 0, 1), 0.5) is None

    index.remove_person(20)
    assert index.search(vec(0, 1, 0), 0.5) is None
    index.remove_sample(1)
    assert index.search(vec(1, 0, 0), 0.5).person_id == 10


def test_bulk_load_replaces_entries():
    index = FaceIndex()
    index.add(1, 1, vec(1, 0))
    index.bulk_load([(5, 7, vec(0, 1))])
    assert len(index) == 1
    assert index.search(vec(0, 1), 0.9).person_id == 7


def test_embedding_roundtrip():
    original = vec(0.3, 0.4, 0.5)
    assert np.allclose(embedding_from_bytes(embedding_to_bytes(original)), original)


def test_decode_image_downscales_and_rejects_garbage():
    image = decode_image(make_image(RED, size=400), max_side=200)
    assert image.shape == (200, 200, 3)
    with pytest.raises(InvalidImageError):
        decode_image(b"garbage")
    with pytest.raises(InvalidImageError):
        decode_image(b"")
