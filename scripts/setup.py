"""One-time setup for ultimate-subs-maker: installs the Python packages, downloads the Whisper model
and reports what is ready (ffmpeg, GPU, Gemini key)."""
import os, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
MODELS = {"he": "ivrit-ai/whisper-large-v3-ct2", "other": "Systran/faster-whisper-large-v3"}


def ok(flag, label, hint=""):
    print(f"  [{'OK' if flag else '!!'}] {label}" + ("" if flag or not hint else f"  ->  {hint}"))
    return flag


def main():
    lang = sys.argv[1] if len(sys.argv) > 1 else "he"
    print("Installing Python packages...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(HERE / "requirements.txt")], check=True)

    from huggingface_hub import snapshot_download
    repo = MODELS["he"] if lang == "he" else MODELS["other"]
    print(f"Downloading Whisper model {repo} (about 3 GB, one time)...")
    snapshot_download(repo)

    print("\nReport:")
    ok(shutil.which("ffmpeg") is not None, "ffmpeg", "install ffmpeg and put it on PATH")
    import ctranslate2
    gpu = ctranslate2.get_cuda_device_count() > 0
    if gpu:
        try:
            from faster_whisper import WhisperModel
            WhisperModel(repo, device="cuda", compute_type="float16")
            ok(True, "NVIDIA GPU: Whisper runs on the GPU (a 13-minute video takes about 2 minutes)")
        except Exception as e:
            gpu = ok(False, f"GPU found but CUDA libraries failed ({str(e)[:80]})",
                     "pip install nvidia-cublas-cu12 nvidia-cudnn-cu12, or run on CPU")
    if not gpu:
        print("  [--] No CUDA GPU: Whisper runs on the CPU (works, about 5-10x slower; fine on Apple Silicon)")
    env_files = [Path.cwd() / ".env", Path.home() / ".ultimate-subs-maker" / ".env"]
    has_key = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")) or any(
        f.exists() and "GEMINI_API_KEY=" in f.read_text(encoding="utf-8") for f in env_files)
    ok(has_key, "GEMINI_API_KEY", "get one at https://aistudio.google.com/apikey and put GEMINI_API_KEY=... "
       "in ~/.ultimate-subs-maker/.env")
    nvenc = "h264_nvenc" in subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout \
        if shutil.which("ffmpeg") else False
    print(f"  [--] Burn encoder: {'NVENC (fast)' if nvenc else 'libx264 (CPU)'}")


if __name__ == "__main__":
    main()
