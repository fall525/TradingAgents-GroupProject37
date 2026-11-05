import threading
from types import MappingProxyType
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.outputs import LLMResult


class StatsCallbackHandler(BaseCallbackHandler):
    """Callback handler that tracks LLM calls, tool calls, and token usage."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self.llm_calls = 0
        self.tool_calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.usage_known_calls = 0

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        **kwargs: Any,
    ) -> None:
        """Increment LLM call counter when an LLM starts."""
        with self._lock:
            self.llm_calls += 1

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[Any]],
        **kwargs: Any,
    ) -> None:
        """Increment LLM call counter when a chat model starts."""
        with self._lock:
            self.llm_calls += 1

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """Extract token usage from LLM response."""
        try:
            generation = response.generations[0][0]
        except (IndexError, TypeError):
            return

        usage_metadata = None
        if hasattr(generation, "message"):
            message = generation.message
            if isinstance(message, AIMessage) and hasattr(message, "usage_metadata"):
                usage_metadata = message.usage_metadata

        if usage_metadata is not None:
            input_tokens = usage_metadata.get("input_tokens")
            output_tokens = usage_metadata.get("output_tokens")
            if all(isinstance(n, int) and not isinstance(n, bool) and n >= 0
                   for n in (input_tokens, output_tokens)):
                with self._lock:
                    self.tokens_in += input_tokens
                    self.tokens_out += output_tokens
                    self.usage_known_calls += 1

    def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        **kwargs: Any,
    ) -> None:
        """Increment tool call counter when a tool starts."""
        with self._lock:
            self.tool_calls += 1

    def get_stats(self) -> dict[str, Any]:
        """Return current statistics."""
        with self._lock:
            return {
                "llm_calls": self.llm_calls,
                "tool_calls": self.tool_calls,
                "tokens_in": self.tokens_in,
                "tokens_out": self.tokens_out,
            }


    def audit_snapshot(self):
        """Detached immutable aggregate; unknown usage never masquerades as zero."""
        with self._lock:
            known = self.usage_known_calls
            return MappingProxyType({
                "llm_calls": self.llm_calls, "tool_calls": self.tool_calls,
                "input_tokens": self.tokens_in if known else None,
                "output_tokens": self.tokens_out if known else None,
                "total_tokens": self.tokens_in + self.tokens_out if known else None,
                "usage_known_calls": known,
                "usage_coverage": known / self.llm_calls if self.llm_calls else None,
                "usage_status": ("complete" if known == self.llm_calls and known else
                                 "partial" if known else "unknown"),
                "sdk_attempts": "not_available",
            })
