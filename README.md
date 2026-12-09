# Kitab Clipper

A Windows app that makes 30, 45 and 60 second TikTok videos of books from amibookstore.us: the cover, a narrated blurb with word-by-word captions, matching pictures and an outro with the store link. Book covers, titles and blurbs are never changed.

Built with Tauri 2 (Rust, `src-tauri/`), a plain HTML/JS interface (`ui/`) and a Python engine (`engine/kitab/`). The plan and milestones are in [PLAN.md](PLAN.md).

## Not in this repository

These are too large for GitHub or private to the person using the app. Put them back in the project folder before running:

| Folder | What goes there |
| --- | --- |
| `vendor/ffmpeg/` | `ffmpeg.exe` and `ffprobe.exe` (gyan.dev essentials build) |
| `vendor/clip/` | `text_model_quantized.onnx`, `vision_model_quantized.onnx` and the tokenizer files |
| `models/kokoro/` | `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` |
| `stock/pack/` | The stock picture pack, built with `tools/build_stock_pack.py fetch` then `filter` |
| `.venv/` | Python 3.12 virtual environment for the engine |
| `data/` | Created by the app: the library, renders and settings |

## Building

```
cd src-tauri
cargo build --release
```

Engine tests:

```
cd engine
..\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```
