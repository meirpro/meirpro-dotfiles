#!/usr/bin/env python3
"""Voice notes that switch between Hebrew and English mid-sentence: no one model hears both well, so two listen.

For each window of a note this prints three lines:
  he   the ivrit.ai Hebrew model at normal speed: the Hebrew, and often the English words in it
  he~  the same model on the audio slowed to 0.85: a word that differs between the two is uncertain
  en   an English-only model: whole English sentences the Hebrew model skips or garbles. Where the speaker talks
       Hebrew it still writes English, and that English is INVENTED: use this line only for English phrases

Merge them by hand: meaning from `he`, English wording from `en` where it is a plain phrase that fits.
"(repeats)" marks a line where the model got stuck on a phrase: leave it out.

  python transcribe_mixed.py note1.opus note2.opus [--no-english]
"""
import argparse
import os
import re
import subprocess
import warnings

import numpy as np

warnings.filterwarnings("ignore")
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
os.environ["HF_HUB_OFFLINE"] = "1"

SR = 16000
SLOW = 0.85
MODELS = os.path.expanduser("~/.local/share/hebrew-stt/models")
HEBREW = f"{MODELS}/ivrit-whisper-large-v3-turbo"
ENGLISH = f"{MODELS}/distil-large-v3.5"


def load(path, tempo=1.0):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-af", f"atempo={tempo}", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
        check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def cut(a, most):
    """Windows of at most `most` seconds, each ended at the quietest 0.3 s it can be: never mid-word."""
    out, at, step, least = [], 0, int(0.1 * SR), most / 2
    while len(a) - at > most * SR:
        spots = range(at + int(least * SR), at + int(most * SR), step)
        level = [float(np.abs(a[s - step: s + 2 * step]).mean()) for s in spots]
        end = spots[int(np.argmin(level))]
        out.append((at, end))
        at = end
    return [*out, (at, len(a))]


def stuck(text):
    """The model repeating itself: a run of 1 to 4 words said four times or more in a row."""
    words = re.sub(r"[^\w\s'\u0590-\u05ff]", "", text.lower()).split()
    for n in range(1, 5):
        for i in range(len(words) - 4 * n + 1):
            run = words[i:i + n]
            if all(words[i + k * n:i + (k + 1) * n] == run for k in range(4)):
                return True
    return False


def listen(model_dir, language, clips):
    """Each clip's text. Clips stay under 30 s, so no long-form decoding is needed (it fails on the Mac's GPU)."""
    import torch
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    dev, kind = ("mps", torch.float16) if torch.backends.mps.is_available() else ("cpu", torch.float32)
    proc = AutoProcessor.from_pretrained(model_dir)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(model_dir, dtype=kind).to(dev)
    out = []
    for i in range(0, len(clips), 8):
        feats = proc(clips[i:i + 8], sampling_rate=SR, return_tensors="pt").input_features
        ids = model.generate(feats.to(dev, kind), language=language, task="transcribe", max_new_tokens=400)
        out += [t.strip() for t in proc.batch_decode(ids, skip_special_tokens=True)]
    del model
    if dev == "mps":
        torch.mps.empty_cache()
    return [f"{t}  (repeats)" if stuck(t) else t for t in out]


def main():
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("audio", nargs="+")
    args.add_argument("--no-english", action="store_true", help="only the Hebrew model, twice")
    args.add_argument("--window", type=float, default=12.0, help="longest piece, in seconds (12; at most 24): long ones lose the language spoken less")
    args = args.parse_args()

    rows, normal, slow = [], [], []
    for path in args.audio:
        a, b = load(path), load(path, SLOW)
        # Cut once, so the lines are about the same words; short enough to stay under 30 s when slowed.
        for s, e in cut(a, min(args.window, 24.0)):
            rows.append((path, s / SR, e / SR))
            normal.append(a[s:e])
            slow.append(b[int(s / SLOW):int(e / SLOW)])
    lines = {"he": listen(HEBREW, "hebrew", normal), "he~": listen(HEBREW, "hebrew", slow)}
    if not args.no_english:
        if os.path.isdir(ENGLISH):
            lines["en"] = listen(ENGLISH, "english", normal)
        else:
            print(f"(no English-only model at {ENGLISH}: see SKILL.md to fetch it)")

    shown = None
    for i, (path, s, e) in enumerate(rows):
        if path != shown:
            print(f"\n== {os.path.basename(path)}")
            shown = path
        print(f"[{s:5.1f}-{e:5.1f}]")
        for name, said in lines.items():
            print(f"  {name:<3} {said[i]}")


if __name__ == "__main__":
    main()
