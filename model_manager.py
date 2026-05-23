"""
Local LLM loading and inference via llama-cpp-python.

The concrete model is selected at runtime from `config.MODEL_REGISTRY`
(user preference in ~/.noteminds/preferences.json, default = Phi-3.5-mini).
Uses GGUF Q4_K_M quantization — stable on Windows, fast on consumer GPUs,
full VRAM offload via n_gpu_layers. Replaces transformers + bitsandbytes
which has known mmap/segfault issues on Windows + Laptop GPUs.

If the active model declares an `mmproj_filename` and the corresponding GGUF
exists in ./models/, multimodal vision is enabled. Otherwise text-only.

Public API:
    load()
    generate(messages, tools=None, images=None, max_new_tokens=None) -> str
    parse_tool_call(raw) -> dict | None
    strip_tool_tokens(raw) -> str
    vram_info() -> str
"""
import base64
import io
import json
import os
import re
import sys
import threading
from pathlib import Path
from typing import Optional

import config

# llama-cpp-python is NOT thread-safe — two concurrent create_chat_completion()
# calls trigger a CUDA decode -1 ("ggml-cuda.cu:102: CUDA error") on RTX 3060
# Laptop. Quiz Submit double-clicks and overlapping UI timers were the main
# trigger; serializing every model call through this lock is cheap (we're
# single-user) and eliminates the crash.
_llm_lock = threading.Lock()

# ── Configuration ─────────────────────────────────────────────────────────────

# Resolve the active model once at import. Settings UI persists changes to
# ~/.noteminds/preferences.json and requires a process restart for them to take
# effect — load() reads this snapshot, not the file, to avoid mid-run swaps.
_ACTIVE = config.get_active_model()

def _model_path(filename: Optional[str]) -> Optional[str]:
    if not filename:
        return None
    return str(config.MODELS_DIR / filename)

# Main GGUF model path. Env var still overrides for power users / CI.
GGUF_PATH = os.environ.get(
    "NOTEMINDS_GGUF_PATH",
    _model_path(_ACTIVE["gguf_filename"]),
)
# Multimodal projector (vision adapter). Optional — only set if the active
# model declares one. If missing at runtime, vision degrades to a friendly
# "vision unavailable" message.
MMPROJ_PATH = os.environ.get(
    "NOTEMINDS_MMPROJ_PATH",
    _model_path(_ACTIVE["mmproj_filename"]) or "",
)
# Active chat template family ("chatml" for Phi-3.5 / Qwen2.5; legacy "gemma"
# preserved in registry if ever re-added). Env override for experimentation.
CHAT_FORMAT = os.environ.get("NOTEMINDS_CHAT_FORMAT", _ACTIVE["chat_format"])

N_CTX = int(os.environ.get("NOTEMINDS_N_CTX", str(_ACTIVE.get("context_size", 8192))))
N_GPU_LAYERS = int(os.environ.get("NOTEMINDS_N_GPU_LAYERS", "-1"))  # -1 = all on GPU
# Performance toggles. flash_attn: ~10-25% faster generation on Ampere+,
# bit-identical output. KV-cache q8_0: ~50% less KV memory, negligible quality
# impact (these are activations, not weights). Both can be disabled via env if
# a particular llama-cpp build doesn't support them.
FLASH_ATTN = os.environ.get("NOTEMINDS_FLASH_ATTN", "1") == "1"
KV_QUANT = os.environ.get("NOTEMINDS_KV_QUANT", "1") == "1"
# GGML type enum: 8 == GGML_TYPE_Q8_0
_GGML_Q8_0 = 8

_llm = None  # type: ignore
_chat_handler = None  # type: ignore  # multimodal vision handler if mmproj loaded


# ── Model loading ─────────────────────────────────────────────────────────────

