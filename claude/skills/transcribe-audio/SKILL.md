---
name: transcribe-audio
description: This skill should be used when the user shares a local audio file (WhatsApp voice notes, .opus, .m4a, .mp3, .wav, voice memos) and wants to know what it says — "listen to this", "transcribe this", "what does this recording say". Runs a locally-cached Whisper model fully offline via the bundled script; no API, no upload.
---

# Transcribe Audio

## Overview

Transcribe local audio files to text with Whisper loaded through
HuggingFace `transformers` — fully offline once the weights are on disk.
The Read tool cannot open audio files at all; this skill is the working path.

## Quick Start

```bash
PY=$HOME/.local/share/hebrew-stt/.venv/bin/python
$PY ~/.claude/skills/transcribe-audio/scripts/transcribe_audio.py "/path/to/audio.opus"
# Force a language (helps accented/multilingual speech):
$PY ~/.claude/skills/transcribe-audio/scripts/transcribe_audio.py "/path/to/audio.opus" --language english
# HEBREW: use the ivrit.ai fine-tune, already on disk — far better than stock:
$PY ~/.claude/skills/transcribe-audio/scripts/transcribe_audio.py "/path/to/audio.m4a" \
  --language hebrew --model $HOME/.local/share/hebrew-stt/models/ivrit-whisper-large-v3-turbo
# HEBREW AND ENGLISH MIXED: two models side by side, several notes at once (~8x real time):
$PY ~/.claude/skills/transcribe-audio/scripts/transcribe_mixed.py note1.opus note2.opus
```

The interpreter matters: the script needs `torch` + `transformers` +
`soundfile`; `ffmpeg` must be on PATH (installed).

**Everything lives in `~/.local/share/hebrew-stt/`, never `~/.cache`.** On
2026-10-07 both the old OmniVoice venv and the whole HuggingFace cache under
`~/.cache` were found gone — a cache folder is exactly what cleanup tools
empty. The venv and the models now sit together in the durable folder.

Rebuild the venv byte-for-byte from the lock beside this file — Python 3.12,
because the system Python is 3.14 and torch wheels lag:

```bash
D=~/.local/share/hebrew-stt; mkdir -p $D && cd $D && uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python ~/.claude/skills/transcribe-audio/requirements.lock.txt
```

(`requirements.lock.txt`: torch 2.14.1 with MPS, transformers 5.19.0 — the
set the Hebrew model was tested with.)

**Models on disk** (plain directories — pass the path as `--model`):

- `~/.local/share/hebrew-stt/models/ivrit-whisper-large-v3-turbo` — `ivrit-ai/whisper-large-v3-turbo`,
  3.2 GB. For Hebrew speech. Tested on a Torah Or shiur: clean, punctuated
  Hebrew; ~16 s for a 60 s clip including model load. Slips on Chassidic
  terms ("והדימור הזקן" for "ואדמו"ר הזקן"). In a batch with the model
  loaded once: ~9.5x real time. Re-download (the curl recipe below, repo
  `ivrit-ai/whisper-large-v3-turbo`) into that same directory if it is lost.
  No off-machine copy is kept yet.
- `~/.local/share/hebrew-stt/models/whisper-large-v3-turbo` — the stock
  `openai/whisper-large-v3-turbo`, back on disk. The script defaults to this
  directory when it exists; only without it does it fall back to the hub id,
  which fails offline with "couldn't connect to huggingface.co" (hit
  2026-11-02 before the default pointed here). English WhatsApp video:
  `ffmpeg -i in.mp4 -vn -ac 1 -ar 16000 audio.wav` first, then transcribe.

- `~/.local/share/hebrew-stt/models/distil-large-v3.5` — `distil-whisper/distil-large-v3.5` (MIT), 3 GB,
  English ONLY. For the English half of mixed notes (`transcribe_mixed.py`); not a replacement for the stock model
  on plain English until compared. Fetched with the curl recipe below, 2026-12-29.

## Environment discovery — don't repeat these dead ends

- `pip list | grep whisper` finding nothing does NOT mean Whisper is
  unavailable. The `transformers` ASR pipeline loads Whisper weights
  directly — the `openai-whisper` / `faster-whisper` packages are separate
  products and their absence is meaningless. Check for `transformers` +
  cached weights instead: `ls ~/.cache/huggingface/hub/ | grep -i whisper`.
- macOS 26 has no CLI speech-to-text; Shortcuts' "Transcribe Audio" action
  exists but is interactive. Don't burn time hunting for a built-in.

## Handling the output

- **Long recordings (10+ minutes, with silences): find the speech first, transcribe only that, in batches.**
  A 28-minute meeting (2026-12-24) had minutes of silence, and every pass over the whole file filled them with
  the same phrase repeated ("תודה רבה…"). Cutting by level in the voice band, joining across gaps up to 1.2 s
  into windows of 26 s at most, and running `model.generate` on 8 windows at a time took 28 s per pass and
  invented almost nothing. Two or three passes with different clean-ups then show which words are certain;
  re-listen to the rest in 8-20 s windows, normal and at 0.82 speed.
- **transformers 5.19 on the Mac's GPU, two traps.** Sequential long-form decoding (`temperature` ladder, or
  audio over 30 s in one call), and any call that returns a dict, fails with `'EncoderDecoderCache' object has
  no attribute 'layers'`: cut the windows yourself. And `return_token_timestamps` on a batch of 8 keeps every
  attention map: it grew to 69 GB and filled the disk with swap. Use the segment times instead.
