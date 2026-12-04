"""Face recognition models, and how their scores are weighed together (FC_FACE_MODELS).

Each model turns an aligned 112 x 112 face into an embedding, and two faces are as alike as the
cosine similarity of their embeddings. The kiosk runs two and weighs their scores:

* **SFace** (OpenCV Model Zoo, Apache-2.0), the base model. Every saved face keeps its SFace
  embedding, so a database works the same with or without the other models.
* **MobileFaceNet** (InsightFace, w600k_mbf from the "buffalo_sc" pack; licensed for
  non-commercial research only). Trained on far more people, it is much better at telling
  dim, blurred and distant faces apart, and costs about 5 ms a face.

Their scores are on different scales: MobileFaceNet calls two strangers' faces 0.24 alike as
rarely as SFace calls them 0.40 alike. So each score is first put on SFace's scale, by the
straight line through two points (the model's threshold to REFERENCE_THRESHOLD, a perfect match
to 1), and the weighted average of those is the similarity. The match threshold and every
margin built on it keep their meaning whichever models are on, and a face compared with itself
still scores 1. As the models' mistakes are only partly the same, the average is wrong less
often than either model alone.

Measured on 3,000 simulated kiosk faces of 34 people (dark rooms with camera noise, motion
blur, far away, turned, coloured light), at the default threshold of 0.40: SFace alone missed
84 faces and called 11 pairs of different people the same person; SFace 30% + MobileFaceNet
70% missed 46 and called 5 pairs the same.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

# SFace's default match threshold: every model's score is put on SFace's scale around it.
REFERENCE_THRESHOLD = 0.40


@dataclass(frozen=True, slots=True)
class ModelSpec:
    name: str  # in FC_FACE_MODELS, and stored with each saved face
    title: str  # shown on the System page
    file: str  # in FC_MODELS_DIR
    dim: int  # embedding length
    # The cosine at which this model calls two different people the same as rarely as SFace
    # does at REFERENCE_THRESHOLD (measured on the faces in the module docstring).
    threshold: float
    # Input pixels for the network: RGB, (value - mean) * scale. SFace runs through OpenCV's
    # FaceRecognizerSF instead, which knows its own.
    mean: float = 0.0
    scale: float = 1.0


SFACE = ModelSpec("sface", "SFace", "face_recognition_sface_2021dec.onnx", 128, REFERENCE_THRESHOLD)
MOBILEFACENET = ModelSpec(
    "mobilefacenet", "MobileFaceNet", "w600k_mbf.onnx", 512, 0.238, mean=127.5, scale=1 / 127.5
)
MODELS: dict[str, ModelSpec] = {model.name: model for model in (SFACE, MOBILEFACENET)}
DEFAULT_WEIGHTS = "sface:0.3,mobilefacenet:0.7"


def parse_weights(
    text: str, known: Mapping[str, object] | None = None, kind: str = "face model"
) -> dict[str, float]:
    """``"sface:0.3, mobilefacenet:0.7"`` -> ``{"sface": 0.3, "mobilefacenet": 0.7}``.

    `known`: the model names allowed (the face models by default). Raises ValueError for an
    unknown model, a bad weight, or no weight above zero.
    """
    known = MODELS if known is None else known
    weights: dict[str, float] = {}
    for item in text.replace(";", ",").split(","):
        if not item.strip():
            continue
        name, _, value = item.partition(":")
        name = name.strip().lower()
        if name not in known:
            raise ValueError(f"unknown {kind} {name!r} (known: {', '.join(known)})")
        try:
            weight = float(value) if value.strip() else 1.0
        except ValueError:
            raise ValueError(f"weight of {name} is not a number: {value.strip()!r}") from None
        if not 0 <= weight <= 100:
            raise ValueError(f"weight of {name} must be between 0 and 100")
        weights[name] = weight
    if not any(weights.values()):
        raise ValueError(f"at least one {kind} needs a weight above 0")
    return weights


class Fusion:
    """Similarity of two embeddings made of one block per model, each block of unit length.

    ``similarity(a, b) = offset + sum(a * scale * b)``: per model, its cosine put on SFace's scale
    (see the module docstring) times its share of the weights. With no models given it is the
    plain cosine, as for an engine with a single model.
    """

    def __init__(self, models: Sequence[tuple[ModelSpec, float]] = ()) -> None:
        self.models = tuple(model for model, _ in models)
        total = sum(weight for _, weight in models)
        if models and total <= 0:
            raise ValueError("at least one face model needs a weight above 0")
        self.weights = {model.name: weight / total for model, weight in models}
        self.offset = 0.0
        self.scale: np.ndarray | None = None
        if models and any(
            model.threshold != REFERENCE_THRESHOLD or self.weights[model.name] != 1
            for model in self.models
        ):
            blocks = []
            for model in self.models:
                share = self.weights[model.name]
                # The line through (threshold, REFERENCE_THRESHOLD) and (1, 1).
                slope = (1 - REFERENCE_THRESHOLD) / (1 - model.threshold)
                self.offset += share * (REFERENCE_THRESHOLD - slope * model.threshold)
                blocks.append(np.full(model.dim, share * slope, dtype=np.float32))
            self.scale = np.concatenate(blocks)

    @property
    def dim(self) -> int | None:
        return sum(model.dim for model in self.models) if self.models else None

    def describe(self) -> str:
        """``"SFace 30% + MobileFaceNet 70%"``; just the title when one model does it all."""
        used = [model for model in self.models if self.weights[model.name] > 0]
        if len(used) == 1:
            return used[0].title
        return " + ".join(f"{m.title} {round(self.weights[m.name] * 100)}%" for m in used)

    def prepare(self, matrix: np.ndarray) -> np.ndarray:
        """Embeddings (one per row) made ready for `scores`."""
        return matrix if self.scale is None else matrix * self.scale

    def scores(self, prepared: np.ndarray, embedding: np.ndarray) -> np.ndarray:
        """Similarity of `embedding` to every row of a `prepare`d matrix."""
        return self.offset + prepared @ np.asarray(embedding, dtype=np.float32)

    def similarity(self, a: np.ndarray, b: np.ndarray) -> float:
        a = np.asarray(a, dtype=np.float32)
        return float(self.scores(self.prepare(a[None, :]), b)[0])


def weights_for(models: Sequence[ModelSpec], weights: Mapping[str, float]) -> list[float]:
    """The configured weight of each model that is loaded (missing ones count 0). When none of
    the loaded models has a weight (say only MobileFaceNet was weighted and its file is
    missing), the base model does it all."""
    chosen = [float(weights.get(model.name, 0.0)) for model in models]
    if models and not any(chosen):
        chosen[0] = 1.0
    return chosen