def _try_load_vision_handler():
    """Attempt to load a chat handler that supports image input.

    Models in our shipping registry (Phi-3.5-mini, Qwen2.5-3B) are text-only —
    `mmproj_filename` is None and this function short-circuits to text-only
    mode. The handler dispatch below is preserved for future vision models
    (e.g. Phi-3.5-vision, Qwen2-VL) added to MODEL_REGISTRY.
    """
    if not MMPROJ_PATH:
        # No mmproj declared by the active model — text-only by design.
        return None

    mmproj = Path(MMPROJ_PATH)
    if not mmproj.exists():
        print(f"Vision: mmproj not found at {mmproj} — text-only mode.")
        print("        To enable vision, download the projector for the "
              "active model to ./models/")
        return None

    from llama_cpp import llama_chat_format

    # Try common SigLIP/CLIP-style handlers in preference order. Add
    # model-specific handlers here as new vision models are introduced.
    candidates = [
        "Llava15ChatHandler",     # Generic SigLIP-like fallback (broad compat)
    ]
    for name in candidates:
        cls = getattr(llama_chat_format, name, None)
        if cls is None:
            continue
        try:
            handler = cls(clip_model_path=str(mmproj), verbose=False)
            print(f"Vision: {name} loaded with {mmproj.name}")
            return handler
        except Exception as e:
            print(f"Vision: {name} failed ({e}), trying next...")
    print("Vision: no compatible chat handler available — text-only mode.")
    return None


def _ensure_gguf(gguf: Path) -> None:
    """First-run hook: download the active model's GGUF if missing.

    Blocks on stdin in interactive sessions; in non-interactive (CI, headless)
    contexts it raises so the caller sees a clean FileNotFoundError instead of
    hanging on a prompt that no one will answer.
    """
    repo = _ACTIVE["gguf_repo"]
    fname = _ACTIVE["gguf_filename"]
    print(f"\nModel '{_ACTIVE['display_name']}' is not installed locally.")
    print(f"Need to download: {fname}  (~2.3 GB, one-time)")
    print(f"Destination: {gguf.parent}")

    # Show a hardware snapshot + recommendation so a first-run user can
    # bail out and pick a more suitable model in Settings before sinking
    # 2.3 GB into a download.
    try:
        import hardware as _hw
        snap = _hw.detect_hardware()
        print(f"\nDetected hardware: {_hw.hardware_summary(snap)}")
        rec_id, rec_reason = _hw.recommend_model_id(snap)
        if rec_id != _ACTIVE["id"] and rec_id in config.MODEL_REGISTRY:
            rec_name = config.MODEL_REGISTRY[rec_id]["display_name"]
            print(
                f"Tip: {rec_name} may suit you better — {rec_reason}\n"
                f"     To switch: cancel this download, open Settings → Model,"
                f" pick {rec_name}, and restart."
            )
        else:
            print(f"This model is recommended for your system — {rec_reason}")
    except Exception:
        pass

    if not sys.stdin.isatty():
        raise FileNotFoundError(
            f"GGUF model not found at {gguf} and no TTY for interactive download.\n"
            f"Run once interactively, or:  hf download {repo} {fname} --local-dir \"{gguf.parent}\""
        )

    try:
        answer = input("Download now? [Y/n]: ").strip().lower()
    except EOFError:
        answer = "n"
    if answer and answer not in ("y", "yes", ""):
        raise FileNotFoundError(
            f"Download declined. Place {fname} in {gguf.parent} manually and retry."
        )

    try:
        from huggingface_hub import hf_hub_download
    except ImportError as e:
        raise RuntimeError(f"huggingface_hub missing: {e}") from e

    gguf.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading from {repo} ...")
    downloaded = hf_hub_download(
        repo_id=repo,
        filename=fname,
        local_dir=str(gguf.parent),
    )
    # hf_hub_download may return a path inside a cache layout; normalize to GGUF_PATH.
    src = Path(downloaded)
    if src.resolve() != gguf.resolve():
        import shutil
        shutil.move(str(src), str(gguf))
    print(f"Downloaded to {gguf}\n")


