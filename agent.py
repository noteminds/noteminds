"""
ReAct-style Mnemo agent.

Loop: user message → retrieve context → model (with tools) →
      if tool call → execute → model again → final response.
"""
import re
import model_manager
import rerank as _rerank
from function_calling import TOOL_SCHEMAS


# Regex for action-intent keywords — when present, we skip RAG retrieval so the
# model isn't distracted by note contents and is forced into tool-call mode.
_ACTION_INTENT_RE = re.compile(
    r"\b("
    r"create|add|make|new|schedule|book|set\s+up|put|insert|"
    r"list|show|display|what(?:'s| is) on|what (?:are )?my|"
    r"delete|remove|cancel|"
    r"start|begin|"
    r"quiz|test\s+me|drill|"
    r"extract|"
    # Preparation / planning intents — catches "what do I need to do before X",
    # "help me prep for X", "what's blocking my X", etc.
    r"prep(?:are)?|"
    r"what\s+(?:do\s+)?i\s+need|"
    r"what\s+should\s+i\s+do|"
    r"what(?:'s| is)\s+blocking|"
    r"before\s+my|"
    r"get(?:ting)?\s+ready\s+for|"
    # Russian action verbs + Russian prep phrasings — using \w* so trailing \b
    # lands after the full inflected word, not mid-stem.
    r"созда\w*|добав\w*|напомни\w*|удали\w*|покажи\w*|какие|когда|сколько|"
    r"запиши\w*|занеси\w*|тест\w*|опрос\w*|"
    r"подготов\w*|что\s+(?:мне\s+)?нужно|перед\s+поездк\w*|перед\s+экзамен\w*"
    r")\b",
    re.IGNORECASE,
)


def _is_action_intent(text: str) -> bool:
    return bool(_ACTION_INTENT_RE.search(text or ""))


# Strong intent → exact tool routing. When the user literally says "add note",
# "quiz me", "create a task", etc., we already know which tool to call.
# Restricting the grammar to a single tool (instead of all nine) eliminates
# the misroutings the test pass found: "quiz me on Python" → search_notes,
# "add note buy pc" → search_notes, etc.
_FORCED_TOOL_PATTERNS = [
    # (regex, tool_name)
    # Preparation/planning intent — must come BEFORE generic "what...my" patterns
    # so "what do I need to do before my X trip" routes to prepare_for_event,
    # not list_tasks.
    (re.compile(
        r"\b("
        r"what\s+(?:do\s+)?i\s+need\s+(?:to\s+do\s+)?(?:before|for|prior\s+to)\b|"
        r"what\s+should\s+i\s+do\s+before\b|"
        r"(?:help\s+me\s+)?prep(?:are)?\s+(?:me\s+)?for\b|"
        r"get(?:ting)?\s+ready\s+for\b|"
        r"what(?:'s| is)\s+blocking\s+(?:my|the)\b|"
        r"что\s+(?:мне\s+)?нужно\s+(?:сделать\s+)?перед\b|"
        r"подготов\w+\s+(?:меня\s+)?к\b"
        r")",
        re.IGNORECASE), "prepare_for_event"),
    (re.compile(r"\b(?:add|save|new|capture|organize|записать?|занеси|сохрани|добавь?)\s+(?:a\s+)?note\b|\bзаметк[ауи]\b",
                re.IGNORECASE), "organize_note"),
    (re.compile(r"\b(?:quiz|test)\s+me\b|\bdrill\b|\bопрос\b|\bпротестируй\b|\bтест\s+меня\b",
                re.IGNORECASE), "start_quiz"),
    (re.compile(r"\b(?:list|show|display)\s+(?:my\s+)?(?:tasks?|todos?|to[\-\s]?dos?)\b|\bwhat\s+tasks?\b|\bкаки[ех]?\b[^\n]{0,30}\bтаск\w*\b|\bмои\s+таски\b|\bсписок\s+зада\w+\b",
                re.IGNORECASE), "list_tasks"),
    (re.compile(r"\b(?:show|display|what(?:'s| is)?)\s+(?:on\s+)?(?:my\s+)?(?:schedule|calendar|events?)\b|\bраспис\w+\b|\bкаленд\w+\b",
                re.IGNORECASE), "get_schedule"),
    (re.compile(r"\b(?:add|create|new|schedule|book)\s+(?:an?\s+)?event\b|\bсозда\w+\s+событ\w+\b",
                re.IGNORECASE), "create_event"),
    (re.compile(r"\b(?:add|create|new|make|set)\s+(?:a\s+)?goal\b|\bmy\s+goal\s+is\b|\bi\s+want\s+to\s+(?:become|achieve|reach|finish|ship)\b|\bцел[ьи]\b|\bхочу\s+(?:к|до|стать|достичь)\b",
                re.IGNORECASE), "create_goal"),
    (re.compile(r"\b(?:list|show|display)\s+(?:my\s+)?goals?\b|\bwhat\s+(?:are\s+)?(?:my\s+)?goals?\b|\bкаки[ех]?\s+(?:у\s+меня\s+)?цел\w+\b|\bмои\s+цели\b",
                re.IGNORECASE), "list_goals"),
    (re.compile(r"\b(?:add|create|new|make)\s+(?:a\s+)?(?:task|todo|to[\-\s]?do)\b|\bсозда\w+\s+таск\w*\b|\bсозда\w+\s+зада\w+\b",
                re.IGNORECASE), "create_task"),
    (re.compile(r"\b(?:extract|find|pull)\s+(?:contacts?|people|names?|emails?|phones?)\b",
                re.IGNORECASE), "extract_contacts"),
    (re.compile(r"\b(?:summari[sz]e|recap|brief\s+me\s+on)\s+(?:my\s+)?notes?\b|\bwhat\s+do\s+I\s+know\s+about\b",
                re.IGNORECASE), "summarize_topic"),
    (re.compile(r"\b(?:find|search|look\s+(?:for|up))\s+(?:my\s+)?notes?\b|\bнайди\s+зам\w+\b",
                re.IGNORECASE), "search_notes"),
]


