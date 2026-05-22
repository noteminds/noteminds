"""
Voice pipeline — both components run on CPU, zero GPU usage.

STT: OpenAI Whisper base (74 MB) — transcribes any language
TTS: Kokoro (82 MB) — high-quality female voice (af_heart / af_bella)

Fallback chain:
  TTS: kokoro → pyttsx3 (system voice) → silent (return None)
  STT: whisper → raise clear error
"""
import json
import os
import re
import tempfile
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

# Rotate generated TTS .wav files so we never accumulate more than _AUDIO_HISTORY
# clips on disk — the oldest is deleted whenever a new clip is produced. Five is
# enough to scroll back through a recent burst of replies without filling up the
# temp directory or surprising the user with a folder of audio files.
_AUDIO_HISTORY: deque = deque(maxlen=5)


def _rotate_audio(path: Optional[str]):
    """Track a freshly-generated TTS file. When the deque hits maxlen=5 and a
    new file is added, the deque drops the oldest entry; we unlink that file
    here so it doesn't survive on disk."""
    if not path:
        return
    if len(_AUDIO_HISTORY) == _AUDIO_HISTORY.maxlen:
        oldest = _AUDIO_HISTORY[0]
        if oldest and oldest != path:
            try:
                os.unlink(oldest)
            except OSError:
                pass
    _AUDIO_HISTORY.append(path)

# Ensure ffmpeg is on PATH so OpenAI Whisper can decode audio.
# Whisper shells out to `ffmpeg.exe` via subprocess; on Windows the system
# ffmpeg is rarely installed, so we use the bundled imageio-ffmpeg binary.
try:
    import imageio_ffmpeg
    _ffmpeg_dir = os.path.dirname(imageio_ffmpeg.get_ffmpeg_exe())
    if _ffmpeg_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = _ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
except ImportError:
    pass  # If imageio-ffmpeg is missing, Whisper will fail with a clearer error.

# ── STT — Whisper ─────────────────────────────────────────────────────────────
#
# Backend chain:
#   1. faster-whisper on CUDA (CTranslate2)  — 5-10x faster than openai-whisper,
#      ~150 MB VRAM for `base` in float16. Same model weights, same quality.
#   2. faster-whisper on CPU (int8)           — still 2-4x faster than openai
#      on CPU, no GPU required.
#   3. openai-whisper on CPU                  — last-resort fallback if
#      faster-whisper isn't installed.

_whisper_model = None
_whisper_backend = None  # "faster-cuda" | "faster-cpu" | "openai-cpu"
WHISPER_MODEL_SIZE = os.environ.get("WHISPER_MODEL", "base")  # tiny/base/small
# Allow forcing CPU when VRAM is tight (Gemma + Whisper on a 6 GB laptop GPU
# is borderline for `small`; `base` fits comfortably).
WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", "auto")  # auto | cuda | cpu


