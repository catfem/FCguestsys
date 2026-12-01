# Models

ONNX model files live here and are not committed. Fetch them with:

```bash
python scripts/download_models.py
```

| File | Purpose | Source |
| --- | --- | --- |
| `face_detection_yunet_2023mar.onnx` | Face detection + 5 landmarks (YuNet) | [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) |
| `face_recognition_sface_2021dec.onnx` | 128-d face embeddings (SFace) | [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) |
