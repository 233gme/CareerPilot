"""LM Studio API client for CareerPilot Python tools.

Design rules (see IDEA.md / LM Studio integration scheme):
- Python calls Bonsai via LM Studio API (http://127.0.0.1:1234/v1),
  never via Hermes' internal port.
- Deterministic business logic stays in Python; the LLM only classifies
  / extracts / structures.
- Every result is validated by Python code before use.
- Unavailability of LM Studio must degrade gracefully (raise a typed
  error the caller can catch and fall back to pure-Python logic).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:1234/v1"
DEFAULT_MODEL = "prism-ml/bonsai-27b"
# Bonsai is a reasoning model: small max_tokens gets fully consumed by
# reasoning_tokens and content comes back empty. Keep a generous floor.
MIN_MAX_TOKENS = 2000
DEFAULT_TIMEOUT = 180.0

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


class LMStudioError(Exception):
    """Any LM Studio integration error (bad response, truncation, model mismatch)."""


class LMStudioUnavailable(LMStudioError):
    """LM Studio is not reachable — caller should degrade gracefully."""


@dataclass
class LMStudioResult:
    content: str
    model: str
    finish_reason: str | None = None
    usage: dict = field(default_factory=dict)


def extract_json(text: str) -> dict:
    """Parse JSON from an LLM reply that may be wrapped in ```json fences.

    Raises json.JSONDecodeError / ValueError if no valid JSON object is found.
    """
    match = _FENCE_RE.search(text)
    if match:
        text = match.group(1)
    text = text.strip()
    # Last resort: first {...} block in the text
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"No JSON object found in reply: {text[:120]!r}")
        text = text[start : end + 1]
    return json.loads(text)


class LMStudioClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = DEFAULT_TIMEOUT,
        max_tokens: int = 4000,
        client: httpx.Client | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max(max_tokens, MIN_MAX_TOKENS)
        self._client = client or httpx.Client(base_url=self.base_url, timeout=timeout)

    # -- low-level ---------------------------------------------------------
    def chat(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> LMStudioResult:
        """Single chat completion. Raises LMStudioUnavailable / LMStudioError."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max(max_tokens or self.max_tokens, MIN_MAX_TOKENS),
        }
        try:
            resp = self._client.post("/chat/completions", json=body)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            raise LMStudioUnavailable(f"LM Studio unreachable at {self.base_url}: {exc}") from exc

        return self._validate(data)

    def chat_json(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> dict:
        """chat() + strict validation: finish_reason, model id, JSON parse."""
        result = self.chat(prompt, system=system, temperature=temperature, max_tokens=max_tokens)
        return extract_json(result.content)

    def is_available(self) -> bool:
        try:
            self._client.get("/models")
            return True
        except httpx.HTTPError:
            return False

    # -- validation --------------------------------------------------------
    def _validate(self, data: dict) -> LMStudioResult:
        if not isinstance(data, dict) or "choices" not in data:
            raise LMStudioError(f"Unexpected API response: {str(data)[:200]}")
        choice = data["choices"][0]
        finish = choice.get("finish_reason")
        content = (choice.get("message") or {}).get("content") or ""

        # LM Studio silently falls back to the loaded model when the
        # requested id does not exist — detect the substitution.
        returned_model = data.get("model")
        if returned_model and returned_model != self.model:
            raise LMStudioError(
                f"Model mismatch: requested {self.model!r}, server returned {returned_model!r}"
            )
        if finish == "length":
            raise LMStudioError(
                "Response truncated (finish_reason=length) — raise max_tokens; "
                "reasoning model likely exhausted the budget"
            )
        if not content.strip():
            raise LMStudioError("Empty content from model")

        return LMStudioResult(
            content=content,
            model=returned_model or self.model,
            finish_reason=finish,
            usage=data.get("usage") or {},
        )