def _try_load_faster_whisper():
    """Try CUDA then CPU. Returns (model, backend_name) or (None, None)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None, None

    want_cuda = WHISPER_DEVICE in ("auto", "cuda")
    if want_cuda:
        try:
            print(f"Loading faster-whisper {WHISPER_MODEL_SIZE} on CUDA (float16)...")
            m = WhisperModel(WHISPER_MODEL_SIZE, device="cuda", compute_type="float16")
            print("faster-whisper ready (CUDA).")
            return m, "faster-cuda"
        except Exception as e:
            print(f"faster-whisper CUDA failed ({e}); falling back to CPU.")
    try:
        print(f"Loading faster-whisper {WHISPER_MODEL_SIZE} on CPU (int8)...")
        m = WhisperModel(WHISPER_MODEL_SIZE, device="cpu", compute_type="int8")
        print("faster-whisper ready (CPU int8).")
        return m, "faster-cpu"
    except Exception as e:
        print(f"faster-whisper CPU failed ({e}).")
        return None, None


def load_whisper():
    global _whisper_model, _whisper_backend
    if _whisper_model is not None:
        return _whisper_model

    model, backend = _try_load_faster_whisper()
    if model is not None:
        _whisper_model, _whisper_backend = model, backend
        return _whisper_model

    import whisper
    print(f"Loading openai-whisper {WHISPER_MODEL_SIZE} (~74 MB, CPU)...")
    _whisper_model = whisper.load_model(WHISPER_MODEL_SIZE, device="cpu")
    _whisper_backend = "openai-cpu"
    print("openai-whisper ready.")
    return _whisper_model


def transcribe(audio_path: str, language: str = None) -> str:
    """
    Transcribe an audio file to text.
    language: ISO 639-1 code e.g. "en", "ru", "es", "zh", "hi", "ar"
              None = auto-detect (Whisper handles 99 languages).
    Returns transcribed string.
    """
    model = load_whisper()
    if _whisper_backend in ("faster-cuda", "faster-cpu"):
        # faster-whisper returns (segments_iterator, info). VAD filter trims
        # leading/trailing silence — material extra speedup on short clips.
        segments, _info = model.transcribe(
            audio_path,
            language=language,
            vad_filter=True,
            beam_size=5,
        )
        return "".join(s.text for s in segments).strip()

    # openai-whisper fallback
    kwargs = {"fp16": False}
    if language:
        kwargs["language"] = language
    result = model.transcribe(audio_path, **kwargs)
    return result["text"].strip()


# ── TTS — Kokoro ──────────────────────────────────────────────────────────────

_tts_pipeline = None
_tts_backend = None  # "kokoro" | "pyttsx3" | None

# Available Kokoro female voices (best quality first)
FEMALE_VOICES = ["af_heart", "af_bella", "af_sarah", "af_nova", "bf_emma", "bf_isabella"]
DEFAULT_VOICE = "af_heart"

# ── Voice preference persistence ──────────────────────────────────────────────

def _voice_settings_path():
    """Returns the JSON file that stores the user's preferred voice."""
    from pathlib import Path
    import config
    return Path(config.BASE_DIR) / "voice_settings.json"


def load_persisted_voice():
    """Load the last-chosen voice from disk and apply it to DEFAULT_VOICE.
    Call this once at app startup."""
    global DEFAULT_VOICE
    p = _voice_settings_path()
    if not p.exists():
        return
    try:
        import json
        data = json.loads(p.read_text(encoding="utf-8"))
        v = data.get("default_voice")
        if v in FEMALE_VOICES:
            DEFAULT_VOICE = v
    except Exception:
        pass


