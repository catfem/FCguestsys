# Models

ONNX model files live here and are not committed. Fetch them with:

```bash
python scripts/download_models.py
```

| File | Purpose | Source |
| --- | --- | --- |
| `face_detection_yunet_2023mar.onnx` | Face detection + 5 landmarks (YuNet) | [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) |
| `face_recognition_sface_2021dec.onnx` | 128-d face embeddings (SFace) | [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) |
| `w600k_mbf.onnx` | 512-d face embeddings (MobileFaceNet), weighed with SFace | [InsightFace](https://github.com/deepinsight/insightface/tree/master/model_zoo) `buffalo_sc` pack: **non-commercial research use only** |

SFace and YuNet are Apache-2.0. InsightFace releases its pretrained models for non-commercial
research only; `python scripts/download_models.py --no-mobilefacenet` skips MobileFaceNet, and
faces are then recognised with SFace alone (set `FC_FACE_MODELS=sface:1` to say so).
