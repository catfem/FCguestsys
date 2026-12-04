"""MiniFASNet anti-spoofing models to ONNX, without PyTorch.

Minivision's Silent-Face-Anti-Spoofing (https://github.com/minivision-ai/Silent-Face-Anti-Spoofing,
Apache-2.0) publishes its two models as PyTorch weight files (.pth). The kiosk runs them with
OpenCV, which reads ONNX, so scripts/download_models.py turns each into an ONNX file here: the
weights are read with a restricted unpickler that only lets a plain state dict through, the
network (src/model_lib/MiniFASNet.py in that repository, at inference: batch norms folded into
the layer before them, dropout left out) is written as an ONNX graph, and that is encoded by
the few lines of protobuf below. Neither PyTorch nor the onnx package is needed.

The output is the same byte for byte every time, so its checksum can be checked too.

Usage:  python scripts/minifasnet.py <weights.pth> <out.onnx>
"""

from __future__ import annotations

import collections
import pickle
import struct
import sys
from pathlib import Path

import numpy as np

# --------------------------------------------------------------------- weights
_MAGIC = 0x1950A86A20F9469CFC6C  # PyTorch's legacy (pre-zip) serialisation
_STORAGES = {
    "FloatStorage": np.float32,
    "DoubleStorage": np.float64,
    "HalfStorage": np.float16,
    "LongStorage": np.int64,
    "IntStorage": np.int32,
}


class _Storage:
    def __init__(self, dtype, numel: int) -> None:
        self.dtype, self.numel = dtype, numel
        self.data: np.ndarray | None = None


class _StorageType:
    def __init__(self, name: str) -> None:
        self.dtype = _STORAGES[name]


def _rebuild_tensor_v2(storage, offset, size, stride, *_):
    return (storage, offset, tuple(size), tuple(stride))


class _Unpickler(pickle.Unpickler):
    """Lets through a state dict of tensors and nothing else (no code can run)."""

    def __init__(self, fh, storages: dict) -> None:
        super().__init__(fh)
        self.storages = storages

    def find_class(self, module, name):
        if (module, name) == ("collections", "OrderedDict"):
            return collections.OrderedDict
        if (module, name) == ("torch._utils", "_rebuild_tensor_v2"):
            return _rebuild_tensor_v2
        if module == "torch" and name in _STORAGES:
            return _StorageType(name)
        raise pickle.UnpicklingError(f"unexpected object in weights file: {module}.{name}")

    def persistent_load(self, saved_id):
        kind, storage_type, key, _location, numel = saved_id[:5]
        if kind != "storage" or not isinstance(storage_type, _StorageType):
            raise pickle.UnpicklingError("unexpected storage in weights file")
        if key not in self.storages:
            self.storages[key] = _Storage(storage_type.dtype, int(numel))
        return self.storages[key]


def load_state_dict(path: Path) -> dict[str, np.ndarray]:
    """The tensors of a legacy-format .pth state dict, as float32/int64 arrays."""
    with path.open("rb") as fh:
        if pickle.load(fh) != _MAGIC or pickle.load(fh) != 1001:
            raise ValueError(f"{path.name} is not a PyTorch weights file this script reads")
        pickle.load(fh)  # system info
        storages: dict = {}
        tensors = _Unpickler(fh, storages).load()
        for key in pickle.load(fh):
            storage = storages[key]
            (numel,) = struct.unpack("<q", fh.read(8))
            raw = fh.read(numel * np.dtype(storage.dtype).itemsize)
            if numel != storage.numel or len(raw) != numel * np.dtype(storage.dtype).itemsize:
                raise ValueError(f"{path.name} is truncated")
            storage.data = np.frombuffer(raw, dtype=storage.dtype)
    out = {}
    for name, (storage, offset, size, stride) in tensors.items():
        item = storage.data.itemsize
        view = np.lib.stride_tricks.as_strided(
            storage.data[offset:], shape=size, strides=tuple(s * item for s in stride)
        )
        out[name.removeprefix("module.")] = np.array(view)
    return out


