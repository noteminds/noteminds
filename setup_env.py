"""
One-command setup for NoteMinds.
Run: python setup_env.py
"""
import subprocess
import sys

# Track failed steps so we can give a single, actionable summary at the end.
_FAILURES: list[tuple[str, str]] = []


def run(cmd: str, label: str = ""):
    print(f"\n>>> {cmd}")
    result = subprocess.run(cmd, shell=True, check=False)
    if result.returncode != 0:
        print(f"WARNING: command exited with code {result.returncode}")
        _FAILURES.append((label or cmd, str(result.returncode)))
    return result.returncode


def check_cuda():
    try:
        import torch
        if torch.cuda.is_available():
            print(f"\nCUDA OK: {torch.cuda.get_device_name(0)}, "
                  f"{torch.cuda.get_device_properties(0).total_memory // 1024**3} GB")
            return True
        else:
            print("\nWARNING: CUDA not available — will run on CPU (very slow)")
            return False
    except ImportError:
        print("\nPyTorch not installed yet")
        return False


def main():
    print("=== NoteMinds Environment Setup ===\n")

    py_major, py_minor = sys.version_info[:2]
    print(f"Python: {py_major}.{py_minor}")
    if (py_major, py_minor) >= (3, 13):
        print("NOTE: Python 3.13 detected. Kokoro TTS does not yet support 3.13 — "
              "voice output will fall back to pyttsx3 (system voice).")
    print()

    # Step 1: PyTorch with CUDA 12.4 (no version pin — pick whatever matches Python+CUDA)
    print("Step 1: Installing PyTorch with CUDA 12.4 support...")
    run("pip uninstall torch torchvision torchaudio -y")
    run("pip install torch torchvision torchaudio "
        "--index-url https://download.pytorch.org/whl/cu124",
        label="torch+cu124")

    # Step 2: Core ML packages
    print("\nStep 2: Installing transformers and accelerate...")
    run('pip install "transformers>=5.5.0" accelerate')

    # Step 3: Quantization (bitsandbytes for Windows)
    print("\nStep 3: Installing bitsandbytes (INT4 quantization)...")
    run("pip install bitsandbytes>=0.43.0", label="bitsandbytes")

    # Step 4: App dependencies
    print("\nStep 4: Installing app dependencies...")
    run("pip install gradio>=4.44.0 python-multipart chromadb>=0.5.0 "
        "sentence-transformers pillow fastapi uvicorn pydantic huggingface-hub "
        "matplotlib>=3.9.0 numpy>=1.26.0")

    # Step 5: Schedule, QR, date parsing
    print("\nStep 5: Installing schedule, QR, and date parsing...")
    run('pip install "dateparser>=1.2.0" "qrcode[pil]>=7.4.2"')

    # Step 6: Voice — Whisper STT always; Kokoro TTS only on Python <3.13
    print("\nStep 6: Installing voice pipeline...")
    run("pip install openai-whisper")
    run('pip install "soundfile>=0.12.1" pyttsx3')
    if (py_major, py_minor) < (3, 13):
        run('pip install "kokoro>=0.9.2"', label="kokoro (optional)")
    else:
        print("  Skipping kokoro (no Python 3.13 wheel) — pyttsx3 will be used for TTS.")

    # Step 7: Bundle Cytoscape.js locally — preserves the zero-internet runtime
    # promise for the Knowledge Graph tab.
    print("\nStep 7: Bundling Cytoscape.js for offline use...")
    import urllib.request
    from pathlib import Path
    static_dir = Path(__file__).parent / "static"
    static_dir.mkdir(exist_ok=True)
    cyto_path = static_dir / "cytoscape.min.js"
    if not cyto_path.exists():
        try:
            url = "https://unpkg.com/cytoscape@3/dist/cytoscape.min.js"
            print(f"  Downloading Cytoscape from {url} ...")
            urllib.request.urlretrieve(url, cyto_path)
            print(f"  Saved to {cyto_path} ({cyto_path.stat().st_size // 1024} KB)")
        except Exception as e:
            print(f"  WARNING: Cytoscape download failed ({e}). "
                  "Graph tab will fall back to CDN on first load.")
    else:
        print(f"  Already present: {cyto_path}")

    # Step 7: Verify
    print("\n=== Verification ===")
    cuda_ok = check_cuda()

    try:
        from transformers import __version__ as tv
        print(f"transformers: {tv}")
        major, minor = [int(x) for x in tv.split(".")[:2]]
        if (major, minor) < (5, 5):
            print("WARNING: transformers < 5.5.0 — Gemma 4 support may be missing!")
    except ImportError:
        print("WARNING: transformers not found")

    # Surface install failures so the user doesn't discover them inside app.py.
    # Optional failures (kokoro on 3.13) shouldn't block startup.
    hard_failures = [(l, c) for l, c in _FAILURES if "optional" not in l]

    if _FAILURES:
        print("\n=== Setup finished with warnings ===")
        for label, code in _FAILURES:
            mark = "(optional)" if "optional" in label else ""
            print(f"  - {label}: exit code {code} {mark}")
        if any(label == "bitsandbytes" for label, _ in hard_failures):
            print(
                "\nbitsandbytes failed to install. On Windows native this package\n"
                "is often unreliable — recommended fix: run NoteMinds inside WSL2\n"
                "(Ubuntu) or use the prebuilt wheel from\n"
                "https://github.com/jllllll/bitsandbytes-windows-webui\n"
                "As a fallback, edit config.py and set QUANTIZATION='bf16' (needs ~9 GB VRAM)."
            )
        if any(label == "torch+cu124" for label, _ in hard_failures):
            print(
                "\nPyTorch with CUDA 12.4 failed to install. Most common causes:\n"
                "  - No NVIDIA driver / wrong CUDA version on this machine\n"
                "  - Python version too new for available wheels — try Python 3.11 or 3.12\n"
                "App will run on CPU only (slow) until this is resolved."
            )
        if hard_failures:
            print("\nApp will likely fail to start until the above is resolved.")
            sys.exit(1)
        print("\n(Optional-only failures — app should still start.)")

    print("\n=== Setup Complete ===")
    print("Next: python app.py  (model downloads ~9GB on first run)")
    if not cuda_ok:
        print("NOTE: No CUDA GPU found. For best results, run on a machine with an NVIDIA GPU.")


if __name__ == "__main__":
    main()
