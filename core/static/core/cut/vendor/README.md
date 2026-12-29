# Files from other projects

| File | From | Licence |
| --- | --- | --- |
| mediabunny.js, aac-encoder.js | mediabunny 1.66.8, @mediabunny/aac-encoder 1.66.8 | MPL-2.0 (MPL-2.0.txt) |
| vision/vision.js, vision/vision_wasm_internal.* | @mediapipe/tasks-vision 1.5.0 | Apache-2.0 (Apache-2.0.txt) |
| vision/*.tflite | MediaPipe models: Selfie Segmentation, BlazeFace | Apache-2.0 |

`vision/vision.js` was changed: its usage report to Google is switched off. When somebody asks for automatic
subtitles for the first time, the speech model (Whisper, MIT) is loaded from Hugging Face, and @huggingface/transformers 4.4.0
(Apache-2.0, checked against its SHA-256 in js/words-worker.js) and the ONNX runtime (MIT) from jsDelivr.