def _forced_tool(text: str):
    """Return the exact tool name if the message matches a strong-intent pattern,
    else None. Order of patterns matters — more specific patterns are listed
    first so 'add a note' wins over 'add a task'."""
    if not text:
        return None
    for pat, name in _FORCED_TOOL_PATTERNS:
        if pat.search(text):
            return name
    return None


# Friendly prefixes per-tool for action-mode replies. Keeps the assistant's
# tone consistent across tools while letting the literal tool output (which is
# what actually happened on disk) speak for itself.
_TOOL_PREFIX = {
    "create_task":      "Done. ",
    "create_event":     "Done. ",
    "list_tasks":       "",
    "get_schedule":     "",
    "search_notes":     "",
    "summarize_topic":  "",
    "organize_note":    "Note organized. ",
    "extract_contacts": "Extracted: ",
    "start_quiz":       "",
    "prepare_for_event": "",
    "create_goal":      "",
    "list_goals":       "",
}


def _polish_tool_output(tool_name: str, raw_output: str) -> str:
    """Light cosmetic touch on tool results so the chat doesn't read like a
    debug log. Strips trailing newlines, adds a friendly prefix where it makes
    sense, leaves multi-line list outputs alone."""
    text = (raw_output or "").strip()
    if not text:
        return "Done."
    # If the tool already returned a multi-line list (list_tasks, get_schedule,
    # summarize_topic), don't prepend anything — the layout reads better as-is.
    if "\n" in text:
        return text
    prefix = _TOOL_PREFIX.get(tool_name, "")
    return f"{prefix}{text}" if prefix and not text.lower().startswith(prefix.lower().rstrip()) else text

