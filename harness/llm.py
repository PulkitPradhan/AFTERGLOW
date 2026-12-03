"""OpenAI-compatible Chat Completions HTTP client using Python stdlib."""

from dataclasses import dataclass
import json
import time
import urllib.error
import urllib.request
from typing import Any


class LLMError(Exception):
    """Raised when an LLM API request fails or returns an invalid payload."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class TokenUsage:
    """Token usage reported by an LLM provider."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TokenUsage | None":
        if not isinstance(data, dict):
            return None
        try:
            return cls(
                prompt_tokens=int(data.get("prompt_tokens") or 0),
                completion_tokens=int(data.get("completion_tokens") or 0),
                total_tokens=int(data.get("total_tokens") or 0),
            )
        except (TypeError, ValueError, OverflowError):
            return None


@dataclass(frozen=True)
class LLMResponse:
    """Parsed assistant message and optional usage metadata."""

    message: dict[str, Any]
    usage: TokenUsage | None = None
    raw: dict[str, Any] | None = None


def _extract_error_detail(raw_body: str) -> str:
    if not raw_body:
        return ""
    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError:
        return raw_body.strip()[:300]
    if isinstance(parsed, dict):
        err = parsed.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if parsed.get("message"):
            return str(parsed["message"])
    return raw_body.strip()[:300]


class LLMClient:
    """Direct HTTP client for OpenAI-compatible /chat/completions endpoints."""

    RETRY_DELAYS = (0.5, 1.0, 2.0)
    RATE_LIMIT_RETRY_WINDOW = 5.0

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        request_timeout: float = 120.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.request_timeout = request_timeout

    def chat_completions(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        """Send a Chat Completions request with bounded 429 retries."""
        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools

        body_bytes = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "afterglow/0.1",
        }

        retry_deadline: float | None = None

        for attempt in range(len(self.RETRY_DELAYS) + 1):
            timeout = self.request_timeout
            if retry_deadline is not None:
                timeout = min(timeout, retry_deadline - time.monotonic())
                if timeout <= 0:
                    break
            request = urllib.request.Request(
                url,
                data=body_bytes,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout) as resp:
                    raw_text = resp.read().decode("utf-8", errors="replace")
                return self._parse_response(raw_text)
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    if retry_deadline is None:
                        retry_deadline = time.monotonic() + self.RATE_LIMIT_RETRY_WINDOW
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    exc.close()
                    if attempt == len(self.RETRY_DELAYS):
                        break
                    delay = self.RETRY_DELAYS[attempt]
                    if retry_after:
                        try:
                            delay = max(delay, float(retry_after))
                        except ValueError:
                            pass
                    if delay >= retry_deadline - time.monotonic():
                        break
                    time.sleep(delay)
                    continue

                err_body = ""
                try:
                    with exc:
                        err_body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    err_body = ""
                detail = _extract_error_detail(err_body) or str(exc.reason or "")

                raise LLMError(
                    f"HTTP {exc.code} from LLM API: {detail}".strip(),
                    status=exc.code,
                ) from None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if retry_deadline is not None and time.monotonic() >= retry_deadline:
                    break
                raise LLMError(f"Failed to reach LLM API at {url}: {exc}") from None

        raise LLMError("HTTP 429 rate limit retries exhausted.", status=429)

    @staticmethod
    def _parse_response(raw_text: str) -> LLMResponse:
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Invalid JSON response from LLM API: {exc}") from None

        if not isinstance(data, dict):
            raise LLMError("Malformed LLM API response: expected JSON object.")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMError("Malformed LLM API response: missing non-empty 'choices' list.")

        first = choices[0]
        if not isinstance(first, dict) or not isinstance(first.get("message"), dict):
            raise LLMError("Malformed LLM API response: missing assistant 'message'.")

        usage = TokenUsage.from_dict(data.get("usage"))
        return LLMResponse(message=first["message"], usage=usage, raw=data)
