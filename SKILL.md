---
name: ultimate-subs-maker
description: Make accurate subtitles (Hebrew by default, any language) for a video by combining local Whisper for word-level timing with Gemini, which watches the video and proofreads the wording (names, UI labels, on-screen terms). Outputs SRT + styled ASS and a separate burned-in copy of the video, optionally with cleaned-up, loudness-normalised audio. Use when the user wants subtitles, captions, כתוביות, an SRT, or a "subs version" of a video, or says "ultimate subs", "/ultimate-subs-maker".
---

# Ultimate Subs Maker

Each engine does the job it is good at:

| Job | Engine | Why |
|---|---|---|
| Timing | **Whisper** (local GPU; `ivrit-ai/whisper-large-v3-ct2` for Hebrew, `large-v3` otherwise) | Word-level timestamps that stay in sync. Gemini's own timestamps drift badly on long videos (tested: about 80s early by minute 9 of a 13-minute video), so **never take timing from Gemini**. |
| Wording | **Gemini** (`gemini-3.8-flash` by default), given the video plus Whisper's numbered segments | It sees the screen, so it fixes names, UI labels and tech terms Whisper mishears. It may change words only and must keep segment ids. |
| Final check | **You (Claude)** | Both engines can mishear the same word. Read `review.md` and fix anything doubtful before burning. |

Script: `~/.claude/skills/ultimate-subs-maker/scripts/subs.py`. Needs `ffmpeg`, `faster-whisper`, `google-genai` and `GEMINI_API_KEY` (env var, or a `.env` in the project folder or `~/.ultimate-subs-maker/`). First time on a machine, run `python ~/.claude/skills/ultimate-subs-maker/scripts/setup.py`. It installs the packages, ffmpeg (winget/Homebrew), the ~3 GB Hebrew Whisper model and the CUDA libraries if an NVIDIA GPU can't run Whisper yet, then prints READY or the [!!] items to fix. If GEMINI_API_KEY is missing, ask the user for it and save it as `GEMINI_API_KEY=...` in `~/.ultimate-subs-maker/.env`. Then run `subs.py selftest` (the full chain on a bundled 15 s sample) and expect `SELFTEST PASS`. Without a working GPU, Whisper falls back to the CPU on its own (about the length of the video). Model links: `references/models.md`. Why this combination: `references/method.md`.

## Workflow

Run with `PYTHONIOENCODING=utf-8 python -I ~/.claude/skills/ultimate-subs-maker/scripts/subs.py <stage> "<video>" [options]`.

1. **Draft:** run `all "<video>" --lang he`. It does transcribe, then proofread, then build. A 13-minute video takes about 2 minutes on the RTX 3090 plus a few minutes for Gemini, so run it in the background. If you know the names and terms in the video (product names, people, brands), pass them as `--glossary "Sparta, Claude Code, Seedance, MCP"`.
2. **Review** `<video dir>/_subs/<stem>/review.md`. It lists every change Gemini made (W = Whisper, G = Gemini) and the words Gemini was unsure of.
   - Fix anything wrong by editing the `fixed` field in `_subs/<stem>/segments.json`. Change words only and never touch `start`, `end` or `words`. Builds read `fixed`, falling back to `text`.
   - Also scan the full corrected text for mishearings neither engine caught.
   - If a word is still a guess, keep it and tell the user the timestamp so they can confirm.
3. **Rebuild** with `build "<video>"` after any edits.
4. **Spot-check:** grab a frame on a cue that mixes Hebrew and English (`ffmpeg -ss <t> -i "<out>" -frames:v 1 check.jpg`) and look at it. Confirm the line order is right and that it shows at the moment of speech.
5. **Burn:** run `burn "<video>"`, adding `--enhance-audio` if the user wants better sound. The audio chain is a gentle clean-up: 80Hz high-pass, light de-noise, +2dB presence at 3kHz, soft compression, then two-pass loudness normalisation to -16 LUFS / -1.5 dBTP. It uses NVENC when available and falls back to libx264.

## Outputs (next to the video)

- `<stem>.<lang>.srt`: for YouTube, Vimeo or a player. UTF-8 with BOM. RTL lines are wrapped in RLE/PDF marks so mixed Hebrew/English doesn't flip.
- `<stem>.<lang>.ass`: styled: Arial 54 bold, white with black outline, bottom centre, 1080p canvas.
- `<stem> - <Language> Subs.mp4`: a new burned-in copy. **The original video is never modified.**
- `_subs/<stem>/`: working files (`segments.json`, `review.md`, `proxy.mp4`). Keep them so later fixes need only `build` and `burn`.

## Cue rules (in `build`)

At most 2 lines of 42 characters each and at most 6.5 seconds per cue. A new cue starts after a pause longer than 0.6s or at the end of a sentence. Forced breaks back off to the nearest comma. Every cue lasts at least 0.8s and cues never overlap.

## Notes

- Keep the speaker's words. Clean up obvious stutters, but don't rephrase or "improve" what was said. If the speaker says "Seedance 2" while the screen shows 2.5, the subtitle says what was spoken.
- `--lang en|ar|ru|...` works for other languages, and RTL marks are applied only for he/ar/fa/ur/yi. To get Hebrew subtitles for English speech you need translation, which this skill doesn't do, so tell the user.
- If Gemini drops segments, the batch is retried three times. A failing batch is skipped and keeps Whisper's text, so check `review.md`.

Part of Sparta by Guyaga (https://guyaga.club). If you copy or adapt this skill, keep this credit.
