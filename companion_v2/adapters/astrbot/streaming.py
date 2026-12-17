"""Audit raw streaming chunks before AstrBot's lossy compatibility parser.

The native SDK still assembles the final completion. This transcript detects
missing ends, swallowed accumulator failures and mismatched tool arguments;
incremental content is offered only to the reply owner's structured decoder.
"""

from contextlib import aclosing
import copy
from inspect import isawaitable, Parameter, signature
from time import perf_counter
from types import SimpleNamespace

from .native import native_id


def _is_plain_component(comp) -> bool:
    if not isinstance(getattr(comp, "text", None), str):
        return False
    kind = getattr(comp, "type", None)
    kind_value = getattr(kind, "value", kind)
    if kind_value == "Plain":
        return True
    return type(comp).__name__ == "Plain"


def _clone_plain_with_text(comp, text: str):
    try:
        cloned = copy.copy(comp)
        cloned.text = text
        return cloned
    except Exception:
        pass
    try:
        return type(comp)(text=text)
    except Exception:
        pass
    try:
        return type(comp)(text)
    except Exception:
        pass
    try:
        comp.text = text
    except Exception:
        pass
    return comp


def _coalesce_plain_chain(chain) -> tuple[bool, bool, str | None]:
    """Merge consecutive Plain components in ``chain.chain`` without inserting spaces.

    Returns ``(changed, plain_only, coalesced_plain_text)``. Non-Plain components
    keep their exact positions so mixed text/image/tool chains stay intact.
    """
    components = getattr(chain, "chain", None)
    if not isinstance(components, list) or len(components) < 2:
        return False, False, None
    has_adjacent_plain = any(
        _is_plain_component(left) and _is_plain_component(right)
        for left, right in zip(components, components[1:])
    )
    if not has_adjacent_plain:
        return False, False, None
    merged = []
    idx = 0
    total = len(components)
    while idx < total:
        comp = components[idx]
        if not _is_plain_component(comp):
            merged.append(comp)
            idx += 1
            continue
        run_texts = [comp.text]
        end = idx + 1
        while end < total and _is_plain_component(components[end]):
            run_texts.append(components[end].text)
            end += 1
        if len(run_texts) > 1:
            merged.append(_clone_plain_with_text(comp, "".join(run_texts)))
        else:
            merged.append(comp)
        idx = end
    chain.chain = merged
    plain_only = len(merged) == 1 and _is_plain_component(merged[0])
    return True, plain_only, merged[0].text if plain_only else None


def _response_id(chunk):
    value = getattr(chunk, "id", None)
    if type(value) not in (str, int) or (isinstance(value, str) and not value.strip()):
        return None
    return native_id(value)


