"""Host hardware + locale autodetect and model recommendation.

Both shipped models (Phi-3.5-mini, Qwen2.5-3B) fit in 4 GB VRAM, so the
meaningful axis is language rather than capacity: Phi for English (faster
+ stronger function calling at this size), Qwen for everything else
(materially better multilingual coverage).

Consumed by:
- ui_pkg/tabs/settings.py — "Recommended" pill next to the model select
- model_manager._ensure_gguf — first-run downloader prints a summary
  before asking the user to confirm the ~2.3 GB download

Detection is best-effort and never raises — every getter returns None
when the underlying probe is unavailable (no NVIDIA driver, no psutil,
locale not configured, etc.). `recommend_model_id` accepts an injected
`hw` dict so tests can drive it deterministically without monkey-patching
NVML/psutil.
"""
import locale
import os
import platform
from typing import Optional

import config


def _detect_vram_gb() -> Optional[float]:
    try:
        import pynvml
        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
        return mem.total / (1024 ** 3)
    except Exception:
        pass
    try:
        import torch
        if torch.cuda.is_available():
            return torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    except Exception:
        pass
    return None


def _detect_gpu_name() -> Optional[str]:
    try:
        import pynvml
        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        name = pynvml.nvmlDeviceGetName(handle)
        return name.decode() if isinstance(name, bytes) else name
    except Exception:
        return None


def _detect_ram_gb() -> Optional[float]:
    try:
        import psutil
        return psutil.virtual_memory().total / (1024 ** 3)
    except Exception:
        pass
    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return pages * page_size / (1024 ** 3)
        except (ValueError, OSError):
            pass
    return None


# Windows' locale.getlocale() returns long names like "English_United States"
# or "Russian_Russia" rather than POSIX-style "en_US". Map the common ones
# back to ISO-639-1 codes so downstream logic stays simple. Unknown long
# names fall through to the lowercased first word, which is harmless
# (recommend_model_id treats "unknown" as non-English → Qwen).
_WINDOWS_LANG_MAP = {
    "english": "en", "russian": "ru", "chinese": "zh", "japanese": "ja",
    "korean": "ko", "spanish": "es", "french": "fr", "german": "de",
    "italian": "it", "portuguese": "pt", "polish": "pl", "dutch": "nl",
    "turkish": "tr", "arabic": "ar", "hindi": "hi", "ukrainian": "uk",
    "czech": "cs", "swedish": "sv", "finnish": "fi", "norwegian": "no",
    "danish": "da", "greek": "el", "hebrew": "he", "indonesian": "id",
    "thai": "th", "vietnamese": "vi",
}


def _normalize_lang_token(raw: str) -> str:
    head = raw.split("_")[0].split("-")[0].split(".")[0].strip().lower()
    return _WINDOWS_LANG_MAP.get(head, head)


def _detect_locale_lang() -> Optional[str]:
    try:
        lang, _enc = locale.getlocale()
        if lang:
            return _normalize_lang_token(lang)
    except Exception:
        pass
    for var in ("LANG", "LC_ALL", "LC_MESSAGES"):
        env = os.environ.get(var)
        if env and env != "C":
            return _normalize_lang_token(env)
    return None


def detect_hardware() -> dict:
    """Snapshot of host hardware + locale. Keys always present; values may be None."""
    return {
        "os": platform.system(),
        "ram_gb": _detect_ram_gb(),
        "vram_gb": _detect_vram_gb(),
        "gpu_name": _detect_gpu_name(),
        "lang": _detect_locale_lang(),
    }


# Locales for which Phi-3.5-mini gives the best experience. Everything
# outside this set falls through to Qwen for its broader multilingual
# coverage (verified: RU, ZH, JA, ES, FR, DE, AR work materially better
# on Qwen than on Phi at the same Q4_K_M quant).
_PHI_LANGS = {"en", "c", "posix"}


def recommend_model_id(hw: Optional[dict] = None) -> tuple[str, str]:
    """Pick a model_id from config.MODEL_REGISTRY based on the snapshot.

    Returns (model_id, one_line_reason). model_id is guaranteed to be in
    MODEL_REGISTRY — falls back to DEFAULT_MODEL_ID if the preferred pick
    is missing from the registry (e.g. user trimmed it down).
    """
    hw = hw if hw is not None else detect_hardware()
    lang = (hw.get("lang") or "en").lower()

    qwen_id = "Qwen/Qwen2.5-3B-Instruct"
    phi_id = "microsoft/Phi-3.5-mini-instruct"

    if lang not in _PHI_LANGS and qwen_id in config.MODEL_REGISTRY:
        return (
            qwen_id,
            f"System locale is '{lang}'. Qwen2.5 has materially better "
            "multilingual coverage than Phi at the same size.",
        )
    if phi_id in config.MODEL_REGISTRY:
        return (
            phi_id,
            "English locale detected. Phi-3.5-mini is faster and has the "
            "strongest function-calling at this parameter count.",
        )
    return (config.DEFAULT_MODEL_ID, "Default model from registry.")


def hardware_summary(hw: Optional[dict] = None) -> str:
    """One-line plaintext for CLI / log output."""
    hw = hw if hw is not None else detect_hardware()
    parts: list[str] = []
    gpu = hw.get("gpu_name")
    vram = hw.get("vram_gb")
    if gpu and vram:
        parts.append(f"{gpu} ({vram:.0f} GB VRAM)")
    elif gpu:
        parts.append(gpu)
    elif vram:
        parts.append(f"GPU with {vram:.0f} GB VRAM")
    else:
        parts.append("CPU-only")
    if hw.get("ram_gb"):
        parts.append(f"{hw['ram_gb']:.0f} GB RAM")
    if hw.get("lang"):
        parts.append(f"lang={hw['lang']}")
    return " · ".join(parts)


if __name__ == "__main__":
    snap = detect_hardware()
    print("Hardware:", hardware_summary(snap))
    mid, reason = recommend_model_id(snap)
    print(f"Recommended: {config.MODEL_REGISTRY[mid]['display_name']}")
    print(f"  {reason}")
