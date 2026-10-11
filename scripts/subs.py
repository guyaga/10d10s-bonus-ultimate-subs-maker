"""ultimate-subs-maker: Whisper timing + Gemini proofreading -> SRT / ASS / burned-in video.

Stages (run in order; each one can be re-run on its own):
  transcribe VIDEO [--lang he]         Whisper word timings -> _subs/<stem>/segments.json
  proofread  VIDEO [--model M]         Gemini watches the video and fixes the wording only
  build      VIDEO                     segments.json -> <stem>.<lang>.srt + .ass next to the video
  burn       VIDEO [--enhance-audio]   new copy "<stem> - <Lang> Subs.mp4" (original untouched)
  all        VIDEO [...]               transcribe + proofread + build (stops before burn, for review)
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time, difflib
from pathlib import Path

RTL_LANGS = {"he", "ar", "fa", "ur", "yi"}
LANG_NAMES = {"he": "Hebrew", "en": "English", "ar": "Arabic", "ru": "Russian", "es": "Spanish", "fr": "French"}
WHISPER_MODELS = {"he": "ivrit-ai/whisper-large-v3-ct2"}  # everything else: large-v3
RLE, PDF = "‫", "‬"
MAXLINE, MAXDUR, PAUSE = 42, 6.5, 0.6


def load_env():
    """GEMINI_API_KEY from the environment, or a .env in the current folder or ~/.ultimate-subs-maker."""
    for env in (Path.cwd() / ".env", Path.home() / ".ultimate-subs-maker" / ".env"):
        if env.exists():
            for line in env.read_text(encoding="utf-8").splitlines():
                k, _, val = line.partition("=")
                if k.strip() and val and not k.strip().startswith("#"):
                    os.environ.setdefault(k.strip(), val.strip().strip('"\''))


def ffmpeg_bin():
    found = shutil.which("ffmpeg")
    if found:
        return found
    if os.name == "nt":  # winget installs here but doesn't refresh PATH for shells that are already open
        root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        for exe in root.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
            return str(exe)
    return "ffmpeg"


def add_cuda_dlls():
    """pip's nvidia-cublas / nvidia-cudnn wheels put their DLLs where Windows won't look; point there."""
    if os.name != "nt":
        return
    import site
    for sp in site.getsitepackages() + [site.getusersitepackages()]:
        for b in Path(sp).glob("nvidia/*/bin"):
            os.add_dll_directory(str(b))
            os.environ["PATH"] = str(b) + os.pathsep + os.environ["PATH"]


def gpu_works(model_id):
    """Run Whisper once on the GPU in a child process: a missing cuDNN can kill the process instead of raising."""
    r = subprocess.run([sys.executable, __file__, "_gputest", model_id], capture_output=True, text=True)
    return r.returncode == 0 and "GPU_OK" in r.stdout


def _gputest(model_id):
    add_cuda_dlls()
    import ctranslate2, numpy as np
    from faster_whisper import WhisperModel
    if ctranslate2.get_cuda_device_count() == 0:
        sys.exit(1)
    m = WhisperModel(model_id, device="cuda", compute_type="float16")
    list(m.transcribe(np.zeros(16000, dtype=np.float32), language="en")[0])  # cuBLAS/cuDNN load on first run
    print("GPU_OK")


def load_whisper(model_id):
    from faster_whisper import WhisperModel
    if gpu_works(model_id):
        add_cuda_dlls()
        return WhisperModel(model_id, device="cuda", compute_type="float16"), "GPU"
    print("No working CUDA GPU (run scripts/setup.py to fix it): using the CPU, slower but fine.", flush=True)
    return WhisperModel(model_id, device="cpu", compute_type="int8"), "CPU"


def paths(video, lang):
    v = Path(video).resolve()
    work = v.parent / "_subs" / v.stem
    work.mkdir(parents=True, exist_ok=True)
    return v, work, work / "segments.json", v.with_name(f"{v.stem}.{lang}")


def run(cmd):
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------- transcribe
def transcribe(a):
    v, work, seg_path, _ = paths(a.video, a.lang)
    wav = work / "audio.wav"
    run([ffmpeg_bin(), "-v", "error", "-y", "-i", str(v), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
    model_id = a.whisper_model or WHISPER_MODELS.get(a.lang, "large-v3")
    m, device = load_whisper(model_id)
    print(f"Whisper {model_id} on {device}...", flush=True)
    # Hand Whisper the samples directly: faster-whisper's own decoder (PyAV) breaks between versions (av 19 vs 1.2.1)
    import wave, numpy as np
    with wave.open(str(wav), "rb") as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    segs, _ = m.transcribe(audio, language=a.lang, word_timestamps=True, vad_filter=True, beam_size=5)
    out = []
    for i, s in enumerate(segs):
        out.append({"id": i, "start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip(),
                    "words": [{"w": w.word, "s": w.start, "e": w.end} for w in (s.words or [])]})
    json.dump(out, open(seg_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    wav.unlink(missing_ok=True)
    print(f"{len(out)} segments -> {seg_path}")


# ---------------------------------------------------------------- proofread
PROOF_PROMPT = """You are a professional {lang_name} subtitle editor. Attached is the video, and below is a speech-recognition
transcript of it split into numbered segments with timestamps. The timestamps are correct; the words may contain recognition errors.