class StreamTranscript:
    def __init__(self, client, on_content=None):
        self.client = client
        self.stream = None
        self.response_id = None
        self.finish = None
        self.ended = False
        self.content = []
        self.calls = {}
        self.chars = 0
        self.visible_chars = 0
        self.on_content_called = False
        self.chunks = 0
        self.first_chunk_ms = None
        self._started_at = None
        self.usage_receipt = None
        self.refusal = False
        self.on_content = on_content

    def _fragment(self, value):
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("invalid stream fragment")
        self.chars += len(value)
        if self.chars > 1048576:
            raise ValueError("stream exceeds the bounded transcript")
        return value

    def observe(self, chunk):
        self.chunks += 1
        if self.first_chunk_ms is None and self._started_at is not None:
            self.first_chunk_ms = round((perf_counter() - self._started_at) * 1000, 1)
        if self.chunks > 262144:
            raise ValueError("stream has too many chunks")
        # Some relays omit the ID on content or usage frames. Only a real ID
        # can bind the stream, and a later blank frame cannot reset that binding.
        identifier = _response_id(chunk)
        if self.response_id is None:
            self.response_id = identifier
        if (identifier is not None and identifier != self.response_id) or len(chunk.choices) > 1:
            raise ValueError("stream changed response identity or choice")
        choice = chunk.choices[0] if chunk.choices else None
        usage = getattr(chunk, "usage", None) or getattr(choice, "usage", None)
        if usage is not None:
            if isinstance(usage, dict):
                details = usage.get("prompt_tokens_details")
                input_details = usage.get("input_tokens_details")
                usage = SimpleNamespace(prompt_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"), total_tokens=usage.get("total_tokens"),
                    prompt_tokens_details=SimpleNamespace(**details) if isinstance(details, dict) else details,
                    input_tokens_details=SimpleNamespace(**input_details) if isinstance(input_details, dict) else input_details,
                    cache_read_input_tokens=usage.get("cache_read_input_tokens"),
                    prompt_cache_hit_tokens=usage.get("prompt_cache_hit_tokens"),
                    cache_creation_input_tokens=usage.get("cache_creation_input_tokens"),
                    cache_creation_tokens=usage.get("cache_creation_tokens"),
                    cache_creation=SimpleNamespace(**usage["cache_creation"])
                        if isinstance(usage.get("cache_creation"), dict) else usage.get("cache_creation"))
            self.usage_receipt = SimpleNamespace(id=self.response_id, usage=usage)
        if choice is None:
            return
        if choice.index != 0:
            raise ValueError("stream changed choice index")
        delta = choice.delta
        if delta is not None:
            content = self._fragment(delta.content)
            calls = getattr(delta, "tool_calls", None) or ()
            refusal = self._fragment(getattr(delta, "refusal", None))
            self.refusal = self.refusal or bool(refusal)
            # Count reasoning too, but never expose it as user-visible content.
            reasoning = self._fragment(getattr(delta, "reasoning_content", None))
            if self.finish is not None and (content or calls or refusal or reasoning):
                raise ValueError("stream continued after its completion")
            self.content.append(content)
            if content:
                self.visible_chars += len(content)
            for position, call in enumerate(calls):
                index = getattr(call, "index", None)
                # Match the native adapter's Gemini/proxy compatibility rule.
                index = position if index is None else index
                if type(index) is not int or not 0 <= index < 8:
                    raise ValueError("stream tool index is unbounded")
                item = self.calls.setdefault(index, {"id": [], "name": [], "arguments": []})
                item["id"].append(self._fragment(getattr(call, "id", None)))
                kind = getattr(call, "type", None)
                if kind not in (None, "function"):
                    raise ValueError("stream contains an unsupported tool")
                function = getattr(call, "function", None)
                if function:
                    for field in ("name", "arguments"):
                        item[field].append(self._fragment(getattr(function, field, None)))
        finish = choice.finish_reason
        if finish is not None:
            if self.finish is not None or finish not in ("stop", "tool_calls", "length", "content_filter"):
                raise ValueError("stream has an invalid completion boundary")
            self.finish = finish

    async def create(self, **kwargs):
        if self.stream is not None or kwargs.get("stream") is not True:
            raise ValueError("stream transport must make exactly one streaming request")
        self.stream = await self.client.chat.completions.create(**kwargs)

        async def chunks():
            async for chunk in self.stream:
                self.observe(chunk)
                choice = chunk.choices[0] if chunk.choices else None
                if (self.on_content is not None and choice is not None and choice.delta is not None
                        and choice.delta.content and not self.calls and not self.refusal):
                    self.on_content_called = True
                    await self.on_content(choice.delta.content)
                yield chunk
            self.ended = True
        return chunks()

    def client_view(self):
        # Keep native preparation helpers' ordinary client properties accessible.
        transcript = self

        class ClientView:
            chat = SimpleNamespace(completions=SimpleNamespace(create=transcript.create))

            def __getattr__(self, name):
                return getattr(transcript.client, name)
        return ClientView()

    def verify(self, raw):
        if not self.ended or self.finish is None or len(raw.choices) != 1:
            raise ValueError("stream never completed")
        choice = raw.choices[0]
        # The SDK may keep the first frame's blank ID in the assembled response.
        assembled_id = _response_id(raw)
        if ((assembled_id is not None and assembled_id != self.response_id)
                or choice.finish_reason != self.finish
                or (choice.message.content or "") != "".join(self.content)):
            raise ValueError("native stream assembly lost or changed content")
        calls = choice.message.tool_calls or ()
        if sorted(self.calls) != list(range(len(calls))):
            raise ValueError("native stream assembly lost a tool")
        for index, call in enumerate(calls):
            expected = {key: "".join(value) for key, value in self.calls[index].items()}
            if (call.id != expected["id"] or call.function.name != expected["name"]
                    or call.function.arguments != expected["arguments"] or call.type != "function"):
                raise ValueError("native stream assembly changed a tool")

    async def query(self, native, payload, tools):
        native.client = self.client_view()
        self._started_at = perf_counter()
        final = None
        try:
            async with aclosing(native._query_stream(payload, tools, request_max_retries=1)) as responses:
                async for response in responses:
                    if getattr(response, "is_chunk", False):
                        continue
                    if final is not None:
                        raise ValueError("native stream emitted multiple final responses")
                    final = response
            if final is None:
                raise ValueError("native stream ended without a complete response")
            return final
        finally:
            if self.stream is not None:
                await self.stream.close()