def save_voice_preference(voice: str):
    """Persist the user's voice choice so it survives a restart."""
    global DEFAULT_VOICE
    if voice not in FEMALE_VOICES:
        return
    DEFAULT_VOICE = voice
    try:
        import json
        _voice_settings_path().write_text(
            json.dumps({"default_voice": voice}, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def load_tts() -> str:
    """Load TTS engine, return backend name."""
    global _tts_pipeline, _tts_backend
    if _tts_backend is not None:
        return _tts_backend

    # Try Kokoro first
    try:
        from kokoro import KPipeline
        # Kokoro defaults to CPU — on a 6 GB GPU shared with Gemma (~3.5 GB)
        # and faster-whisper (~150 MB), there isn't enough headroom for
        # Kokoro's CUDA allocations and it OOMs. CPU synth is ~3-5x realtime
        # which is fine for typical reply lengths. Set KOKORO_DEVICE=cuda
        # to force GPU if you have a roomier card.
        device_pref = os.environ.get("KOKORO_DEVICE", "cpu")
        chosen = "cpu"
        if device_pref == "cuda":
            try:
                import torch
                if torch.cuda.is_available():
                    chosen = "cuda"
            except Exception:
                pass
        print(f"Loading Kokoro TTS (~82 MB, {chosen.upper()})...")
        try:
            _tts_pipeline = KPipeline(lang_code="a", device=chosen)
        except Exception as e:
            # CUDA init can fail on some Kokoro/torch combinations — fall back
            # to CPU instead of disabling TTS entirely.
            if chosen == "cuda":
                print(f"Kokoro CUDA init failed ({e}); retrying on CPU...")
                _tts_pipeline = KPipeline(lang_code="a", device="cpu")
                chosen = "cpu"
            else:
                raise
        _tts_backend = "kokoro"
        print(f"Kokoro TTS ready ({chosen.upper()}). Voice: {DEFAULT_VOICE}")
        return _tts_backend
    except ImportError:
        print("Kokoro not installed — trying pyttsx3 fallback...")

    # Fallback: pyttsx3 (system voice)
    try:
        import pyttsx3
        engine = pyttsx3.init()
        # Try to select a female voice
        for voice in engine.getProperty("voices"):
            if any(k in voice.name.lower() for k in ("zira", "female", "woman", "eva", "hazel")):
                engine.setProperty("voice", voice.id)
                break
        engine.setProperty("rate", 175)
        _tts_pipeline = engine
        _tts_backend = "pyttsx3"
        print("pyttsx3 TTS ready (system voice).")
        return _tts_backend
    except ImportError:
        pass

    _tts_backend = "none"
    print("WARNING: No TTS engine available. Voice output disabled.")
    return _tts_backend


def speak(
    text: str,
    voice: str = DEFAULT_VOICE,
    speed: float = 0.95,
    max_chars: int = 600,
) -> Optional[str]:
    """
    Convert text to speech.
    Returns path to a temporary .wav file, or None if TTS unavailable.

    text      — text to speak (trimmed to max_chars for speed)
    voice     — Kokoro voice name (ignored for pyttsx3 fallback)
    speed     — 0.5 (slow) to 2.0 (fast). 0.95 sounds more natural for
                narration than the default 1.0 (slightly less rushed).
    max_chars — truncate long responses so TTS stays snappy
    """
    backend = load_tts()
    if backend == "none":
        return None

    # Clean text: strip markdown symbols, limit length
    clean = _clean_for_speech(text)[:max_chars]
    if not clean:
        return None

    # Create temp file then CLOSE it before writing audio.
    # On Windows, NamedTemporaryFile holds a file lock until closed;
    # leaving it open causes "Permission denied" when soundfile writes to it.
    tf = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_path = tf.name
    tf.close()

    # Kokoro's af_* / bf_* voices are American/British English models —
    # they mangle Cyrillic text into unintelligible sound. Skip TTS for
    # primarily-Russian responses so the user gets silence instead of a
    # broken speech clip. (Detected by counting Cyrillic characters.)
    if backend == "kokoro" and _is_mostly_cyrillic(clean):
        print("TTS skipped: text is Cyrillic, Kokoro voices are English-only.")
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return None

    if backend == "kokoro":
        result = _speak_kokoro(clean, voice, speed, tmp_path)
    elif backend == "pyttsx3":
        result = _speak_pyttsx3(clean, tmp_path)
    else:
        result = None

    if result is None:
        # Backend failed before writing the file — clean up the empty stub
        # so we don't accumulate zero-byte .wav files in the temp directory.
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        return None
    # Successful clip — track for rotation (cap on-disk to 5 files).
    _rotate_audio(result)
    return result


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])|\n{2,}")


def _split_into_chunks(text: str, target_chars: int = 180) -> list:
    """Split text into sentence-grouped chunks of roughly target_chars each.

    Used for streaming TTS — we synth each chunk independently and start
    playback as soon as the first one is ready. Boundaries are sentence-aware
    so the listener never hears a mid-sentence cut.
    """
    if not text:
        return []
    sentences = _SENTENCE_SPLIT_RE.split(text)
    sentences = [s.strip() for s in sentences if s and s.strip()]
    if not sentences:
        return [text]

    chunks: list = []
    buf = ""
    for s in sentences:
        if not buf:
            buf = s
        elif len(buf) + 1 + len(s) <= target_chars:
            buf = buf + " " + s
        else:
            chunks.append(buf)
            buf = s
    if buf:
        chunks.append(buf)
    return chunks