- **Who is speaking, offline, with no speaker model:** average Whisper encoder layers 4, 10 and 16 over 2 s
  windows and fit a small logistic regression on labelled voice notes of each person. It was over 99% right on
  notes it hadn't heard, and it carried over to a room recording. Loudness alone would have misled.
- **Voice notes that mix Hebrew and English: `transcribe_mixed.py`, then merge by hand.** No one model hears both
  well. Compared 2026-12-29 on two notes that switch mid-sentence:

  | Model | Hebrew | English |
  |---|---|---|
  | ivrit, `hebrew` | right, but for slang | loose words usually kept; whole sentences garbled into Hebrew letters or skipped |
  | distil-large-v3.5, English only | **invented** English, fluent and wrong | whole sentences right, some that ivrit lost |
  | stock turbo, `english` | loosely translated, or "..." | loose words right, sentences dropped |

  So: the meaning from `he`, the English wording from `en`, and only where it is a plain phrase that fits what
  is said round it. English that appears in `en` alone, over a stretch `he` reads as sensible Hebrew, is made up.
  Hebrew letters that make no word are often English heard by sound: say them aloud ("ודאבר" is "whatever").
  A word that differs between `he` and `he~` (slowed) is uncertain: say so, don't pick one.
- **Short pieces, 12 s, not 24.** On the same notes, pieces of up to 24 s lost a whole English sentence at the start
  of a Hebrew stretch, in both readings; cut at 12 s it came back. It is the script's default (`--window`).
- **A forced `--language` TRANSLATES foreign words instead of transcribing them.** Observed 2026-10-26 checking a
  French-accented robot's lines: with `language=english`, "Très cool!" came back as "Very cool!" every time, so two
  good takes were re-recorded for nothing. Before calling a mixed-language take wrong, transcribe it again with the
  other language (`french`): it came back "Très cool!". Same risk for any loanword phrase (voilà, mon ami).
- **One phrase or one letter repeated to the end ("I don't know, I don't know…", "codifyyyyy") means the language
  switched there.** On mixed notes (2026-12-29) an English pass looped exactly where the Hebrew began, and the ivrit
  model once did the same where English began. Cut that stretch into 10-14 s pieces and run the ivrit model on each:
  the lost half came back whole. Load the model once for all the notes (seven notes, about 10 s each time).
- **Spoken numbers are unreliable.** Whisper garbles digits routinely
  ("335" ↔ "339", "1,005" ↔ "1,017"). Flag every number in a transcript as
  needing confirmation by ear before anyone acts on it.
