# Models

The Whisper models are about 3 GB each, too big for a git repo. `scripts/setup.py` downloads the right one into the
HuggingFace cache (`~/.cache/huggingface/hub`), and faster-whisper loads it from there.

| Language | Model | Link |
|---|---|---|
| Hebrew (default) | `ivrit-ai/whisper-large-v3-ct2` (Whisper large-v3 fine-tuned on Hebrew by ivrit.ai, CTranslate2 format) | https://huggingface.co/ivrit-ai/whisper-large-v3-ct2 |
| Any other language | `Systran/faster-whisper-large-v3` | https://huggingface.co/Systran/faster-whisper-large-v3 |
| Proofreading | Gemini `gemini-3.8-flash` (change with `--model`) | https://aistudio.google.com/apikey |

Manual download, if setup.py can't reach HuggingFace:

```
huggingface-cli download ivrit-ai/whisper-large-v3-ct2
```

To use a different Whisper model, pass `--whisper-model <hf-repo-or-local-folder>` to `transcribe` / `all`.

Hardware: an NVIDIA GPU runs a 13-minute video in about 2 minutes (float16). No CUDA toolkit is needed: ctranslate2
ships cuDNN, and when cuBLAS is missing setup.py installs `nvidia-cublas-cu12` / `nvidia-cudnn-cu12` and subs.py points
Windows at their DLLs. Before every run subs.py tests the GPU in a child process; if it fails, Whisper falls back to the
CPU in int8 (about the length of the video, measured on a 15 s clip).