def speak_streaming(
    text: str,
    voice: str = None,
    speed: float = 0.95,
    max_chars: int = 4000,
    chunk_chars: int = 180,
):
    """Generator version of speak() — yields wav paths one chunk at a time.

    The caller can start playing the first chunk as soon as it arrives while
    the remaining chunks synth in the background. Drops latency-to-first-audio
    from ~2-4s to ~0.3-0.6s on CPU Kokoro for typical replies.

    Yields: str (path to a .wav file). Done when generator is exhausted.
    """
    if voice is None:
        voice = DEFAULT_VOICE
    backend = load_tts()
    if backend == "none":
        return

    clean = _clean_for_speech(text)[:max_chars]
    if not clean:
        return

    # pyttsx3 fallback can't stream sensibly — synth the whole thing at once.
    if backend != "kokoro":
        full = speak(text, voice=voice, speed=speed, max_chars=max_chars)
        if full:
            yield full
        return

    if _is_mostly_cyrillic(clean):
        print("TTS skipped: text is Cyrillic, Kokoro voices are English-only.")
        return

    chunks = _split_into_chunks(clean, target_chars=chunk_chars)
    for ch in chunks:
        tf = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp_path = tf.name
        tf.close()
        result = _speak_kokoro(ch, voice, speed, tmp_path)
        if result is None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            continue
        _rotate_audio(result)
        yield result


def _is_mostly_cyrillic(text: str) -> bool:
    """True if more than 25% of the non-whitespace characters are Cyrillic.
    A simple character-class count is enough — we just need to catch Russian /
    Ukrainian / Bulgarian responses before they hit Kokoro's English vocoder."""
    if not text:
        return False
    cyr = sum(1 for c in text if "Ѐ" <= c <= "ӿ")
    visible = sum(1 for c in text if not c.isspace())
    if visible == 0:
        return False
    return (cyr / visible) > 0.25


def _speak_kokoro(text: str, voice: str, speed: float, out_path: str) -> Optional[str]:
    try:
        import soundfile as sf
        SAMPLE_RATE = 24000
        # 250 ms of silence inserted between paragraphs and list items —
        # gives the listener a clear "next point" cue without dragging.
        PARAGRAPH_PAUSE = np.zeros(int(0.25 * SAMPLE_RATE), dtype=np.float32)

        chunks = []
        generator = _tts_pipeline(text, voice=voice, speed=speed)
        for _, _, audio in generator:
            if audio is None or len(audio) == 0:
                continue
            # Kokoro may return torch tensors — convert to numpy for soundfile
            if hasattr(audio, "numpy"):
                audio = audio.numpy()
            arr = np.asarray(audio, dtype=np.float32)
            if chunks:
                chunks.append(PARAGRAPH_PAUSE)
            chunks.append(arr)
        if not chunks:
            print(f"Kokoro: no audio chunks for text ({len(text)} chars)")
            return None
        combined = np.concatenate(chunks)
        sf.write(out_path, combined, SAMPLE_RATE)
        secs = len(combined) / SAMPLE_RATE
        print(f"Kokoro: {secs:.1f}s audio from {len(text)} chars "
              f"({(len(chunks) + 1) // 2} segments)")
        return out_path
    except Exception as e:
        print(f"Kokoro TTS error: {e}")
        return None


def _speak_pyttsx3(text: str, out_path: str) -> Optional[str]:
    try:
        _tts_pipeline.save_to_file(text, out_path)
        _tts_pipeline.runAndWait()
        return out_path if Path(out_path).exists() else None
    except Exception as e:
        print(f"pyttsx3 TTS error: {e}")
        return None


