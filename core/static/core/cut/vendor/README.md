# Files from other projects

| File | From | Licence |
| --- | --- | --- |
| mediabunny.js, aac-encoder.js | mediabunny 1.66.8, @mediabunny/aac-encoder 1.66.8 | MPL-2.0 (MPL-2.0.txt) |
| vision/vision.js, vision/vision_wasm_internal.* | @mediapipe/tasks-vision 1.5.0 | Apache-2.0 (Apache-2.0.txt) |
| vision/*.tflite | MediaPipe models: Selfie Segmentation, BlazeFace | Apache-2.0 |
| ../voices/*.mp3 | read aloud by Supertonic 3 (Supertone) | made with a model under BigScience Open RAIL-M (Open-RAIL-M.txt) |

`vision/vision.js` was changed: its usage report to Google is switched off. When somebody asks for automatic
subtitles for the first time, the speech model (Whisper, MIT) is loaded from Hugging Face, and @huggingface/transformers 4.4.0
(Apache-2.0, checked against its SHA-256 in js/words-worker.js) and the ONNX runtime (MIT) from jsDelivr.

"글을 목소리로" (js/voice-worker.js) uses Supertonic 3 by Supertone (BigScience Open RAIL-M, Open-RAIL-M.txt), made smaller
by tools/cut_voice_pack.py. Those files are not in this repository: they lie on the server in media/cut-voice/<pack>/, together
with the licence and a note of the change. The licence asks us to bind the people who use it to its use restrictions: /cut/voice/
(core/templates/core/cut_voice.html) and article 7 of the terms. The ONNX runtime 1.31.1 (MIT) comes from jsDelivr. Every file is
checked against its SHA-256.