def load():
    """Load the GGUF model into VRAM (all layers if n_gpu_layers=-1).
    If an mmproj file is found, vision is enabled.
    """
    global _llm, _chat_handler

    try:
        from llama_cpp import Llama
    except ImportError as e:
        raise RuntimeError(
            f"llama-cpp-python is not installed: {e}\n"
            "Install with CUDA support:\n"
            "  pip install llama-cpp-python "
            "--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124"
        )

    gguf = Path(GGUF_PATH)
    if not gguf.exists():
        _ensure_gguf(gguf)

    print(f"Loading {gguf.name} via llama.cpp ...")
    print(f"  n_ctx={N_CTX}, n_gpu_layers={N_GPU_LAYERS}")

    # Try to attach a vision handler (no-op if mmproj is missing).
    _chat_handler = _try_load_vision_handler()

    llama_kwargs = dict(
        model_path=str(gguf),
        n_ctx=N_CTX,
        n_gpu_layers=N_GPU_LAYERS,
        n_batch=512,
        verbose=False,
        # When a chat_handler is provided, it overrides chat_format.
        chat_handler=_chat_handler,
        chat_format=None if _chat_handler else CHAT_FORMAT,
    )
    if FLASH_ATTN:
        llama_kwargs["flash_attn"] = True
    if KV_QUANT:
        llama_kwargs["type_k"] = _GGML_Q8_0
        llama_kwargs["type_v"] = _GGML_Q8_0

    try:
        _llm = Llama(**llama_kwargs)
    except TypeError:
        # Older llama-cpp-python that doesn't know flash_attn/type_k/type_v
        for k in ("flash_attn", "type_k", "type_v"):
            llama_kwargs.pop(k, None)
        _llm = Llama(**llama_kwargs)

    mode = "multimodal (text + vision)" if _chat_handler else "text-only"
    print(f"Model loaded ({mode}).  VRAM: {vram_info()}")


# ── Generation ────────────────────────────────────────────────────────────────

def _image_to_data_url(pil_image) -> str:
    """Convert a PIL Image to a base64 data URL for llama-cpp vision input."""
    buf = io.BytesIO()
    pil_image.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _messages_to_prompt(messages: list, tools: Optional[list] = None) -> list:
    """
    Convert chat-format messages to llama-cpp's expected shape.
    Tools are NOT injected here anymore — they go via the native `tools` and
    `tool_choice` parameters of create_chat_completion (see _emit_tool_call_text).
    We do still add a tiny system reminder so the model knows tools exist.
    """
    chat = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        if isinstance(content, list):
            chat.append({"role": role, "content": content})
        else:
            chat.append({"role": role, "content": content})

    if tools:
        tool_names = [t["function"]["name"] for t in tools]
        reminder = (
            "You have function-calling tools available: "
            + ", ".join(f"`{n}`" for n in tool_names) + ".\n"
            "Whenever the user's request matches a tool, USE IT instead of "
            "describing or paraphrasing retrieved notes. Tools mutate state "
            "(create_task, create_event) or return live data (list_tasks, "
            "get_schedule). When no tool fits, answer in plain prose."
        )
        # Anchor the reminder to the very start (merging into the first system
        # message if one exists). The set of tools is stable across turns, so
        # keeping this text at a fixed prefix position lets llama.cpp reuse the
        # KV cache from prior turns instead of re-running prefill each time.
        if chat and chat[0].get("role") == "system":
            existing = chat[0].get("content", "")
            if isinstance(existing, str):
                chat[0]["content"] = reminder + "\n\n" + existing
            else:
                chat.insert(0, {"role": "system", "content": reminder})
        else:
            chat.insert(0, {"role": "system", "content": reminder})
    return chat


def build_tool_call_grammar(tool_names: list) -> str:
    """Build a GBNF grammar that constrains the model to emit ONLY a single
    <tool_call>{"name": ..., "arguments": {...}}</tool_call> envelope.

    Used as a last-resort enforcement when the model ignores the `tools=`
    parameter and native function-calling protocol — common for small models
    like Gemma 4 E2B when retrieved-context is loud.
    """
    if not tool_names:
        return ""
    # Alternation of literal-quoted names (each safely escaped)
    name_alt = " | ".join(f'"\\"{n}\\""' for n in tool_names)
    return r"""
root        ::= "<tool_call>" ws "{" ws name-pair ws "," ws args-pair ws "}" ws "</tool_call>"
name-pair   ::= "\"name\"" ws ":" ws tool-name
tool-name   ::= """ + name_alt + r"""
args-pair   ::= "\"arguments\"" ws ":" ws object
object      ::= "{" ws ( pair ( ws "," ws pair )* )? ws "}"
pair        ::= string ws ":" ws value
value       ::= string | number | object | array | "true" | "false" | "null"
array       ::= "[" ws ( value ( ws "," ws value )* )? ws "]"
string      ::= "\"" ( [^"\\] | "\\" ["\\/bfnrt] )* "\""
number      ::= "-"? ( "0" | [1-9] [0-9]* ) ( "." [0-9]+ )?
ws          ::= [ \t\n]*
"""


