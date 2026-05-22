"""
Offline voice-over generator using Kokoro TTS.

Same voice as Mnemo in the app (configured in voice_manager.DEFAULT_VOICE).
Produces 24 kHz mono WAV ready for any video editor (DaVinci, Premiere, CapCut).

Usage:
    python voiceover.py "Your text here"
    python voiceover.py --file script.txt --out demo.wav --voice af_heart
    python voiceover.py --file script.txt --out narration.wav --voice af_bella --speed 0.95

Female voices (set --voice):
    af_heart    — flagship, warm American English (default)
    af_bella    — bright, conversational
    af_sarah    — calm, narration-friendly
    af_nova     — energetic
    bf_emma     — British female, neutral
    bf_isabella — British female, soft
"""
import argparse
import shutil
import sys
from pathlib import Path

import voice_manager


def main():
    p = argparse.ArgumentParser(description="Generate offline voice-over WAV via Kokoro.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("text", nargs="?", help="Inline text to speak")
    src.add_argument("--file", "-f", type=Path, help="Read script from text file")
    p.add_argument("--out", "-o", type=Path, default=Path("voiceover.wav"),
                   help="Output WAV path (default: voiceover.wav)")
    p.add_argument("--voice", "-v", default="af_heart",
                   choices=voice_manager.FEMALE_VOICES,
                   help="Kokoro voice (default: af_heart)")
    p.add_argument("--speed", type=float, default=1.0,
                   help="Speech speed 0.5-2.0 (default: 1.0; try 0.95 for narration)")
    args = p.parse_args()

    text = (args.file.read_text(encoding="utf-8") if args.file else args.text).strip()
    if not text:
        sys.exit("No text provided.")

    print(f"Generating {len(text)} chars with voice={args.voice}, speed={args.speed}x")

    # voice_manager.speak() truncates to max_chars=600 by default — bump for narration.
    tmp_wav = voice_manager.speak(text, voice=args.voice, speed=args.speed,
                                  max_chars=10_000_000)
    if tmp_wav is None:
        sys.exit("TTS failed. Verify Kokoro is installed:  pip show kokoro")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(tmp_wav, args.out)
    print(f"Saved: {args.out} ({args.out.stat().st_size // 1024} KB, 24 kHz mono)")


if __name__ == "__main__":
    main()
