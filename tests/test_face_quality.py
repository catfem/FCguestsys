"""The clear-face rule on landmarks: a face turned away or smeared by walking is not clear."""

import cv2
import numpy as np

from app.core.engine import face_is_clear

# Five landmarks as YuNet gives them: eye, eye, nose, mouth corner, mouth corner (x, y).
FRONTAL = np.array([38, 50, 74, 50, 56, 70, 42, 88, 70, 88], dtype=np.float32)


def _textured_face(seed: int = 3) -> np.ndarray:
    """A 112 px crop with face-sized detail everywhere, like an aligned face."""
    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 255, (14, 14), dtype=np.uint8)  # blobs about a feature wide
    face = cv2.resize(noise, (112, 112), interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(face, cv2.COLOR_GRAY2BGR)


def _turned(landmarks: np.ndarray, nose_shift: float) -> np.ndarray:
    moved = landmarks.copy()
    moved[4] += nose_shift
    return moved


def test_a_frontal_sharp_face_is_clear():
    assert face_is_clear(FRONTAL, _textured_face())


def test_a_tilted_head_is_still_clear():
    angle = np.radians(25)
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    points = FRONTAL.reshape(5, 2) - [56, 70]
    tilted = (points @ rotation.T + [56, 70]).ravel()
    assert face_is_clear(tilted, _textured_face())


def test_a_face_turned_sideways_is_not_clear():
    eye_distance = 36
    assert face_is_clear(_turned(FRONTAL, 0.3 * eye_distance), _textured_face())
    assert not face_is_clear(_turned(FRONTAL, 0.6 * eye_distance), _textured_face())


def test_a_face_looking_far_up_or_down_is_not_clear():
    up = FRONTAL.copy()
    up[5] = 52  # the nose right below the eyes
    assert not face_is_clear(up, _textured_face())


def test_a_face_smeared_by_walking_is_not_clear():
    face = _textured_face()
    kernel = np.zeros((31, 31), dtype=np.float32)
    kernel[15, :] = 1 / 31  # sideways motion blur
    assert not face_is_clear(FRONTAL, cv2.filter2D(face, -1, kernel))
    # Dim light alone is not blur.
    assert face_is_clear(FRONTAL, (face * 0.25).astype(np.uint8))


def test_broken_landmarks_are_not_clear():
    assert not face_is_clear(np.zeros(10, dtype=np.float32), _textured_face())