def _emit_tool_call_text(message: dict) -> str:
    """If llama.cpp returned a structured tool_calls field, serialize it back
    into our `<tool_call>{...}</tool_call>` envelope so the existing parser and
    streaming filter still work. Otherwise return the plain content."""
    tool_calls = message.get("tool_calls") or []
    if tool_calls:
        first = tool_calls[0]
        fn = first.get("function", {})
        name = fn.get("name", "")
        args_raw = fn.get("arguments", "{}")
        # llama.cpp returns arguments as a JSON string already
        if isinstance(args_raw, str):
            try:
                args = json.loads(args_raw)
            except Exception:
                args = {}
        else:
            args = args_raw
        payload = json.dumps({"name": name, "arguments": args}, ensure_ascii=False)
        return f"<tool_call>{payload}</tool_call>"
    return message.get("content", "") or ""


def generate_stream(messages: list, tools: Optional[list] = None,
                    images: Optional[list] = None,
                    max_new_tokens: Optional[int] = None,
                    temperature: Optional[float] = None):
    """Generator version of generate() — yields token deltas as they arrive.

    Yields str chunks (each token's content delta). Use for streaming UIs.
    Returns when generation is complete.
    """
    if _llm is None:
        raise RuntimeError("Model not loaded. Call model_manager.load() first.")

    if images and _chat_handler is None:
        yield (
            "Vision is unavailable in this build — no mmproj projector loaded."
        )
        return

    chat_messages = _messages_to_prompt(messages, tools=tools)
    if images and chat_messages:
        last = chat_messages[-1]
        if last.get("role") == "user":
            existing = last.get("content", "")
            existing_text = (
                existing if isinstance(existing, str)
                else "\n".join(
                    p.get("text", "") for p in existing
                    if isinstance(p, dict) and p.get("type") == "text"
                )
            )
            new_content = []
            for img in images:
                new_content.append({
                    "type": "image_url",
                    "image_url": {"url": _image_to_data_url(img)},
                })
            if existing_text.strip():
                new_content.append({"type": "text", "text": existing_text})
            last["content"] = new_content

    n_tokens = max_new_tokens or config.MAX_NEW_TOKENS
    temp = max(0.01, temperature if temperature is not None else config.TEMPERATURE)

    # Streaming + tools is brittle in llama-cpp-python — tool deltas arrive
    # as partial JSON and we'd have to reassemble. Cleaner: when tools are
    # requested, fall back to buffered mode and yield the full envelope once.
    if tools:
        kwargs = dict(
            messages=chat_messages,
            max_tokens=n_tokens,
            temperature=temp,
            top_p=config.TOP_P,
            repeat_penalty=1.1,
            tools=tools,
            tool_choice="auto",
        )
        with _llm_lock:
            resp = _llm.create_chat_completion(**kwargs)
        yield _emit_tool_call_text(resp["choices"][0]["message"])
        return

    # Acquire the lock for the entire streaming run — releasing it mid-stream
    # would let another caller barge in and corrupt the KV cache.
    with _llm_lock:
        for event in _llm.create_chat_completion(
            messages=chat_messages,
            max_tokens=n_tokens,
            temperature=temp,
            top_p=config.TOP_P,
            repeat_penalty=1.1,
            stream=True,
        ):
            delta = event.get("choices", [{}])[0].get("delta", {}).get("content")
            if delta:
                yield delta