Fix ONLY the wording of each segment:
- Correct misheard words using the audio and what is visible on screen (product names, UI labels, menu items, on-screen text).
  Write English terms, UI labels and acronyms in Latin script the way they appear on screen (e.g. ChatGPT, MCP, Always Allow).
  Words already written in {lang_name} script that are correct (e.g. a brand name the speaker says in {lang_name}) stay in
  {lang_name} script; do not convert them to English.
- Add correct punctuation and fix spelling. Keep the speaker's own words and register; do not summarise, rephrase or translate.
  Drop stutters and accidental repeated words ("לפי... לפי" -> "לפי"); add nothing that was not said.
- Keep every segment, in order, with the same id. Never move words between segments, never merge or split segments.
- If a word is still unclear after listening, write your best guess and list it in "unsure".
{glossary}
Return ONLY JSON: {{"segments": [{{"id": int, "text": str}}], "unsure": [{{"id": int, "word": str, "note": str}}]}}

SEGMENTS:
{segments}"""


def make_proxy(v, work):
    """Small upload copy: Gemini samples ~1 fps anyway, so 540p/2fps keeps upload fast without losing on-screen text."""
    proxy = work / "proxy.mp4"
    if not proxy.exists():
        run([ffmpeg_bin(), "-v", "error", "-y", "-i", str(v), "-vf", "scale=-2:720,fps=2", "-c:v", "libx264",
             "-crf", "30", "-preset", "veryfast", "-c:a", "aac", "-ac", "1", "-b:a", "64k", str(proxy)])
    return proxy


def proofread(a):
    from google import genai
    from google.genai import types
    v, work, seg_path, _ = paths(a.video, a.lang)
    segs = json.load(open(seg_path, encoding="utf-8"))
    client = genai.Client()
    proxy = make_proxy(v, work)
    print("Uploading proxy to Gemini...", flush=True)
    f = client.files.upload(file=str(proxy))
    while client.files.get(name=f.name).state.name == "PROCESSING":
        time.sleep(4)
    glossary = f"- Known terms for this video: {a.glossary}" if a.glossary else ""
    unsure, fixed = [], {}
    for b in range(0, len(segs), a.batch):
        batch = segs[b:b + a.batch]
        listing = "\n".join(f"[{s['id']}] {fmt(s['start'])}-{fmt(s['end'])}: {s['text']}" for s in batch)
        prompt = PROOF_PROMPT.format(lang_name=LANG_NAMES.get(a.lang, a.lang), glossary=glossary, segments=listing)
        for attempt in range(3):
            try:
                r = client.models.generate_content(model=a.model, contents=[f, prompt],
                        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1))
                data = json.loads(r.text)
                got = {int(x["id"]): x["text"].strip() for x in data["segments"]}
                missing = [s["id"] for s in batch if s["id"] not in got]
                if missing:
                    raise ValueError(f"Gemini dropped segments {missing}")
                fixed.update(got)
                unsure += data.get("unsure", [])
                break
            except Exception as e:
                print(f"  batch {b}: attempt {attempt + 1} failed: {e}", flush=True)
        print(f"  proofread {min(b + a.batch, len(segs))}/{len(segs)}", flush=True)
    client.files.delete(name=f.name)
    changed = 0
    for s in segs:
        if s["id"] in fixed:
            s["fixed"] = fixed[s["id"]]
            changed += norm_text(s["fixed"]) != norm_text(s["text"])
    json.dump(segs, open(seg_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_review(segs, unsure, work)
    print(f"Gemini corrected {changed}/{len(segs)} segments; {len(unsure)} unsure words -> {work / 'review.md'}")


def write_review(segs, unsure, work):
    lines = ["# Subtitle review", "", "## Unsure words (check these against the video)", ""]
    lines += [f"- [{u.get('id')}] {fmt(segs[int(u['id'])]['start'])} **{u.get('word')}**: {u.get('note', '')}"
              for u in unsure if str(u.get("id", "")).isdigit() and int(u["id"]) < len(segs)] or ["- none"]
    lines += ["", "## Changes Gemini made (Whisper -> Gemini)", ""]
    for s in segs:
        if "fixed" in s and norm_text(s["fixed"]) != norm_text(s["text"]):
            lines += [f"- [{s['id']}] {fmt(s['start'])}", f"  - W: {s['text']}", f"  - G: {s['fixed']}"]
    (work / "review.md").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- build
norm = lambda t: re.sub(r"[^\w]", "", t)
norm_text = lambda t: " ".join(norm(w) for w in t.split())


def fmt(sec):
    return f"{int(sec // 60)}:{sec % 60:05.2f}"


def align(orig, toks):
    """Give each corrected token a (start, end) from Whisper's word timings."""
    if not orig:
        return [(0, 0)] * len(toks)
    a, b = [norm(w["w"]) for w in orig], [norm(t) for t in toks]
    times = [None] * len(b)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if j1 == j2:
            continue
        if i1 == i2:  # inserted word: borrow the neighbour's start
            w = orig[min(i1, len(orig) - 1)]
            for j in range(j1, j2):
                times[j] = (w["s"], w["s"])
            continue
        s, e, n = orig[i1]["s"], orig[i2 - 1]["e"], j2 - j1
        for k, j in enumerate(range(j1, j2)):
            times[j] = (s + (e - s) * k / n, s + (e - s) * (k + 1) / n)
    return times


