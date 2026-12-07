# AI Crop, Pest, Disease & Weed Vision Models

By default, AgriproPlus runs **`opencv_botanical_v1`** (zero external downloads required) inside [agri_out/services/ai_vision.py](../agri_out/services/ai_vision.py), which performs HSV canopy segmentation, leaf-interior lesion bounding-box detection, and Excess-Green (`ExG`) weed cluster counting within the **1 GB RAM** budget of a Raspberry Pi 3B+.

## Upgrading to a Custom ONNX Classifier (Optional)
If you train a lightweight PyTorch/TensorFlow leaf classifier (e.g., MobileNetV2/V3 on Tomato/Paddy/Maize datasets) and export it to ONNX (`224×224` RGB NCHW float32 input `0..1`):
1. Save the exported model as **`models/agri_classifier.onnx`**.
2. Save the ordered class names JSON array as **`models/agri_classifier.labels.json`**, for example:
   ```json
   ["Tomato_Healthy", "Tomato_Early_Blight", "Tomato_Late_Blight", "Paddy_Leaf_Blast"]
   ```
3. Install `onnxruntime` on the Raspberry Pi (`pip install onnxruntime`) and restart `agriproplus.service`.

`AIVisionService` automatically detects `models/agri_classifier.onnx`, runs ONNX classification (`2` threads for Pi 3B+ stability), and continues drawing OpenCV lesion boxes on the saved image.