def generate(messages: list, tools: Optional[list] = None,
             images: Optional[list] = None,
             max_new_tokens: Optional[int] = None,
             temperature: Optional[float] = None,
             grammar: Optional[str] = None) -> str:
    """Call Gemma 4 (via llama.cpp) and return raw output.

    If images are passed and a vision handler is loaded, each image is encoded
    into the last user message as an OpenAI-style image_url content block.
    If no vision handler is available, returns a helpful placeholder.

    max_new_tokens: per-call override for config.MAX_NEW_TOKENS.
    """
    if _llm is None:
        raise RuntimeError("Model not loaded. Call model_manager.load() first.")

    if images and _chat_handler is None:
        return (
            "Vision is unavailable in this build — no mmproj projector loaded.\n"
            "To enable photo input, download a Gemma 4 vision projector GGUF to "
            "./models/ (filename like mmproj-gemma-4-E2B-it.gguf) and restart."
        )

    chat_messages = _messages_to_prompt(messages, tools=tools)

    # Inject images into the last user message in OpenAI vision format
    if images and chat_messages:
        last = chat_messages[-1]
        if last.get("role") == "user":
            existing = last.get("content", "")
            if isinstance(existing, str):
                existing_text = existing
                new_content = []
            elif isinstance(existing, list):
                # Extract only the text parts; we'll rebuild with images first
                existing_text = "\n".join(
                    p.get("text", "") for p in existing
                    if isinstance(p, dict) and p.get("type") == "text"
                )
                new_content = []
            else:
                existing_text = str(existing)
                new_content = []
            for img in images:
                new_content.append({
                    "type": "image_url",
                    "image_url": {"url": _image_to_data_url(img)},
                })
            if existing_text.strip():
                new_content.append({"type": "text", "text": existing_text})
            last["content"] = new_content

    n_tokens = max_new_tokens or config.MAX_NEW_TOKENS
    temp = max(0.01, temperature if temperature is not None else config.TEMPERATURE)

    kwargs = dict(
        messages=chat_messages,
        max_tokens=n_tokens,
        temperature=temp,
        top_p=config.TOP_P,
        repeat_penalty=1.1,
    )
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"
    if grammar:
        # GBNF grammar — strictly constrains output tokens. Forces the model
        # into our <tool_call>{...}</tool_call> envelope regardless of any
        # tendency to paraphrase from RAG context.
        try:
            from llama_cpp import LlamaGrammar
            kwargs["grammar"] = LlamaGrammar.from_string(grammar)
        except Exception as e:
            print(f"Grammar load failed, falling back to free generation: {e}")
    with _llm_lock:
        resp = _llm.create_chat_completion(**kwargs)
    # When grammar is enforced the model returns the constrained string in
    # `content`, not in `tool_calls` — return that directly so the parser
    # can still find <tool_call>...</tool_call>.
    if grammar:
        return resp["choices"][0]["message"].get("content", "") or ""
    return _emit_tool_call_text(resp["choices"][0]["message"])


# ── Tool-call parsing (unchanged from previous implementation) ────────────────

def parse_tool_call(raw: str) -> Optional[dict]:
    """Extract first tool call from model output."""
    pattern = r"<tool_call>\s*(\{.*?\})\s*</tool_call>"
    match = re.search(pattern, raw, re.DOTALL)
    if not match:
        return None
    try:
        call = json.loads(match.group(1))
        return {
            "name": call.get("name", ""),
            "arguments": call.get("arguments", call.get("parameters", {})),
        }
    except json.JSONDecodeError:
        return None


_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"   # symbols & pictographs, emoji-misc, etc.
    "\U00002600-\U000027BF"   # misc symbols & dingbats
    "\U0001F000-\U0001F02F"   # mahjong/domino
    "\U0001F100-\U0001F1FF"   # enclosed alphanumerics
    "\U0001F900-\U0001F9FF"   # supplemental symbols
    "\U0001FA00-\U0001FA6F"
    "⌀-⏿"           # technical (incl. ⌚⌛)
    "⬀-⯿"           # arrows extended
    "]+",
    flags=re.UNICODE,
)