def _clean_for_speech(text: str) -> str:
    """Convert markdown into speech-friendly prose.

    Strategy: PRESERVE paragraph breaks (\\n\\n) — Kokoro's pipeline splits on them
    and inserts a natural pause between paragraphs. We also convert bullets and
    headings into structured sentence breaks so the reader doesn't bulldoze through
    a list as a single run-on sentence.
    """
    import re
    from datetime import datetime

    # --- Strip tool-trace markers ("Using get_schedule…", "*Using foo...*") —
    # they exist in the on-screen transcript so the user can see WHICH function
    # the agent invoked, but reading them aloud breaks the narrative flow.
    text = re.sub(
        r"(?m)^\s*\**\s*Using\s+[a-z_][\w]*\s*[\.…]+\s*\**\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    # Same pattern but inline (e.g. assistant prepends the trace then continues
    # on the same line without a newline).
    text = re.sub(
        r"\**\s*Using\s+[a-z_][\w]*\s*[\.…]+\s*\**\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )

    # --- Headers that bots prepend that don't add info when spoken ---
    # "Upcoming 7 days (2 events):" → "There are 2 events this week."
    def _upcoming_repl(m):
        n_days = int(m.group(1))
        n_events = m.group(2)
        when = ("today" if n_days <= 1 else
                "this week" if n_days <= 7 else
                "this fortnight" if n_days <= 14 else
                f"in the next {n_days} days")
        if n_events:
            return f"You have {n_events} events {when}."
        return f"Here is what's coming up {when}."
    text = re.sub(
        r"Upcoming\s+(\d+)\s+days?\s*(?:\((\d+)\s+events?\))?\s*:?",
        _upcoming_repl, text, flags=re.IGNORECASE,
    )

    # --- ISO dates: "2026-05-25" → "May 25" (drop year when it matches now) ---
    _MONTH_NAMES = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ]
    _current_year = datetime.now().year

    def _iso_date_repl(m):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            month = _MONTH_NAMES[mo - 1]
            if y == _current_year:
                return f"{month} {d}"
            return f"{month} {d}, {y}"
        return m.group(0)
    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", _iso_date_repl, text)

    # --- 24-hour times to natural language: 00:00 → midnight, 12:00 → noon ---
    def _hm_repl(m):
        h, mm = int(m.group(1)), int(m.group(2))
        if not (0 <= h <= 23 and 0 <= mm <= 59):
            return m.group(0)
        if h == 0 and mm == 0:
            return "midnight"
        if h == 12 and mm == 0:
            return "noon"
        # Use 12-h with am/pm
        suffix = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        if mm == 0:
            return f"{h12} {suffix},"
        return f"{h12} {mm:02d} {suffix},"
    text = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", _hm_repl, text)

    # --- Bullets that appear MID-LINE (model concatenated rows with " • "
    # separator) — split them into separate sentences so Kokoro pauses
    # between events instead of reading them as a run-on.
    text = re.sub(r"\s*•\s*", ". ", text)

    # --- "2026-05-25 — Meeting" (em-dash / hyphen between date and title) →
    # "May 25, Meeting". The em-dash sounds like a clear-throat in TTS.
    text = re.sub(r"\s+[—–-]\s+", ", ", text)

    # --- Strip code blocks completely (they sound terrible when read) ---
    text = re.sub(r"```[\s\S]*?```", "", text)
    text = re.sub(r"`[^`]+`", "", text)

    # --- Remove markdown decoration but keep the words ---
    text = re.sub(r"\*{1,3}(.*?)\*{1,3}", r"\1", text)      # bold/italic
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)    # links → text
    text = re.sub(r"!\[.*?\]\([^)]+\)", "", text)            # images removed
    text = re.sub(r"\|[^\n]+\|", "", text)                   # table rows

    # --- Strip emoji/pictographic symbols (Kokoro stalls on them) ---
    text = re.sub(
        r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F"
        r"\U0001F100-\U0001F1FF\U0001F900-\U0001F9FF]",
        "", text,
    )

    # --- Headings → bold sentence on its own paragraph (long pause before+after) ---
    # "## Section 1" → "\n\nSection 1.\n\n"
    text = re.sub(r"^\s*#{1,6}\s*(.+?)\s*$", r"\n\n\1.\n\n", text, flags=re.MULTILINE)

    # --- List items: drop the bullet/number, end with a period, and append a
    # trailing newline so adjacent items become separate paragraphs. Kokoro's
    # pipeline splits on \n+ which lets us insert PARAGRAPH_PAUSE between them.
    # "- item" / "* item" / "• item"   →  "item.\n"
    text = re.sub(r"^\s*[-•*]\s+(.+?)\s*$", r"\1.\n", text, flags=re.MULTILINE)
    # "1. item" / "10. item" → "item.\n"
    text = re.sub(r"^\s*\d+\.\s+(.+?)\s*$", r"\1.\n", text, flags=re.MULTILINE)
    # "A. item" / "B. item" (single capital letter) → "item.\n"
    text = re.sub(r"^\s*[A-Z]\.\s+(.+?)\s*$", r"\1.\n", text, flags=re.MULTILINE)

    # --- Time normalization (Kokoro reads "2:00 PM" as "two colon zero zero PM") ---
    # We also follow each time with a comma so Kokoro inserts a short pause
    # before the next phrase (the user reported "2:00 PM. task" sounded like
    # the time and the task ran together).
    # "9:00 AM"  → "9 AM,"
    text = re.sub(r"\b(\d{1,2}):00\s*([AaPp])\.?\s*[Mm]\.?\b", r"\1 \2M,", text)
    # "9:30 AM"  → "9 30 AM,"
    text = re.sub(r"\b(\d{1,2}):(\d{2})\s*([AaPp])\.?\s*[Mm]\.?\b", r"\1 \2 \3M,", text)
    # 24-hour "14:30" → "14 30,"
    text = re.sub(r"\b(\d{1,2}):(\d{2})\b", r"\1 \2,", text)
    # "9am" / "9pm" with no space → "9 AM,"
    text = re.sub(r"\b(\d{1,2})\s*([AaPp])\.?\s*[Mm]\.?\b", r"\1 \2M,", text)

    # --- Mass/volume units glued to numbers ("130g", "250ml", "5kg") — pad
    # with a space and trailing comma so the unit reads naturally and Kokoro
    # pauses before the next sentence fragment.
    text = re.sub(
        r"\b(\d+)\s*(mg|g|kg|ml|cl|l|oz|lb|lbs|cm|mm|km|ft|in)\b",
        r"\1 \2,", text, flags=re.IGNORECASE,
    )

    # --- Duration abbreviations: expand and always add space before unit ---
    # "15min" / "15 min" / "15 mins" / "15 minute(s)" → "15 minutes" (or "1 minute")
    def _dur(unit_singular):
        def repl(m):
            n = int(m.group(1))
            return f"{n} {unit_singular}{'s' if n != 1 else ''}"
        return repl
    text = re.sub(r"\b(\d+)\s*(?:hrs?|hours?|h)\b", _dur("hour"), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*(?:mins?|minutes?|m)\b(?!\w)", _dur("minute"), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*(?:secs?|seconds?|s)\b(?!\w)", _dur("second"), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*(?:ms|msec|millisecs?|milliseconds?)\b", _dur("millisecond"), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*(?:days?|d)\b(?!\w)", _dur("day"), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*(?:wks?|weeks?)\b", _dur("week"), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*(?:mos?|months?)\b", _dur("month"), text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*(?:yrs?|years?|y)\b(?!\w)", _dur("year"), text, flags=re.IGNORECASE)

    # --- Common abbreviations that sound like noise ---
    text = re.sub(r"\bvs\.?\b", "versus", text, flags=re.IGNORECASE)
    text = re.sub(r"\bi\.e\.\b", "that is", text, flags=re.IGNORECASE)
    text = re.sub(r"\be\.g\.\b", "for example", text, flags=re.IGNORECASE)
    text = re.sub(r"\betc\.\b", "et cetera", text, flags=re.IGNORECASE)
    text = re.sub(r"\bw\/\b", "with", text, flags=re.IGNORECASE)
    text = re.sub(r"\bw\/o\b", "without", text, flags=re.IGNORECASE)
    # "AI" / "API" / "GPU" — leave as is, Kokoro spells acronyms by letter

    # --- Citation labels: remove from speech entirely. They exist for the on-screen
    # transcript only — reading "ref dash one" interrupts the flow of narration.
    # Handles all forms: [ref-1], [ref-1: "Title"], [ref: ...], [1], [^1]
    text = re.sub(r"\[ref(?:-\d+)?(?::[^\]]*)?\]", "", text)
    text = re.sub(r"\[\^?\d+\]", "", text)

    # If a citation lived inside parentheses — "(some text [ref-1])" — the bracket
    # may now contain only whitespace/punctuation. Strip those empty parens before
    # converting brackets to comma pauses.
    text = re.sub(r"\(\s*[,.;:\s]*\s*\)", "", text)

    # --- Parentheticals: convert "(Conference Room B)" → ", Conference Room B,"
    # so Kokoro pauses naturally instead of reading the bracket symbols.
    text = re.sub(r"\s*\(\s*([^)]+?)\s*\)", r", \1,", text)

    # --- Final punctuation tidy ---
    text = re.sub(r",\s*([.!?:;])", r"\1", text)   # comma before terminal punctuation
    text = re.sub(r"([.!?:;])\s*,", r"\1", text)   # comma after terminal punctuation
    text = re.sub(r"(?:,\s*){2,}", ", ", text)     # collapse multiple commas
    text = re.sub(r"\s+,", ",", text)              # space before comma

    # --- Em-dashes and ellipses are good pause markers — keep them ---
    text = text.replace("--", "—")

    # --- Collapse runs of blank lines to a single paragraph break,
    #     collapse runs of spaces, but PRESERVE \n\n as paragraph signal ---
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    # Single \n inside a paragraph → space (we already turned headings/lists into
    # their own paragraphs above, so any remaining single \n is mid-sentence wrap).
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    text = re.sub(r"\.\s*\.", ".", text)
    # Convert mid-sentence list connectors into proper sentence breaks so the
    # TTS engine pauses correctly between enumerated points.
    text = re.sub(r";\s+", ". ", text)
    text = re.sub(r"\s+(?:and then|then,?|next,?|after that,?)\s+",
                  ". ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text)

    return text.strip()


# ── Morning briefing ──────────────────────────────────────────────────────────

def generate_briefing(vector_store=None, deck=None) -> tuple[str, Optional[str]]:
    """
    Generate a morning briefing text and audio.
    Returns (text: str, audio_path: str | None).

    deck: optional spaced_repetition.CardDeck — if provided, mentions cards due today.
    """
    import schedule_manager as sm
    import config

    now = datetime.now()
    day_name = now.strftime("%A")
    date_str = now.strftime("%B %d")

    parts = [f"Good morning! Today is {day_name}, {date_str}."]

    # Today's events
    today_str = now.strftime("%Y-%m-%d")
    today_events = [e for e in sm.get_upcoming(1) if e.get("date") == today_str]
    week_events = sm.get_upcoming(7)

    if today_events:
        ev_list = ", ".join(
            f"{e['time']} {e['title']}" for e in today_events[:3]
        )
        parts.append(f"You have {len(today_events)} event{'s' if len(today_events) > 1 else ''} today: {ev_list}.")
    else:
        parts.append("No events scheduled for today.")

    # Upcoming this week
    future = [e for e in week_events if e.get("date") != today_str]
    if future:
        next_ev = future[0]
        parts.append(
            f"Next up: {next_ev['title']} on {next_ev['date']} at {next_ev['time']}."
        )

    # High-priority tasks
    hp_tasks = []
    tasks_file = Path(config.TASKS_FILE)
    if tasks_file.exists():
        try:
            all_tasks = json.loads(tasks_file.read_text(encoding="utf-8"))
            hp_tasks = [t for t in all_tasks if t.get("priority") == "high" and not t.get("done")]
        except Exception:
            pass

    if hp_tasks:
        task_list = ", ".join(t["title"] for t in hp_tasks[:3])
        parts.append(
            f"{'One' if len(hp_tasks) == 1 else len(hp_tasks)} high-priority "
            f"task{'s' if len(hp_tasks) > 1 else ''} waiting: {task_list}."
        )
    else:
        parts.append("No urgent tasks. Looking good!")

    # Spaced repetition cards due today
    if deck is not None:
        try:
            due_count = len(deck.due_today())
            if due_count > 0:
                parts.append(
                    f"Also, {due_count} flashcard{'s' if due_count > 1 else ''} "
                    f"{'are' if due_count > 1 else 'is'} due for review today."
                )
        except Exception:
            pass

    parts.append("How can I help you today?")

    text = " ".join(parts)
    audio_path = speak(text, voice=DEFAULT_VOICE, speed=0.95, max_chars=900)
    return text, audio_path


# ── Utility ───────────────────────────────────────────────────────────────────

def available_voices() -> list[str]:
    if load_tts() == "kokoro":
        return FEMALE_VOICES
    return []


def tts_info() -> str:
    backend = load_tts()
    if backend == "kokoro":
        return f"Kokoro TTS ({DEFAULT_VOICE}) — offline, CPU"
    if backend == "pyttsx3":
        return "pyttsx3 (system voice) — offline, CPU"
    return "TTS disabled"
