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


def test_a_match_says_how_close_the_next_person_came():
    index = FaceIndex()
    index.add(1, person_id=10, embedding=vec(1, 0, 0))
    index.add(2, person_id=10, embedding=vec(0.95, 0.05, 0))
    index.add(3, person_id=20, embedding=vec(0.8, 0.6, 0))
    match = index.search(vec(1, 0, 0), 0.5)
    assert match.person_id == 10 and match.runner_up == pytest.approx(0.8)
    assert match.gap == pytest.approx(0.2)
    index.remove_person(20)
    assert index.search(vec(1, 0, 0), 0.5).runner_up == -1.0  # nobody else on file


def test_learned_samples_and_the_registered_photos_they_must_agree_with():
    index = FaceIndex()
    index.add(1, person_id=10, embedding=vec(1, 0, 0))  # registered photos of 10 and 20
    index.add(2, person_id=20, embedding=vec(0, 1, 0))
    index.add(3, person_id=10, embedding=vec(0.6, 0.8, 0), learned=True)  # anchored to 10? no
    index.add(4, person_id=10, embedding=vec(0.8, 0.6, 0), learned=True)  # closer to 10: fine

    # Learned samples count when naming a face...
    assert index.search(vec(0.6, 0.8, 0), 0.5).person_id == 10
    # ...but not among the registered photos alone.
    registered = index.search(vec(0.6, 0.8, 0), 0.5, registered_only=True)
    assert registered.person_id == 20 and registered.similarity == pytest.approx(0.8)

    # Sample 3 looks like 20's photos (0.8) more than 10's (0.6): the kiosk kept 20's face.
    (misplaced,) = index.misplaced_learned(threshold=0.5, gap=0.05)
    assert (misplaced.sample_id, misplaced.person_id, misplaced.like_person_id) == (3, 10, 20)
    assert misplaced.similarity == pytest.approx(0.8)
    assert misplaced.own_similarity == pytest.approx(0.6)
    assert index.misplaced_learned(threshold=0.5, gap=0.25) == []  # not by enough
    assert index.misplaced_learned(threshold=0.85, gap=0.05) == []  # not a match at all

    index.bulk_load([(1, 10, vec(1, 0, 0)), (3, 10, vec(0.6, 0.8, 0), True)])
    assert index.misplaced_learned(threshold=0.5, gap=0.05) == []  # nobody else to look like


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