- **Hebrew/Yiddish loanwords in English speech** come out mangled
  ("kachad", "davening" may survive; sefer names usually don't). Reconstruct
  from context and say so, don't present the raw form as fact.
- **Short punctuation-only output ("!!!", "you!") is hallucination, not
  transcription.** The script warns when it detects this. It means Whisper
  failed on that audio (accent, distortion, music, crosstalk) — NOT that the
  file is silent (the script prints mean dB; normal speech is ~-15 to -25dB).
  Escalation path, in order:
  1. Re-run with `--language <spoken language>` (try `english`, `hebrew`,
     `yiddish` as appropriate).
  2. Re-run with `--robust` — enables the anti-hallucination recipe
     (temperature fallback, `condition_on_prev_tokens=False`, thresholds)
     and 20s chunking with per-chunk output.
  3. **Look at the audio with a spectrogram** — Claude can't listen but CAN
     read a spectrogram image, and speech (dense vertical syllable
     striations with pauses, energy under ~10kHz) vs music vs silence are
     visually unmistakable:
     `ffmpeg -i in.opus -lavfi "showspectrumpic=s=1200x400:legend=1" spec.png`
     then Read the PNG. This settles "is the file even speech?" decisively
     before burning more model attempts.
  4. Escalate the model: `--model openai/whisper-large-v3` (the full
     non-distilled model, ~3GB first download, noticeably more robust than
     turbo on accented/unclear speech). Turbo's distilled decoder can
     collapse to '!!!' on audio the full model handles.
  5. If still empty, tell the user which file failed and what the
     spectrogram showed, and ask what's in it (speaker, language) rather
     than silently dropping it — partial results from some files ≠ all
     files handled.

  Observed 2026-07-08 (4 WhatsApp voice notes, same sender/day): the root
  cause of the '!!!' files was **clipping** — `ffmpeg -af volumedetect`
  showed `max_volume: 0.0 dB` (full-scale = mic overload), and the zoomed
  spectrogram showed broadband splatter to 10kHz + overload harmonics
  instead of clean voiced-speech striations. Humans parse clipped speech;
  Whisper (any size) doesn't. Outcome matrix from that session:
  - Full large-v3 **rescued the skipped opening** of a partly-degraded
    file that turbo had silently truncated (turbo returned only the tail
    with a "did not predict an ending timestamp" warning). A mid-sentence
    transcript start = re-run with large-v3, there's likely more audio.
  - Fully-clipped files stayed unrecoverable by EVERYTHING: both models,
    language forcing (en/he/yi), --robust chunking, 0.5x/0.8x tempo,
    pitch-shift, task=translate, and ffmpeg `adeclip` + band-limit +
    `speechnorm`. When max_volume is 0.0dB and large-v3 still returns
    punctuation, stop burning compute — ask the human to listen, or get a
    cleaner copy from the sender.
  - Partial rescue matters: transcribe every file and compare — clipping
    is per-file, and cross-corroborating a clean file's numbers against a
    second model run catches digit garbling.

- **HuggingFace downloads via Python can stall or die while the network is
  fine.** Observed 2026-07-08: `snapshot_download` sat at 4.4MB for 40+
  minutes, and in a background shell died with `httpx.ConnectError: Bad
file descriptor` — while a plain `curl` to the same host ran at 2MB/s.
  Diagnose with a ranged curl
  (`curl -sL -o /dev/null -w "%{speed_download} B/s" -r 0-2097151
https://huggingface.co/<repo>/resolve/main/model.safetensors`); if that's
  fast, skip the Python downloader entirely and curl the files into a plain
  directory, then pass it as `--model <dir>`:

  ```bash
  D=~/.cache/whisper-large-v3-local; mkdir -p $D
  B="https://huggingface.co/openai/whisper-large-v3/resolve/main"
  for f in config.json generation_config.json preprocessor_config.json \
           tokenizer.json tokenizer_config.json special_tokens_map.json \
           vocab.json merges.txt normalizer.json added_tokens.json; do
    curl -sL -o "$D/$f" "$B/$f" &
  done; wait
  curl -sL -C - -o "$D/model.safetensors" "$B/model.safetensors"  # ~3GB, resumable
  ```

  `transformers` loads a local directory path exactly like a hub id, so
  `--model $D` just works. (That directory was gone by 2026-10-07 — re-run
  the recipe if you need the full large-v3.)

## Self-upgrade rule

**This skill maintains itself.** After every real transcription session,
if anything was learned that would have saved time — a new failure mode, a
better flag/recipe, an environment change (venv moved, model re-downloaded,
new machine), a format quirk — edit this SKILL.md and/or
`scripts/transcribe_audio.py` immediately, in the same session, while the
context is fresh. Concretely:

- New Whisper failure mode observed → add it to "Handling the output" with
  the symptom and the fix that worked.
- Recipe/flag that rescued a bad transcription → fold it into the script as
  an option (or the default if strictly better), not just prose.
- Known-good interpreter path changed → update Quick Start.
- Something documented here turned out wrong → fix it, don't append a
  correction below the stale claim.

Keep the file lean while doing this: fold lessons into the existing
sections, prune anything obsolete. The goal is that the next session runs
one command and hits zero of the potholes this session hit.