def strip_tool_tokens(raw: str) -> str:
    """Remove tool-call blocks, known special tokens, and decorative emojis from
    model output. The model is instructed to stay emoji-free, but small models
    sometimes ignore — this is a defense in depth so the UI stays professional.
    """
    cleaned = re.sub(r"<tool_call>.*?</tool_call>", "", raw, flags=re.DOTALL)
    cleaned = re.sub(r"<tool_response>.*?</tool_response>", "", cleaned, flags=re.DOTALL)
    # Match all common chat-template control tokens. We allow optional
    # surrounding "<|" / "|>" / "<" / ">", because Gemma may emit them either
    # as "<end_of_turn>" or "<|end_of_turn|>" or even bare "end_of_turn".
    _SPECIAL = re.compile(
        r"<\|?(?:"
        r"bos|eos|pad|unk|sep|cls|mask"
        r"|start_of_turn|end_of_turn"
        r"|im_start|im_end"
        r"|begin_of_text|end_of_text"
        r"|tool_call_end|tool_result"
        r")\|?>",
        flags=re.IGNORECASE,
    )
    cleaned = _SPECIAL.sub("", cleaned)
    # Fallback: catch fragments of those tokens that escaped the angle-bracket
    # form (e.g. tokenizer corruption leaving "ofturn" or "of_turn" tails).
    _GEMMA_LEAK = re.compile(
        r"\b(?:end[_\s]?of[_\s]?turn|start[_\s]?of[_\s]?turn|ofturn)\b",
        flags=re.IGNORECASE,
    )
    cleaned = _GEMMA_LEAK.sub("", cleaned)
    # Also kill any leading dot/punct left behind: "successfully.ofturn" →
    # "successfully" after the leak is stripped above; clean the trailing ".".
    cleaned = re.sub(r"([.!?,;:])\s*$", r"\1", cleaned)
    # Strip any decorative emoji/pictographic characters
    cleaned = _EMOJI_RE.sub("", cleaned)
    # Strip retrieved-note reference markers that leak from RAG context into the
    # model's output. Forms: [ref-1], [ref-1: "Title"], [ref: ...], [1], [^1].
    cleaned = re.sub(r"\s*\[ref(?:-\d+)?(?::[^\]]*)?\]", "", cleaned)
    cleaned = re.sub(r"\s*\[\^?\d+\]", "", cleaned)
    # Normalize bullet markers: "* item" → "- item". NiceGUI's Markdown parser
    # is finicky about asterisk-bullets when bold (**text**) follows immediately,
    # leaving the user staring at literal `* **Category:** Value` instead of a
    # rendered list. Hyphens are unambiguous.
    cleaned = re.sub(r"^(\s*)\*(\s+)", r"\1-\2", cleaned, flags=re.MULTILINE)
    # Balance bold markers on a per-line basis — if a line has an odd number of
    # ** it's almost certainly an unclosed marker, so we drop the orphan rather
    # than wrap the rest of the message in bold.
    lines = []
    for line in cleaned.split("\n"):
        if line.count("**") % 2 == 1:
            # Remove the last orphan ** in this line
            idx = line.rfind("**")
            line = line[:idx] + line[idx + 2:]
        lines.append(line)
    cleaned = "\n".join(lines)
    # Collapse the double-space residue left by removals
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned)
    return cleaned.strip()


# ── VRAM diagnostics ──────────────────────────────────────────────────────────

_nvml_handle = None  # lazy-initialized NVML device handle, reused per call


def vram_info() -> str:
    """Report VRAM usage from NVML (llama.cpp allocates outside of PyTorch).

    NVML is initialized once and the device handle cached — avoids the cost
    of re-init on every UI refresh tick.
    """
    global _nvml_handle
    try:
        import pynvml
        if _nvml_handle is None:
            pynvml.nvmlInit()
            _nvml_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        mem = pynvml.nvmlDeviceGetMemoryInfo(_nvml_handle)
        used = mem.used / 1024 ** 3
        total = mem.total / 1024 ** 3
        return f"{used:.1f} / {total:.0f} GB VRAM"
    except Exception:
        try:
            import torch
            if torch.cuda.is_available():
                total = torch.cuda.get_device_properties(0).total_memory / 1024 ** 3
                return f"~{total:.0f} GB GPU detected"
        except Exception:
            pass
        return "GPU info unavailable"


if __name__ == "__main__":
    load()
    out = generate([{"role": "user", "content": "Hello! What can you help me with?"}])
    print("\n--- Model output ---")
    print(strip_tool_tokens(out))
    print(f"\nVRAM: {vram_info()}")
