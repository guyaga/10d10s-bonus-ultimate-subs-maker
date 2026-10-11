"""One-time setup for ultimate-subs-maker. Installs and fixes what it can, then reports.

  python setup.py [he|en|...]

Does: Python packages, ffmpeg (winget on Windows, Homebrew on Mac), the Whisper model (~3 GB),
CUDA libraries when an NVIDIA GPU is there but can't run Whisper yet. Ends with READY or a list of what is missing.
"""
import os, platform, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
MODELS = {"he": "ivrit-ai/whisper-large-v3-ct2", "other": "Systran/faster-whisper-large-v3"}
problems = []


def ok(flag, label, fix=""):
    print(f"  [{'OK' if flag else '!!'}] {label}" + ("" if flag or not fix else f"\n       fix: {fix}"), flush=True)
    if not flag:
        problems.append(label)
    return flag


def pip(*args):
    return subprocess.run([sys.executable, "-m", "pip", "install", "-q", *args]).returncode == 0


def install_ffmpeg():
    system = platform.system()
    if system == "Windows" and shutil.which("winget"):
        print("Installing ffmpeg with winget...", flush=True)
        subprocess.run(["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--silent",
                        "--accept-source-agreements", "--accept-package-agreements"])
    elif system == "Darwin" and shutil.which("brew"):
        print("Installing ffmpeg with Homebrew...", flush=True)
        subprocess.run(["brew", "install", "ffmpeg"])


def main():
    lang = sys.argv[1] if len(sys.argv) > 1 else "he"
    repo = MODELS["he"] if lang == "he" else MODELS["other"]

    print("1/5 Python packages...", flush=True)
    if sys.version_info < (3, 9):
        ok(False, f"Python {platform.python_version()} is too old", "install Python 3.10+ from python.org")
        return finish()
    pip("-r", str(HERE.parent / "requirements.txt"))

    print("2/5 ffmpeg...", flush=True)
    import subs
    if not Path(subs.ffmpeg_bin()).exists() and not shutil.which("ffmpeg"):
        install_ffmpeg()

    print(f"3/5 Whisper model {repo} (about 3 GB, one time)...", flush=True)
    free_gb = shutil.disk_usage(Path.home()).free / 1e9
    from huggingface_hub import snapshot_download
    snapshot_download(repo)

    print("4/5 GPU...", flush=True)
    has_nvidia = shutil.which("nvidia-smi") is not None
    gpu = has_nvidia and subs.gpu_works(repo)
    if has_nvidia and not gpu and platform.system() != "Darwin":
        print("NVIDIA GPU found but Whisper can't use it yet: installing the CUDA 12 libraries (about 1 GB)...", flush=True)
        pip("nvidia-cublas-cu12", "nvidia-cudnn-cu12>=9,<10")
        gpu = subs.gpu_works(repo)

    print("5/5 Report:\n", flush=True)
    ff = subs.ffmpeg_bin()
    ff_ok = Path(ff).exists() or shutil.which(ff) is not None
    ok(ff_ok, f"ffmpeg ({ff})", "Windows: winget install Gyan.FFmpeg · Mac: brew install ffmpeg · Linux: sudo apt install ffmpeg")
    if ff_ok:
        filters = subprocess.run([ff, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        ok(" ass " in filters, "ffmpeg can burn subtitles (libass)", "install a full ffmpeg build (gyan.dev 'full' or Homebrew)")
        nvenc = "h264_nvenc" in subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
        print(f"  [--] Burn encoder: {'NVENC (fast)' if nvenc and gpu else 'libx264 (CPU)'}")
    ok(True, f"Whisper model {repo}")
    if gpu:
        ok(True, "NVIDIA GPU: Whisper runs on the GPU (a 13-minute video takes about 2 minutes)")
    elif has_nvidia:
        print("  [--] NVIDIA GPU found but not usable even with the CUDA libraries: update the NVIDIA driver."
              " Meanwhile Whisper runs on the CPU (works, 5-10x slower)")
    else:
        print("  [--] No NVIDIA GPU: Whisper runs on the CPU (works, 5-10x slower; fine on Apple Silicon)")
    subs.load_env()
    ok(bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")), "GEMINI_API_KEY",
       f"get a key at https://aistudio.google.com/apikey and save it as GEMINI_API_KEY=... in "
       f"{Path.home() / '.ultimate-subs-maker' / '.env'}")
    if free_gb < 3:
        print(f"  [--] Only {free_gb:.0f} GB free on the home drive; burned videos need room too")
    finish()


def finish():
    if problems:
        print("\nNOT READY: fix the [!!] lines above, then run setup.py again.")
        sys.exit(1)
    print("\nREADY. Next: python scripts/subs.py selftest")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
