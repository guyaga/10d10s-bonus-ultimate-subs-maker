# Ultimate Subs Maker: a Claude Code skill

**Hebrew subtitles that are in sync and spelled right. Whisper sets the timing, Gemini watches the video and fixes the
words, Claude checks what's left.**

![cover](assets/cover.jpg)

Whisper times every word but mishears names and tech terms. Gemini reads the screen and spells them right, but its own
timestamps drift (in our test, 80 seconds off by minute 9 of a 13-minute video). This skill uses each one for what it
does best:

1. **Whisper** (the ivrit.ai Hebrew model, on your GPU) transcribes with a timestamp for every word
2. **Gemini** watches the video with the transcript and fixes only the wording: product names, UI labels, English terms,
   punctuation. It never touches the timing
3. **The corrected words snap back onto Whisper's timings**, so nothing drifts
4. **Claude reviews** a change report and the words Gemini was unsure of, before anything is burned
5. **Cues** of up to 2 lines × 42 characters, with RTL marks so mixed Hebrew/English lines never flip
6. **Output**: SRT for YouTube/Vimeo, a styled ASS, and a new copy of the video with the subtitles burned in. Optional
   audio clean-up to -16 LUFS. The original video is never touched

> כתוביות בעברית שמסונכרנות ומאויתות נכון. Whisper עם המודל העברי של ivrit.ai נותן תזמון לכל מילה, Gemini צופה בסרטון
> ומתקן את הניסוח (שמות, כפתורים, מונחים באנגלית) בלי לגעת בתזמון, ו-Claude עובר על השינויים לפני הצריבה. בסוף
> מקבלים SRT, קובץ ASS מעוצב ועותק חדש של הסרטון עם הכתוביות צרובות, ואם רוצים גם סאונד משופר.

## Install

```
Install the ultimate-subs-maker skill from https://github.com/guyaga/10d10s-bonus-ultimate-subs-maker by cloning it to
~/.claude/skills/ultimate-subs-maker, then run python ~/.claude/skills/ultimate-subs-maker/scripts/setup.py (it installs
faster-whisper and google-genai and downloads the Hebrew Whisper model, about 3 GB) and show me its report: ffmpeg,
GPU, and whether I have GEMINI_API_KEY.
```

Then just ask: *"Make Hebrew subtitles for D:\Videos\lesson.mp4"*.

Keys (env var, or a `.env` in the project folder or in `~/.ultimate-subs-maker`):
- `GEMINI_API_KEY`: from [Google AI Studio](https://aistudio.google.com/apikey). Used for proofreading only

Tools: ffmpeg, Python 3.10+, git. An NVIDIA GPU is recommended. It also runs on CPU and Mac, just slower.

## The model

The Hebrew model is [ivrit-ai/whisper-large-v3-ct2](https://huggingface.co/ivrit-ai/whisper-large-v3-ct2) (about 3 GB,
too big for GitHub). `setup.py` downloads it once. For other languages (`--lang en`, `ar`, ...) it uses
[faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3). See `references/models.md`.

## What it costs

Whisper runs locally for free. Gemini proofreading of a 13-minute video is one upload plus one or two calls on
Gemini Flash, a few cents.

## The scripts

| Script | What it does |
|---|---|
| `scripts/setup.py` | one-time install, model download, and a report |
| `scripts/subs.py transcribe` | Whisper with word timestamps → `_subs/<video>/segments.json` |
| `scripts/subs.py proofread` | Gemini watches a light proxy of the video and fixes the words → `review.md` |
| `scripts/subs.py build` | aligns the words to the timings and splits cues → `.srt` + `.ass` |
| `scripts/subs.py burn` | new copy with burned subtitles (NVENC or x264), `--enhance-audio` for better sound |
| `scripts/subs.py all` | transcribe + proofread + build, then stop for review |

Why the combination works, the test numbers, and the Hebrew RTL details: `references/method.md`.

Course bonus for 10 Days 10 Skills · Sparta by Guyaga.