# ------------------------------------------------------------------- protobuf
def _varint(value: int) -> bytes:
    value &= (1 << 64) - 1  # negative int64s as two's complement
    out = bytearray()
    while True:
        byte, value = value & 0x7F, value >> 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _field(number: int, payload: bytes) -> bytes:  # length-delimited
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def _int(number: int, value: int) -> bytes:
    return _varint(number << 3) + _varint(value)


def _text(number: int, value: str) -> bytes:
    return _field(number, value.encode())


def _tensor(name: str, array: np.ndarray) -> bytes:  # TensorProto
    array = np.ascontiguousarray(array, dtype="<f4")
    dims = b"".join(_int(1, d) for d in array.shape)
    return dims + _int(2, 1) + _text(8, name) + _field(9, array.tobytes())


def _attribute(name: str, value) -> bytes:  # AttributeProto
    if isinstance(value, int):
        return _text(1, name) + _int(3, value) + _int(20, 2)  # INT
    return _text(1, name) + b"".join(_int(8, v) for v in value) + _int(20, 7)  # INTS


def _value_info(name: str, shape) -> bytes:  # ValueInfoProto of a float tensor
    dims = b"".join(_field(1, _text(2, d) if isinstance(d, str) else _int(1, d)) for d in shape)
    tensor_type = _int(1, 1) + _field(2, dims)
    return _text(1, name) + _field(2, _field(1, tensor_type))