def chunk(tokens):
    cues, cur = [], []
    for tok in tokens:
        if cur:
            text = " ".join(t[0] for t in cur + [tok])
            curlen = len(" ".join(t[0] for t in cur))
            if tok[1] - cur[-1][2] > PAUSE or (curlen > 30 and re.search(r"[.?!:]$", cur[-1][0])):
                cues.append(cur); cur = []
            elif len(text) > MAXLINE * 2 - 4 or tok[2] - cur[0][1] > MAXDUR:
                cut = len(cur)  # forced break: back off to the last punctuation in the back 60%
                for k in range(len(cur) - 1, int(len(cur) * 0.4) - 1, -1):
                    if re.search(r"[,.:?!]$", cur[k][0]):
                        cut = k + 1; break
                cues.append(cur[:cut]); cur = cur[cut:]
        cur.append(tok)
    if cur:
        cues.append(cur)
    return [[c[0][1], c[-1][2], " ".join(t[0] for t in c)] for c in cues]


def split_lines(text):
    if len(text) <= MAXLINE:
        return [text]
    words, best, best_score = text.split(), [text], 1e9
    for i in range(1, len(words)):
        l1, l2 = " ".join(words[:i]), " ".join(words[i:])
        score = abs(len(l1) - len(l2)) - (12 if re.search(r"[,.:?!]$", words[i - 1]) else 0)
        score += 100 if max(len(l1), len(l2)) > MAXLINE else 0
        if score < best_score:
            best, best_score = [l1, l2], score
    return best