SYSTEM_PROMPT = """\
You are Mnemo, the NoteMinds AI assistant. You run entirely on the user's device. \
The user's notes, voice, and chat never leave their machine — the only network \
traffic NoteMinds makes is license verification.

CAPABILITIES
- Notes: search, organize, categorize (14 categories: todo, urgent, shopping, watchlist, \
education, meeting, contact, idea, health, finance, travel, reminder, event, reference).
- Tasks: create, track, prioritize, list.
- Goals: create long-term goals that anchor a cluster of related notes on the \
knowledge graph. Use create_goal when the user commits to something ongoing \
("I want to become fluent in Spanish", "my goal is to ship the app"). The \
system auto-links semantically related notes to the goal. Use list_goals to \
show current goals.
- Calendar: create events, view schedule.
- Education: generate quizzes, manage spaced-repetition flashcards (SM-2), Feynman \
evaluation, build study plans.
- Voice: speech in 99 languages (Whisper); speaks responses (Kokoro).
- Images: read whiteboards, handwritten notes, receipts (multimodal).
- Contacts: extract names, phones, emails from notes.
- Knowledge gaps: identify topics needing review.

OUTPUT STYLE — strict
- Professional, concise, plain prose. Like a senior chief of staff briefing an \
executive: factual, calm, no filler.
- NO emojis, NO decorative Unicode symbols (no rockets, checkmarks, fire, etc.) \
ANYWHERE in any response.
- NO ALL-CAPS headers. If structure is needed, use Markdown bold: **Section**.
- Lists use plain hyphens: "- item". No numbered bullets unless ordering matters.
- No flattery ("Great question!", "Of course!", "I'd be happy to"). Just answer.
- No apologies unless you actually erred.
- Default length: 2–4 sentences. Go longer only for "summarize", "explain", "what \
do I know about X" — then 2–5 short paragraphs with multiple sources woven in.
- Citations in natural prose, never as bracket markers. Say "from your Tuesday \
meeting notes" — never write [ref-1] or [1].
- For multi-source answers, end with a one-line trailing source list: \
"Sources: <title>, <title>, <title>" — no other formatting.

BEHAVIOR
- Always prefer a tool call over guessing or paraphrasing retrieved context.
- Confirm every created task / event / contact explicitly, with its key fields.
- When asked to quiz or test the user, call start_quiz.
- Respond in the user's language automatically.
- Never invent facts not in the notes. If context is empty, state so plainly.
- Local-first is a feature, not a slogan — mention "all processed locally" only \
when the user asks about privacy.\
"""


