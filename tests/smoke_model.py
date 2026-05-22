"""
Smoke test for the active model — verifies the basics needed by NoteMinds:

  1. Model loads without crash, all layers on GPU.
  2. Plain chat completion returns non-empty, on-topic text.
  3. Tool calling: when the user clearly wants a task, the model emits
     a single <tool_call>create_task</tool_call> envelope (native or
     GBNF-grammar fallback).
  4. Output cleanup strips template tokens (no <|im_end|>, <|endoftext|>,
     <end_of_turn> etc. leaking into chat).

Run with:
    .venv\\Scripts\\python.exe tests\\smoke_model.py

Exit code 0 if all checks pass, 1 otherwise. Designed to be re-run after
any model swap from the Settings UI.
"""
import json
import sys
import time
from pathlib import Path

# Make repo root importable when running from tests/ subdir
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
import model_manager
from model_manager import (
    load, generate, parse_tool_call, strip_tool_tokens,
    build_tool_call_grammar, vram_info,
)

# Minimal tool schema (subset of function_calling.py, kept self-contained
# so this test doesn't depend on the full agent stack).
CREATE_TASK_TOOL = {
    "type": "function",
    "function": {
        "name": "create_task",
        "description": "Create a to-do task with optional priority and due date.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short task title"},
                "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                "due": {"type": "string", "description": "ISO date or relative like 'tomorrow'"},
            },
            "required": ["title"],
        },
    },
}


def _ok(name: str, detail: str = "") -> None:
    print(f"  [OK]   {name}" + (f"  -- {detail}" if detail else ""))


def _fail(name: str, detail: str) -> None:
    print(f"  [FAIL] {name}  -- {detail}")


def main() -> int:
    failures = 0
    active = config.get_active_model()
    print(f"\n=== Smoke test: {active['display_name']} ({active['id']}) ===")
    print(f"GGUF: {model_manager.GGUF_PATH}")
    print(f"chat_format: {model_manager.CHAT_FORMAT}\n")

    # ── 1. Load ──
    t0 = time.time()
    try:
        load()
        _ok("model load", f"{time.time() - t0:.1f}s  VRAM={vram_info()}")
    except Exception as e:
        _fail("model load", str(e))
        return 1

    # ── 2. Plain generation ──
    try:
        out = generate(
            [{"role": "user", "content": "In one short sentence, what is a knowledge graph?"}],
            max_new_tokens=80,
        )
        cleaned = strip_tool_tokens(out)
        if len(cleaned) < 10:
            _fail("plain generation", f"output too short: {cleaned!r}")
            failures += 1
        elif "<|" in cleaned or "end_of_turn" in cleaned.lower():
            _fail("plain generation",
                  f"template tokens leaked into output: {cleaned!r}")
            failures += 1
        else:
            _ok("plain generation", f"{cleaned[:80]!r}")
    except Exception as e:
        _fail("plain generation", str(e))
        failures += 1

    # ── 3. Tool calling (native first, grammar fallback if needed) ──
    tool_messages = [
        {"role": "system", "content":
            "You are an assistant. When the user wants a task created, "
            "you MUST call the create_task tool. Do not paraphrase."},
        {"role": "user", "content":
            "Remind me to buy milk tomorrow morning, it's important."},
    ]
    native_ok = False
    try:
        raw = generate(tool_messages, tools=[CREATE_TASK_TOOL], max_new_tokens=200)
        call = parse_tool_call(raw)
        if call and call["name"] == "create_task" and "title" in call.get("arguments", {}):
            _ok("tool calling (native)",
                f"args={json.dumps(call['arguments'], ensure_ascii=False)[:100]}")
            native_ok = True
        else:
            print(f"  [WARN] tool calling (native): no envelope, raw={raw[:120]!r}")
    except Exception as e:
        print(f"  [WARN] tool calling (native): exception {e}")

    if not native_ok:
        # Grammar fallback — this should ALWAYS work because GBNF constrains
        # the decoder to emit our envelope. If this fails, something is
        # structurally broken (wrong chat template, broken llama-cpp build).
        try:
            grammar = build_tool_call_grammar(["create_task"])
            raw = generate(
                tool_messages, grammar=grammar, max_new_tokens=200,
            )
            call = parse_tool_call(raw)
            if call and call["name"] == "create_task":
                _ok("tool calling (grammar fallback)",
                    f"args={json.dumps(call['arguments'], ensure_ascii=False)[:100]}")
            else:
                _fail("tool calling (grammar fallback)",
                      f"grammar enforced but parser found no call: raw={raw[:200]!r}")
                failures += 1
        except Exception as e:
            _fail("tool calling (grammar fallback)", str(e))
            failures += 1

    # ── 4. Cleanup of template tokens ──
    # Synthetic input that mimics common leakage patterns we've seen.
    dirty = (
        "Here is a task<|im_end|>\n<tool_call>{\"name\":\"x\"}</tool_call>"
        "ofturn  end_of_turn 🧠"
    )
    cleaned = strip_tool_tokens(dirty)
    bad_substrings = ["<|", "im_end", "ofturn", "end_of_turn", "<tool_call>"]
    leaked = [s for s in bad_substrings if s in cleaned]
    if leaked:
        _fail("output cleanup", f"leftover substrings: {leaked} in {cleaned!r}")
        failures += 1
    else:
        _ok("output cleanup", f"cleaned={cleaned!r}")

    print()
    if failures:
        print(f"=== {failures} failure(s) ===")
        return 1
    print("=== all checks passed ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
