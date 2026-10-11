# Why Whisper + Gemini

## The test

One real lesson video: 13:07, Hebrew speech with English tech terms (Claude, ChatGPT, MCP, Seedance, Always Allow),
screen recording with a talking-head bubble. Both engines got the full video.

| | Whisper (`ivrit-ai/whisper-large-v3-ct2`, local RTX 3090) | Gemini 3.8 Flash (video in, subtitles out) |
|---|---|---|
| Timing | Word-level, in sync from start to finish | **Drifts.** Its last cue ends at 10:54 on a 13:07 video, about 80 s early by minute 9 |
| Hebrew | Very good, a few mishearings | Very good |
| English terms and UI labels | Misses some ("Sedent 2", "צ'אט gpt", "All Ways Allow") | Spells them right because it sees the screen |
| Cost and speed | Free, about 2 minutes | One API call, a few minutes |

Neither is enough alone. Subtitles that are out of sync are useless, so timing must come from Whisper. Gemini fixes
the words Whisper can't know.

## How they are combined

1. **Whisper** transcribes with `word_timestamps=True` and VAD. Each segment keeps its words with start/end times.
2. **Gemini** gets a small proxy of the video (720p, 2 fps, mono audio: fast upload, on-screen text still readable)
   plus the numbered segments with their times. It may only change the words of each segment, never the ids, the
   order or the timing. It lists words it is still unsure of. Batches of 60 segments; if a batch comes back missing
   segments it is retried, and if it keeps failing those segments keep Whisper's text.
3. **Alignment**: the corrected words are matched back to Whisper's words with a sequence diff. Unchanged and replaced
   words take the original timings (spread evenly across a replaced span); inserted words borrow the neighbour's time.
   So the timing stays Whisper's even when Gemini rewrites a phrase.
4. **Claude reviews** `review.md` (every Whisper→Gemini change and the unsure words). Both engines can mishear the same
   word, so a human-like pass catches what is left. Edits go into the `fixed` field of `segments.json`.
5. **Cues**: at most 2 lines × 42 characters and 6.5 s. Break on pauses over 0.6 s or at sentence ends, back off to
   the nearest comma when forced, minimum 0.8 s, no overlaps.

## Hebrew (RTL) details

- Every subtitle line is wrapped in RLE (U+202B) ... PDF (U+202C). Without it, a line that starts or ends with an
  English word or a number is laid out left-to-right and the punctuation jumps to the wrong side.
- SRT is written as UTF-8 with BOM (some players need it). The ASS style uses encoding 177 (Hebrew).
- Burning uses the ASS file through libass, which handles the bidi correctly with these marks. Always check one frame
  of a mixed Hebrew/English line before delivering.

## Audio (optional, `--enhance-audio`)

Gentle, for voice-over and screen recordings:
`highpass 80 Hz → afftdn (light, nr=8) → +2 dB at 3 kHz (presence) → -1.5 dB at 250 Hz (mud) → compressor 2.5:1 →
two-pass loudnorm to -16 LUFS / -1.5 dBTP / LRA 7`. Measured on the test video: -18.1 LUFS before, -16.1 after.