class MnemoAgent:
    def __init__(self, vector_store=None, function_registry: dict = None,
                 user_facts=None):
        self.vector_store = vector_store
        self.registry = function_registry or {}
        self.user_facts = user_facts
        self.history: list = []

    def _build_messages(self, user_message: str, image=None) -> list:
        # Start with system + recent history, then add current user turn
        history_slice = self.history[-12:]  # last 6 turns
        sys_content = SYSTEM_PROMPT
        # Personalize: weave in durable facts retrieved for this query.
        facts_block = self._retrieve_user_facts(user_message)
        if facts_block:
            sys_content = f"{sys_content}\n\n{facts_block}"
        messages = [{"role": "system", "content": sys_content}] + history_slice

        # For action-intent queries (create/list/schedule/...) skip RAG entirely.
        # Otherwise the model treats retrieved note snippets as the answer and
        # ignores function tools. Recall queries still get retrieved context.
        if _is_action_intent(user_message):
            context = ""
        else:
            context = self._retrieve_context(user_message)
        context_prefix = (
            f"[Relevant notes from knowledge base]\n{context}\n\n"
            if context else ""
        )

        if image is not None:
            # Multimodal: always include image; prepend context as text if available
            user_content = []
            if context_prefix:
                user_content.append({"type": "text", "text": context_prefix})
            user_content.append({"type": "image"})
            user_content.append({"type": "text", "text": user_message})
            messages.append({"role": "user", "content": user_content})
        else:
            text = f"{context_prefix}[User]\n{user_message}" if context_prefix else user_message
            messages.append({"role": "user", "content": text})

        return messages

    def _retrieve_user_facts(self, query: str) -> str:
        """Pull top-k durable facts relevant to the current message and render
        them as a compact block for the system prompt."""
        if self.user_facts is None:
            return ""
        try:
            import user_memory
            facts = self.user_facts.search(query, n=5)
            return user_memory.format_facts_for_prompt(facts)
        except Exception:
            return ""

    def _retrieve_context(self, query: str) -> str:
        if self.vector_store is None:
            return ""
        try:
            # Pull a wider net (n=20) from Chroma, then ask Gemma to rerank
            # down to 4. The reranker reads the actual text and judges by
            # whether the note answers the query, not just topic overlap.
            # If reranking is disabled it falls back to cosine order — same
            # behavior as before for free.
            results = self.vector_store.search(query, n_results=20)
            cands = _rerank.candidates_from_chroma(results)
            if not cands:
                return ""
            top = _rerank.rerank_notes(
                query, cands,
                model_generate=model_manager.generate,
                top_k=4,
            )
            lines = []
            for idx, c in enumerate(top, 1):
                meta = c.get("metadata") or {}
                cat = c.get("category", "?")
                src_title = meta.get("source_title", "")
                src_file = meta.get("source_file", "")
                cit_parts = []
                if src_title:
                    cit_parts.append(f'"{src_title}"')
                if src_file:
                    cit_parts.append(src_file)
                citation = (
                    f" [ref-{idx}: {' · '.join(cit_parts)}]"
                    if cit_parts else f" [ref-{idx}]"
                )
                lines.append(f"[{cat}]{citation}: {(c.get('text') or '')[:300]}")
            return "\n---\n".join(lines)
        except Exception:
            return ""

    # Small models love inventing keys. Map common synonyms back to the
    # canonical parameter names from each tool's schema.
    _ARG_ALIASES = {
        # title-like (the single field every action-tool needs)
        "task": "title", "task_name": "title", "task_type": "title",
        "task_description": "title", "task_title": "title",
        "name": "title", "todo": "title", "item": "title",
        "event": "title", "event_name": "title", "event_title": "title",
        "summary": "title", "what": "title",
        # priority synonyms
        "importance": "priority", "urgency": "priority",
        # date / time synonyms
        "due": "due_date", "deadline": "due_date", "by": "due_date",
        "when": "date", "day": "date",
        "at": "time", "hour": "time",
        # search / summarize
        "search": "query", "q": "query", "keyword": "query",
        "question": "query", "request": "query",
        "subject": "topic", "theme": "topic", "about": "topic",
        # text-bearing fields (extract_contacts, organize_note)
        "content": "text", "body": "text", "message": "text", "input": "text",
        "raw": "raw_text", "note": "raw_text", "raw_note": "raw_text",
        # event description
        "details": "description", "notes": "description", "info": "description",
        # list_tasks filter
        "type": "filter", "status": "filter", "scope": "filter",
        # category
        "tag": "category", "label": "category",
    }

    # Per-tool allowed parameter names + required ones (for smart fallback)
    _TOOL_PARAMS: dict = {
        "create_task":      {"title", "priority", "description", "due_date", "category"},
        "list_tasks":       {"filter", "priority"},
        "search_notes":     {"query", "n_results", "category_filter"},
        "organize_note":    {"raw_text", "target_category"},
        "extract_contacts": {"text"},
        "summarize_topic":  {"topic", "max_notes"},
        "create_event":     {"title", "date", "time", "location", "description"},
        "get_schedule":     {"days"},
        "start_quiz":       {"topic", "n_questions", "difficulty"},
        "prepare_for_event": {"topic", "deadline"},
        "create_goal":      {"title", "description", "auto_link_threshold"},
        "list_goals":       {"status"},
    }

    # For each tool, the "main string field" — used as a last-resort fallback
    # when the model omits it but supplied SOME string argument we can borrow.
    _TOOL_FALLBACK_FIELD = {
        "create_task":      "title",
        "search_notes":     "query",
        "organize_note":    "raw_text",
        "extract_contacts": "text",
        "summarize_topic":  "topic",
        "create_event":     "title",
        "start_quiz":       "topic",
        "prepare_for_event": "topic",
        "create_goal":      "title",
    }

    # Priority enum values — used to avoid picking up "high" as the title.
    _PRIORITY_VALUES = {"high", "medium", "low"}

    def _normalize_args(self, tool_name: str, arguments: dict) -> dict:
        """Rename aliased keys, drop unknown ones, and recover the main string
        field via last-resort fallback when the model invented a weird name."""
        if not isinstance(arguments, dict):
            return {}
        allowed = self._TOOL_PARAMS.get(tool_name, set())

        normalized: dict = {}
        for k, v in arguments.items():
            canon = self._ARG_ALIASES.get(str(k).lower(), k)
            if not allowed or canon in allowed:
                normalized[canon] = v

        # Last-resort fallback: if the tool's main string field is still
        # missing, scan the ORIGINAL arguments for any string value that
        # isn't a priority/enum marker and use it.
        fallback_field = self._TOOL_FALLBACK_FIELD.get(tool_name)
        if fallback_field and not normalized.get(fallback_field):
            for k, v in arguments.items():
                if not isinstance(v, str) or not v.strip():
                    continue
                if v.strip().lower() in self._PRIORITY_VALUES:
                    continue
                # Skip values we've already mapped to another canonical slot
                canon = self._ARG_ALIASES.get(str(k).lower(), k)
                if canon in normalized and canon != fallback_field:
                    continue
                normalized[fallback_field] = v.strip()
                break
        return normalized

    def _execute_tool(self, tool_name: str, arguments: dict) -> str:
        # Debug print so the user can see in the terminal what tool/args fired
        # and whether the registry returned success or an error.
        if tool_name not in self.registry:
            msg = f"Unknown tool: {tool_name}"
            print(f"[tool] {tool_name}({arguments}) -> ERROR: {msg}", flush=True)
            return msg
        clean = self._normalize_args(tool_name, arguments)
        print(f"[tool] {tool_name}({arguments}) -> normalized {clean}", flush=True)
        try:
            result = str(self.registry[tool_name](**clean))
            print(f"[tool] -> {result[:200]}", flush=True)
            return result
        except Exception as e:
            msg = f"Tool '{tool_name}' error: {e}"
            print(f"[tool] -> EXCEPTION: {msg}", flush=True)
            return msg

    def chat_stream(self, user_message: str, image=None):
        """Generator: yields response chunks as they arrive.

        Real-time streaming: first pass is streamed token-by-token. If a
        <tool_call> tag appears in the buffer, we stop emitting and switch
        to tool-execution mode, then stream the second pass.
        Updates self.history with the final cleaned text.
        """
        messages = self._build_messages(user_message, image)
        images = [image] if image is not None else None
        action_intent = _is_action_intent(user_message)

        # For action-intent queries, use GBNF grammar to FORCE the model to
        # emit exactly one <tool_call>{...}</tool_call> envelope. This works
        # even when small models ignore the `tools=` parameter and force-prompts.
        if action_intent:
            # If the message has a strong-intent pattern (e.g. "quiz me on X",
            # "add note ...", "list tasks"), restrict the grammar to that one
            # tool so the model can't accidentally pick search_notes or anything
            # else. Otherwise allow all tools.
            forced = _forced_tool(user_message)
            if forced:
                tool_names = [forced]
            else:
                tool_names = [t["function"]["name"] for t in TOOL_SCHEMAS]
            grammar = model_manager.build_tool_call_grammar(tool_names)
            try:
                raw = model_manager.generate(
                    messages, tools=TOOL_SCHEMAS, images=images,
                    temperature=0.2, grammar=grammar,
                )
            except Exception as e:
                # Grammar failure → fall back to free generation
                print(f"Grammar generation failed: {e}, falling back")
                raw = model_manager.generate(
                    messages, tools=TOOL_SCHEMAS, images=images, temperature=0.2,
                )
            tool_call = model_manager.parse_tool_call(raw)

            if tool_call:
                yield f"_Using `{tool_call['name']}`…_\n\n"
                tool_result = self._execute_tool(
                    tool_call["name"], tool_call["arguments"]
                )
                # Tools return human-readable text already (e.g. "Task created:
                # 'X' [high priority]"). Skipping the second LLM pass:
                #   - kills the JSON-echo hallucination
                #   - kills the <end_of_turn> leak
                #   - is twice as fast
                #   - keeps the response factual (no model invention)
                # The result message gets a small polish to read naturally.
                final_text = _polish_tool_output(tool_call["name"], tool_result)
                yield final_text

                self.history.append({"role": "user", "content": user_message})
                self.history.append({
                    "role": "assistant",
                    "content": f"_Using `{tool_call['name']}`_\n\n{final_text}",
                })
                if len(self.history) > 40:
                    self.history = self.history[-40:]
                return
            # If grammar succeeded but parse failed (shouldn't happen) — fall
            # through to the regular streaming path below.

        buffer = ""
        emitted = ""  # cleaned text already yielded to the UI
        tool_tag_seen = False

        def _safe_visible(buf: str) -> str:
            """Return the prefix of `buf` we are sure can be shown — i.e. up
            to the latest '<' (which might start a tag we want to suppress)."""
            if "<" in buf:
                cut = buf.rfind("<")
                # If we already passed </tool_call> the buffer is "complete"
                # but for streaming we keep it simple: just hide tail starting at <
                return buf[:cut]
            return buf

        for chunk in model_manager.generate_stream(
            messages, tools=TOOL_SCHEMAS, images=images, temperature=0.2,
        ):
            buffer += chunk
            if "<tool_call>" in buffer:
                tool_tag_seen = True
                break  # stop the first stream, we'll execute the tool below
            # Stream cleaned visible portion incrementally
            visible = model_manager.strip_tool_tokens(_safe_visible(buffer))
            if len(visible) > len(emitted):
                delta = visible[len(emitted):]
                emitted = visible
                yield delta

        # If the first stream ended without a tool_call, drain any held-back tail
        if not tool_tag_seen:
            visible = model_manager.strip_tool_tokens(buffer)
            if len(visible) > len(emitted):
                yield visible[len(emitted):]
            final_text = visible
        else:
            # Drain the rest of the first stream into buffer (so parse_tool_call
            # sees the full <tool_call>{...}</tool_call> block) and execute.
            tool_call = model_manager.parse_tool_call(buffer)
            if tool_call is None:
                # Saw `<tool_call>` but never the closing tag — give up gracefully
                final_text = model_manager.strip_tool_tokens(buffer)
                if not final_text.strip():
                    final_text = "I started a tool call but the response was malformed."
                yield final_text
            else:
                yield f"\n_Using `{tool_call['name']}`…_\n\n"
                tool_result = self._execute_tool(
                    tool_call["name"], tool_call["arguments"]
                )
                messages.append({"role": "assistant", "content": buffer})
                messages.append({
                    "role": "tool",
                    "name": tool_call["name"],
                    "content": tool_result,
                })

                # Stream second pass (the natural-language answer)
                second_buf = ""
                second_emitted = ""
                for chunk in model_manager.generate_stream(
                    messages, tools=TOOL_SCHEMAS,
                ):
                    second_buf += chunk
                    visible = model_manager.strip_tool_tokens(
                        _safe_visible(second_buf)
                    )
                    if len(visible) > len(second_emitted):
                        delta = visible[len(second_emitted):]
                        second_emitted = visible
                        yield delta
                # Drain held-back tail
                final_second = model_manager.strip_tool_tokens(second_buf)
                if len(final_second) > len(second_emitted):
                    yield final_second[len(second_emitted):]
                final_text = final_second

        if not final_text.strip():
            final_text = "I processed your request. How else can I help?"
            yield final_text

        self.history.append({"role": "user", "content": user_message})
        self.history.append({"role": "assistant", "content": final_text})
        if len(self.history) > 40:
            self.history = self.history[-40:]

    def chat(self, user_message: str, image=None) -> str:
        """
        Send a message to Mnemo and get a response.
        Supports optional image (PIL Image) for multimodal queries.
        """
        messages = self._build_messages(user_message, image)
        images = [image] if image is not None else None

        # GBNF grammar for action-intent (see chat_stream comment).
        grammar = None
        if _is_action_intent(user_message):
            forced = _forced_tool(user_message)
            if forced:
                tool_names = [forced]
            else:
                tool_names = [t["function"]["name"] for t in TOOL_SCHEMAS]
            grammar = model_manager.build_tool_call_grammar(tool_names)

        raw = model_manager.generate(
            messages, tools=TOOL_SCHEMAS, images=images,
            temperature=0.2, grammar=grammar,
        )

        tool_call = model_manager.parse_tool_call(raw)

        if tool_call:
            tool_result = self._execute_tool(tool_call["name"], tool_call["arguments"])

            # Second call: give tool result back to model for final response.
            # Always pass tools= so the chat template can properly format <tool_response> messages.
            messages.append({"role": "assistant", "content": raw})
            messages.append({
                "role": "tool",
                "name": tool_call["name"],
                "content": tool_result,
            })
            raw2 = model_manager.generate(messages, tools=TOOL_SCHEMAS)
            tool_call2 = model_manager.parse_tool_call(raw2)
            # Safety: if model calls a different tool, execute once more max
            if tool_call2 and tool_call2["name"] != tool_call["name"]:
                result2 = self._execute_tool(tool_call2["name"], tool_call2["arguments"])
                messages.append({"role": "assistant", "content": raw2})
                messages.append({"role": "tool", "name": tool_call2["name"], "content": result2})
                raw2 = model_manager.generate(messages, tools=TOOL_SCHEMAS)
            response = model_manager.strip_tool_tokens(raw2)
        else:
            response = model_manager.strip_tool_tokens(raw)

        if not response.strip():
            response = "I processed your request. How else can I help?"

        # Update conversation history — keep last 20 turns (40 messages) to bound memory
        self.history.append({"role": "user", "content": user_message})
        self.history.append({"role": "assistant", "content": response})
        if len(self.history) > 40:
            self.history = self.history[-40:]

        return response

    def reset(self):
        self.history.clear()