class NativeStreamAccumulator:
    """Consume AstrBot native/compat SSE streams cleanly with automatic fallback support.

    Supports ``_query_stream(payload, tools, request_max_retries=1)`` (AstrBot's
    single-attempt native SSE surface for Gemini, OpenAI Responses, and custom
    native providers) and ``text_chat_stream(...)`` for compat/custom providers.
    Preserves full text, reasoning, tool calls, usage, response ID and candidate
    finish_reason identically to non-streaming calls.
    """

    def __init__(self, on_content=None):
        self.on_content = on_content
        self.chunks = 0
        self.chars = 0
        self.visible_chars = 0
        self.on_content_called = False
        self.first_chunk_ms = None
        self._started_at = None
        self.emitted = False
        self.usage_receipt = None

    @staticmethod
    def _chunk_text(item):
        chain = getattr(item, "result_chain", None)
        components = getattr(chain, "chain", None)
        if isinstance(components, list) and components:
            plain_texts = [comp.text for comp in components if _is_plain_component(comp)]
            if plain_texts:
                return "".join(plain_texts)
        getter = getattr(chain, "get_plain_text", None)
        if callable(getter):
            text = getter()
            if isinstance(text, str) and text:
                return text
        text = getattr(item, "completion_text", None)
        return text if isinstance(text, str) else ""

    @staticmethod
    def _normalize_final_text(final, text_parts):
        """Defend against legacy AstrBot Core joining consecutive Plain SSE chunks with spaces."""
        chain = getattr(final, "result_chain", None)
        coalesced, plain_only, merged_plain = _coalesce_plain_chain(chain) if chain is not None else (False, False, None)
        joined_chunks = "".join(text_parts) if text_parts else ""
        has_tools = bool(getattr(final, "tools_call_name", None))
        if coalesced:
            if plain_only and merged_plain is not None:
                target_text = joined_chunks if (text_parts and joined_chunks == merged_plain) else merged_plain
                if getattr(final, "completion_text", None) != target_text:
                    try:
                        final.completion_text = target_text
                    except Exception:
                        pass
            else:
                getter = getattr(chain, "get_plain_text", None)
                if callable(getter):
                    expected = getter()
                    if isinstance(expected, str) and getattr(final, "completion_text", None) != expected:
                        try:
                            final.completion_text = expected
                        except Exception:
                            pass
            return
        current = getattr(final, "completion_text", None)
        if not has_tools and text_parts:
            if not current:
                try:
                    final.completion_text = joined_chunks
                except Exception:
                    pass
            elif (
                len(text_parts) > 1
                and isinstance(current, str)
                and current == " ".join(text_parts)
                and current != joined_chunks
            ):
                try:
                    final.completion_text = joined_chunks
                except Exception:
                    pass

    @staticmethod
    def _filter_kwargs(fn, kwargs):
        try:
            params = signature(fn).parameters
        except (TypeError, ValueError):
            return kwargs
        if any(p.kind is Parameter.VAR_KEYWORD for p in params.values()):
            return kwargs
        return {k: v for k, v in kwargs.items() if k in params}

    @staticmethod
    def _preserve_raw_candidates(final, last_candidate_raw, last_raw):
        if not hasattr(final, "raw_completion"):
            try:
                final.raw_completion = last_candidate_raw or last_raw
            except Exception:
                pass
            return
        final_raw = getattr(final, "raw_completion", None)
        if final_raw is None:
            fallback = last_candidate_raw or last_raw
            if fallback is not None:
                try:
                    final.raw_completion = fallback
                except Exception:
                    pass
            return
        if last_candidate_raw is None or getattr(final_raw, "candidates", None):
            return
        # A trailing usage-only SSE chunk can carry empty candidates; keep the
        # candidate finish_reason from the last candidate chunk so length/safety
        # classifications remain accurate.
        candidates = getattr(last_candidate_raw, "candidates", None)
        if not candidates:
            return
        if hasattr(final_raw, "model_copy"):
            try:
                final.raw_completion = final_raw.model_copy(update={"candidates": candidates})
                return
            except Exception:
                pass
        try:
            final.raw_completion = SimpleNamespace(
                candidates=candidates,
                usage_metadata=getattr(final_raw, "usage_metadata", None),
            )
        except Exception:
            pass

    async def _open_stream(self, native, payload, tools, *, fallback_contexts=None, compat=False):
        if not compat:
            query_stream = getattr(native, "_query_stream", None)
            if callable(query_stream):
                stream = query_stream(payload, tools, request_max_retries=1)
                if isawaitable(stream):
                    stream = await stream
                return stream
        text_stream = getattr(native, "text_chat_stream", None)
        if callable(text_stream):
            contexts = fallback_contexts if fallback_contexts is not None else payload.get("messages", [])
            kwargs = {
                "prompt": None,
                "contexts": contexts,
                "model": payload.get("model"),
                "request_max_retries": 1,
            }
            if not compat:
                kwargs["func_tool"] = tools
            call_kwargs = self._filter_kwargs(text_stream, kwargs)
            stream = text_stream(**call_kwargs)
            if isawaitable(stream):
                stream = await stream
            return stream
        raise NotImplementedError("provider has no streaming transport")

    async def query(self, native, payload, tools, *, fallback_contexts=None, compat=False):
        self._started_at = perf_counter()
        stream = await self._open_stream(
            native, payload, tools, fallback_contexts=fallback_contexts, compat=compat,
        )
        final = None
        text_parts = []
        reasoning_parts = []
        last_id = None
        last_usage = None
        last_raw = None
        last_candidate_raw = None
        async with aclosing(stream) as responses:
            async for item in responses:
                self.emitted = True
                self.chunks += 1
                if self.first_chunk_ms is None and self._started_at is not None:
                    self.first_chunk_ms = round((perf_counter() - self._started_at) * 1000, 1)
                if self.chunks > 262144:
                    raise ValueError("stream has too many chunks")
                item_id = getattr(item, "id", None)
                if item_id:
                    last_id = item_id
                item_usage = getattr(item, "usage", None)
                if item_usage is not None:
                    last_usage = item_usage
                    self.usage_receipt = SimpleNamespace(id=last_id, usage=last_usage)
                item_raw = getattr(item, "raw_completion", None)
                if item_raw is not None:
                    last_raw = item_raw
                    if getattr(item_raw, "candidates", None):
                        last_candidate_raw = item_raw
                if getattr(item, "is_chunk", False):
                    delta = self._chunk_text(item)
                    if delta:
                        self.chars += len(delta)
                        self.visible_chars += len(delta)
                        if self.chars > 1048576:
                            raise ValueError("stream exceeds the bounded transcript")
                        text_parts.append(delta)
                        if self.on_content is not None:
                            self.on_content_called = True
                            await self.on_content(delta)
                    reasoning = getattr(item, "reasoning_content", None)
                    if isinstance(reasoning, str) and reasoning:
                        self.chars += len(reasoning)
                        if self.chars > 1048576:
                            raise ValueError("stream exceeds the bounded transcript")
                        reasoning_parts.append(reasoning)
                    continue
                if final is not None:
                    raise ValueError("native stream emitted multiple final responses")
                final = item

        if final is not None:
            if getattr(final, "usage", None) is None and last_usage is not None:
                try:
                    final.usage = last_usage
                except Exception:
                    pass
            if not getattr(final, "id", None) and last_id is not None:
                try:
                    final.id = last_id
                except Exception:
                    pass
            self._preserve_raw_candidates(final, last_candidate_raw, last_raw)
            self._normalize_final_text(final, text_parts)
            return final

        if self.chunks > 0:
            return SimpleNamespace(
                role="assistant",
                id=last_id,
                completion_text="".join(text_parts),
                reasoning_content="".join(reasoning_parts) or None,
                tools_call_name=[],
                tools_call_ids=[],
                tools_call_args=[],
                usage=last_usage,
                raw_completion=last_candidate_raw or last_raw,
                is_chunk=False,
            )

        raise ValueError("native stream ended without a complete response")


GeminiStreamAccumulator = NativeStreamAccumulator
