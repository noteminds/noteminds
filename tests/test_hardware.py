"""Unit tests for hardware.recommend_model_id and hardware_summary.

The detection helpers themselves (NVML, psutil, locale) are not exercised
here — they're best-effort and depend on host state. We test the decision
logic by injecting hw dicts directly, which is what the public API
supports for exactly this reason.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
import hardware


def test_english_locale_recommends_phi():
    mid, reason = hardware.recommend_model_id({"lang": "en"})
    assert mid == "microsoft/Phi-3.5-mini-instruct"
    assert "function-calling" in reason.lower() or "phi" in reason.lower()


def test_russian_locale_recommends_qwen():
    mid, reason = hardware.recommend_model_id({"lang": "ru"})
    assert mid == "Qwen/Qwen2.5-3B-Instruct"
    assert "multilingual" in reason.lower()


def test_chinese_locale_recommends_qwen():
    mid, _ = hardware.recommend_model_id({"lang": "zh"})
    assert mid == "Qwen/Qwen2.5-3B-Instruct"


def test_missing_locale_falls_back_to_phi():
    mid, _ = hardware.recommend_model_id({"lang": None})
    assert mid == "microsoft/Phi-3.5-mini-instruct"


def test_c_locale_treated_as_english():
    mid, _ = hardware.recommend_model_id({"lang": "C"})
    assert mid == "microsoft/Phi-3.5-mini-instruct"


def test_recommendation_always_in_registry():
    for lang in ("en", "ru", "zh", "ja", "es", "fr", "de", None):
        mid, _ = hardware.recommend_model_id({"lang": lang})
        assert mid in config.MODEL_REGISTRY


def test_hardware_summary_with_gpu():
    s = hardware.hardware_summary({
        "gpu_name": "NVIDIA RTX 3060 Laptop",
        "vram_gb": 6.0,
        "ram_gb": 32.0,
        "lang": "en",
    })
    assert "RTX 3060" in s
    assert "6 GB VRAM" in s
    assert "32 GB RAM" in s
    assert "lang=en" in s


def test_hardware_summary_cpu_only():
    s = hardware.hardware_summary({
        "gpu_name": None, "vram_gb": None, "ram_gb": 16.0, "lang": "ru",
    })
    assert "CPU-only" in s
    assert "16 GB RAM" in s


def test_windows_long_locale_names_normalize():
    assert hardware._normalize_lang_token("English_United States") == "en"
    assert hardware._normalize_lang_token("Russian_Russia") == "ru"
    assert hardware._normalize_lang_token("Chinese_China") == "zh"
    assert hardware._normalize_lang_token("en_US.UTF-8") == "en"
    assert hardware._normalize_lang_token("ru_RU") == "ru"


def test_detect_hardware_keys_present():
    snap = hardware.detect_hardware()
    for key in ("os", "ram_gb", "vram_gb", "gpu_name", "lang"):
        assert key in snap


if __name__ == "__main__":
    test_english_locale_recommends_phi()
    test_russian_locale_recommends_qwen()
    test_chinese_locale_recommends_qwen()
    test_missing_locale_falls_back_to_phi()
    test_c_locale_treated_as_english()
    test_recommendation_always_in_registry()
    test_hardware_summary_with_gpu()
    test_hardware_summary_cpu_only()
    test_windows_long_locale_names_normalize()
    test_detect_hardware_keys_present()
    print("OK: 10/10 hardware tests passed")