def ts(sec, sep=","):
    sec = max(sec, 0)
    h, m = int(sec // 3600), int(sec % 3600 // 60)
    s = sec - h * 3600 - m * 60
    return f"{h:02}:{m:02}:{int(s):02}{sep}{min(int(round((s - int(s)) * 1000)), 999):03}"


ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.601

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Arial,54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,1.5,2,140,140,64,{enc}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build(a):
    v, work, seg_path, base = paths(a.video, a.lang)
    segs = json.load(open(seg_path, encoding="utf-8"))
    rtl = a.lang in RTL_LANGS
    cues = []
    for s in segs:
        toks = s.get("fixed", s["text"]).split()
        cues += chunk([(t, st, en) for t, (st, en) in zip(toks, align(s["words"], toks))])
    cues.sort(key=lambda c: c[0])
    for i, c in enumerate(cues):  # min readable duration, no overlaps
        c[1] = max(c[1], c[0] + 0.8)
        if i + 1 < len(cues) and c[1] > cues[i + 1][0] - 0.04:
            c[1] = max(c[0] + 0.3, cues[i + 1][0] - 0.04)
    srt = []
    ass = [ASS_HEAD.format(enc=177 if a.lang == "he" else 178 if a.lang == "ar" else 1)]
    for i, (s, e, text) in enumerate(cues, 1):
        lines = [RLE + l + PDF if rtl else l for l in split_lines(text)]  # RTL marks stop mixed He/En from flipping
        srt.append(f"{i}\n{ts(s)} --> {ts(e)}\n" + "\n".join(lines) + "\n")
        ass.append(f"Dialogue: 0,{ts(s, '.')[1:-1]},{ts(e, '.')[1:-1]},Sub,,0,0,0,," + "\\N".join(lines) + "\n")
    Path(f"{base}.srt").write_text("\n".join(srt), encoding="utf-8-sig")
    Path(f"{base}.ass").write_text("".join(ass), encoding="utf-8")
    print(f"{len(cues)} cues -> {base}.srt / .ass")


# ---------------------------------------------------------------- burn
AUDIO_CHAIN = ("highpass=f=80,afftdn=nr=8:nf=-50:tn=1,equalizer=f=3000:t=q:w=1.2:g=2,"
               "equalizer=f=250:t=q:w=1:g=-1.5,acompressor=threshold=-22dB:ratio=2.5:attack=15:release=200:makeup=2")


def loudnorm_filter(v):
    r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-i", str(v), "-vn", "-af",
                        AUDIO_CHAIN + ",loudnorm=I=-16:TP=-1.5:LRA=7:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = json.loads(r.stderr[r.stderr.rfind("{"):r.stderr.rfind("}") + 1])
    return (f"{AUDIO_CHAIN},loudnorm=I=-16:TP=-1.5:LRA=7:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
            f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
            "aresample=48000")


def burn(a):
    v, work, _, base = paths(a.video, a.lang)
    ass = Path(f"{base}.ass")
    out = v.with_name(f"{v.stem} - {LANG_NAMES.get(a.lang, a.lang)} Subs.mp4")
    # ffmpeg's ass filter chokes on drive letters/quotes in paths, so render from a plain temp copy
    tmp = Path(tempfile.gettempdir()) / "ultimate_subs.ass"
    shutil.copy(ass, tmp)
    nvenc = "h264_nvenc" in subprocess.run([ffmpeg_bin(), "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    venc = ["-c:v", "h264_nvenc", "-preset", "p6", "-cq", "19", "-b:v", "0"] if nvenc else ["-c:v", "libx264", "-crf", "18", "-preset", "medium"]
    aenc = ["-af", loudnorm_filter(v), "-c:a", "aac", "-b:a", "256k"] if a.enhance_audio else ["-c:a", "copy"]
    cwd = os.getcwd(); os.chdir(tmp.parent)
    try:
        run([ffmpeg_bin(), "-v", "error", "-stats", "-y", "-i", str(v), "-vf", f"ass={tmp.name}", *venc, *aenc,
             "-movflags", "+faststart", str(out)])
    finally:
        os.chdir(cwd)
    print(f"-> {out}")


def selftest(a):
    """Full chain on the bundled 15 s sample: proves ffmpeg, Whisper, Gemini, libass and the encoder all work here."""
    sample = Path(__file__).resolve().parent.parent / "assets" / "sample.mp4"
    work = Path.home() / ".ultimate-subs-maker" / "selftest"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    shutil.copy(sample, work / "sample.mp4")
    a.video, a.lang, a.enhance_audio = str(work / "sample.mp4"), "he", True
    a.glossary = a.glossary or "ChatGPT, MCP"
    transcribe(a)
    has_key = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    if has_key:
        proofread(a)
    build(a)
    burn(a)
    srt = (work / "sample.he.srt").read_text(encoding="utf-8-sig")
    out = work / "sample - Hebrew Subs.mp4"
    ok = srt.count("-->") >= 2 and out.exists() and out.stat().st_size > 100_000
    print("\n" + srt.replace(RLE, "").replace(PDF, "")[:600])
    print(f"SELFTEST {'PASS' if ok else 'FAIL'}: Whisper + {'Gemini' if has_key else 'NO Gemini (key missing)'} + burn"
          f" -> {out}")
    sys.exit(0 if ok and has_key else 1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["transcribe", "proofread", "build", "burn", "all", "selftest", "_gputest"])
    p.add_argument("video", nargs="?", default="")
    p.add_argument("--lang", default="he")
    p.add_argument("--model", default="gemini-3.8-flash", help="Gemini model for proofreading")
    p.add_argument("--whisper-model", default=None)
    p.add_argument("--glossary", default="", help="comma-separated names/terms that appear in the video")
    p.add_argument("--batch", type=int, default=60, help="segments per Gemini request")
    p.add_argument("--enhance-audio", action="store_true", help="burn: clean up + normalise audio to -16 LUFS")
    a = p.parse_args()
    if a.stage == "_gputest":
        return _gputest(a.video)
    load_env()
    if a.stage == "selftest":
        return selftest(a)
    if a.stage in ("transcribe", "all"):
        transcribe(a)
    if a.stage in ("proofread", "all"):
        proofread(a)
    if a.stage in ("build", "all"):
        build(a)
    if a.stage == "burn":
        burn(a)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