# ---------------------------------------------------------------------- graph
class _Graph:
    def __init__(self, weights: dict[str, np.ndarray]) -> None:
        self.w = weights
        self.nodes: list[bytes] = []
        self.initializers: list[bytes] = []
        self.count = 0

    def const(self, name: str, array: np.ndarray) -> str:
        self.initializers.append(_tensor(name, array))
        return name

    def op(self, op_type: str, inputs: list[str], **attributes) -> str:
        self.count += 1
        output = f"{op_type.lower()}_{self.count}"
        node = b"".join(_text(1, i) for i in inputs) + _text(2, output)
        node += _text(3, output) + _text(4, op_type)
        node += b"".join(_field(5, _attribute(k, v)) for k, v in sorted(attributes.items()))
        self.nodes.append(node)
        return output

    def _bn(self, prefix: str) -> tuple[np.ndarray, np.ndarray]:
        """A batch norm as y = x * scale + shift."""
        scale = self.w[f"{prefix}.weight"] / np.sqrt(self.w[f"{prefix}.running_var"] + 1e-5)
        return scale, self.w[f"{prefix}.bias"] - self.w[f"{prefix}.running_mean"] * scale

    def conv_bn(self, x: str, conv: str, bn: str, stride=1, pad=0, groups=1) -> str:
        """Conv2d (no bias) then BatchNorm2d, folded into one Conv."""
        weight = self.w[f"{conv}.weight"]
        scale, shift = self._bn(bn)
        kernel = list(weight.shape[2:])
        return self.op(
            "Conv",
            [
                x,
                self.const(f"{conv}.w", weight * scale[:, None, None, None]),
                self.const(f"{conv}.b", shift),
            ],
            kernel_shape=kernel,
            strides=[stride, stride],
            pads=[pad] * 4,
            group=groups,
        )

    def conv_block(self, x: str, name: str, stride=1, pad=0, groups=1) -> str:
        """Conv_block: conv, batch norm, PReLU."""
        x = self.conv_bn(x, f"{name}.conv", f"{name}.bn", stride, pad, groups)
        slope = self.w[f"{name}.prelu.weight"][:, None, None]
        return self.op("PRelu", [x, self.const(f"{name}.prelu", slope)])

    def depth_wise(self, x: str, name: str, stride: int, residual: bool) -> str:
        """Depth_Wise (and Depth_Wise_SE when the weights have a se_module)."""
        shortcut = x
        x = self.conv_block(x, f"{name}.conv")
        channels = self.w[f"{name}.conv_dw.conv.weight"].shape[0]
        x = self.conv_block(x, f"{name}.conv_dw", stride=stride, pad=1, groups=channels)
        x = self.conv_bn(x, f"{name}.project.conv", f"{name}.project.bn")
        if not residual:
            return x
        if f"{name}.se_module.fc1.weight" in self.w:
            se = f"{name}.se_module"
            gate = self.op("GlobalAveragePool", [x])
            gate = self.op("Relu", [self.conv_bn(gate, f"{se}.fc1", f"{se}.bn1")])
            gate = self.op("Sigmoid", [self.conv_bn(gate, f"{se}.fc2", f"{se}.bn2")])
            x = self.op("Mul", [x, gate])
        return self.op("Add", [shortcut, x])

    def residual(self, x: str, name: str) -> str:
        block = 0
        while f"{name}.model.{block}.conv.conv.weight" in self.w:
            x = self.depth_wise(x, f"{name}.model.{block}", stride=1, residual=True)
            block += 1
        return x

    def minifasnet(self, x: str) -> str:
        """MiniFASNet.forward (V1, V2, V1SE and V2SE alike) up to the softmax."""
        x = self.conv_block(x, "conv1", stride=2, pad=1)
        x = self.conv_block(x, "conv2_dw", pad=1, groups=self.w["conv2_dw.conv.weight"].shape[0])
        x = self.depth_wise(x, "conv_23", stride=2, residual=False)
        x = self.residual(x, "conv_3")
        x = self.depth_wise(x, "conv_34", stride=2, residual=False)
        x = self.residual(x, "conv_4")
        x = self.depth_wise(x, "conv_45", stride=2, residual=False)
        x = self.residual(x, "conv_5")
        x = self.conv_block(x, "conv_6_sep")
        groups = self.w["conv_6_dw.conv.weight"].shape[0]
        x = self.conv_bn(x, "conv_6_dw.conv", "conv_6_dw.bn", groups=groups)
        x = self.op("Flatten", [x], axis=1)
        scale, shift = self._bn("bn")
        if scale.shape[0] != 512:  # embedding_size != 512: Linear (no bias), then BatchNorm1d
            weight = self.w["linear.weight"] * scale[:, None]
        else:  # BatchNorm1d alone
            weight = np.diag(scale)
        x = self.op(
            "Gemm", [x, self.const("linear.w", weight), self.const("linear.b", shift)], transB=1
        )
        logits = self.op("Gemm", [x, self.const("prob.w", self.w["prob.weight"])], transB=1)
        return self.op("Softmax", [logits], axis=1)

    def encode(self, size: int) -> bytes:
        output = self.minifasnet("input")
        classes = self.w["prob.weight"].shape[0]
        graph = b"".join(_field(1, node) for node in self.nodes) + _text(2, "minifasnet")
        graph += b"".join(_field(5, tensor) for tensor in self.initializers)
        graph += _field(11, _value_info("input", ["batch", 3, size, size]))
        # A last Identity names the output "output".
        graph += _field(
            1, _text(1, output) + _text(2, "output") + _text(3, "output") + _text(4, "Identity")
        )
        graph += _field(12, _value_info("output", ["batch", classes]))
        opset = _text(1, "") + _int(2, 13)
        return _int(1, 8) + _text(2, "fcguestsys-minifasnet") + _field(7, graph) + _field(8, opset)


def convert(weights: Path, out: Path, size: int = 80) -> None:
    """Write the ONNX file of a MiniFASNet .pth. Input: BGR pixels 0-255, (N, 3, size, size).
    Output: the softmax over its three classes; class 1 is a real face, 0 and 2 are spoofs."""
    out.write_bytes(_Graph(load_state_dict(weights)).encode(size))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    convert(Path(sys.argv[1]), Path(sys.argv[2]))
