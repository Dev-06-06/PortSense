"""Groq (OpenAI-compatible) implementations of the provider-independent LLM interfaces."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
import json
import logging
from typing import Any

import httpx
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import PrivateAttr

from app.core.config import (
    AppSettings,
    ProviderSettings,
    get_settings,
)
from app.llm.providers.base import (
    ChatModelAdapter,
    GenerationRequest,
    GenerationResponse,
    LLMProviderError,
    Message,
    ModelCapabilities,
    ProviderCredentialsError,
    ProviderQuotaError,
    ProviderTimeoutError,
    TextGenerationProvider,
    TokenUsage,
)

logger = logging.getLogger(__name__)

DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"


class GroqProviderError(LLMProviderError):
    """Raised when Groq cannot satisfy a provider request."""


class GroqCredentialsError(GroqProviderError, ProviderCredentialsError):
    """Raised when required Groq credentials are missing or invalid."""


class GroqQuotaError(GroqProviderError, ProviderQuotaError):
    """Raised when Groq rejects a request due to rate limit or quota exhaustion."""


def _lc_message_to_openai(message: BaseMessage) -> dict[str, str]:
    content = message.content if isinstance(message.content, str) else json.dumps(message.content)
    if isinstance(message, SystemMessage):
        return {"role": "system", "content": content}
    if isinstance(message, AIMessage):
        return {"role": "assistant", "content": content}
    if isinstance(message, HumanMessage):
        return {"role": "user", "content": content}
    role = getattr(message, "type", "user")
    mapped = {"human": "user", "ai": "assistant", "system": "system"}.get(str(role).lower(), "user")
    return {"role": mapped, "content": content}


def _provider_messages_to_openai(request: GenerationRequest) -> list[dict[str, str]]:
    if request.prompt is not None:
        return [{"role": "user", "content": request.prompt}]
    out: list[dict[str, str]] = []
    for msg in request.messages:
        role = "assistant" if msg.role == "assistant" else ("system" if msg.role == "system" else "user")
        out.append({"role": role, "content": msg.content})
    return out


def _map_http_error(exc: Exception) -> LLMProviderError:
    if isinstance(exc, LLMProviderError):
        return exc
    if isinstance(exc, httpx.TimeoutException):
        return ProviderTimeoutError("Groq request timed out")
    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code
        detail = ""
        try:
            payload = exc.response.json()
            detail = str((payload.get("error") or {}).get("message") or "")
        except Exception:
            detail = exc.response.text[:200]
        if status_code in {401, 403}:
            return GroqCredentialsError(f"Groq authentication failed ({status_code}): {detail}")
        if status_code == 429:
            return GroqQuotaError(
                f"Groq rate limit or quota exceeded (429): {detail}",
                category="transient_rate_limit",
            )
        return GroqProviderError(f"Groq API error ({status_code}): {detail}")
    return GroqProviderError(f"Groq request failed: {type(exc).__name__}")


class _GroqLangChainChatModel(BaseChatModel):
    """Lightweight LangChain BaseChatModel backed by Groq's OpenAI-compatible API."""

    api_key: str
    model_name: str
    base_url: str = DEFAULT_GROQ_BASE_URL
    timeout_seconds: float = 30.0
    temperature: float | None = None
    max_tokens: int | None = None
    _json_mode: bool = PrivateAttr(default=False)

    @property
    def _llm_type(self) -> str:
        return "groq-chat"

    def _build_payload(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        *,
        stream: bool = False,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [_lc_message_to_openai(m) for m in messages],
            "stream": stream,
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        if stop:
            payload["stop"] = stop
        if json_mode or self._json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _parse_chat_result(self, data: Mapping[str, Any]) -> ChatResult:
        choices = data.get("choices") or []
        content = ""
        finish_reason = None
        if choices and isinstance(choices[0], Mapping):
            msg = choices[0].get("message") or {}
            content = str(msg.get("content") or "")
            finish_reason = choices[0].get("finish_reason")
        usage = data.get("usage") or {}
        usage_meta = {
            "input_tokens": int(usage.get("prompt_tokens") or 0),
            "output_tokens": int(usage.get("completion_tokens") or 0),
            "total_tokens": int(usage.get("total_tokens") or 0),
        }
        ai_msg = AIMessage(
            content=content,
            usage_metadata=usage_meta,
            response_metadata={"finish_reason": finish_reason, "model_name": self.model_name},
        )
        return ChatResult(generations=[ChatGeneration(message=ai_msg)])

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        _ = run_manager
        payload = self._build_payload(
            messages,
            stop=stop,
            stream=False,
            json_mode=bool(kwargs.get("json_mode", False)),
        )
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
                resp.raise_for_status()
                return self._parse_chat_result(resp.json())
        except Exception as exc:
            raise _map_http_error(exc) from exc

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        _ = run_manager
        payload = self._build_payload(
            messages,
            stop=stop,
            stream=False,
            json_mode=bool(kwargs.get("json_mode", False)),
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
                resp.raise_for_status()
                return self._parse_chat_result(resp.json())
        except Exception as exc:
            raise _map_http_error(exc) from exc

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        payload = self._build_payload(
            messages,
            stop=stop,
            stream=True,
            json_mode=bool(kwargs.get("json_mode", False)),
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                ) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if raw == "[DONE]":
                            break
                        try:
                            chunk_json = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk_json.get("choices") or []
                        if not choices:
                            continue
                        delta = (choices[0].get("delta") or {}).get("content")
                        if delta:
                            if run_manager:
                                await run_manager.on_llm_new_token(delta)
                            yield ChatGenerationChunk(message=AIMessageChunk(content=str(delta)))
        except Exception as exc:
            raise _map_http_error(exc) from exc


class GroqTextProvider(TextGenerationProvider):
    """TextGenerationProvider backed by Groq's OpenAI-compatible chat completions API."""

    provider_name = "groq"

    def __init__(
        self,
        settings: ProviderSettings | None = None,
        app_settings: AppSettings | None = None,
    ) -> None:
        self._app_settings = app_settings or get_settings()
        self._settings = settings or self._app_settings.generation
        self._api_key = (
            self._settings.api_key
            or self._app_settings.groq_api_key
        )
        self._model = str(self._settings.model or self._app_settings.groq_model or "").strip()

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        if not self._api_key:
            raise GroqCredentialsError("GROQ_API_KEY is not configured")
        if not (request.model or self._model):
            raise ValueError("Groq model is not configured in .env")

        messages = _provider_messages_to_openai(request)
        if request.structured_output is not None:
            schema_json = json.dumps(request.structured_output.schema)
            messages.insert(
                0,
                {
                    "role": "system",
                    "content": (
                        "Return only valid JSON matching this schema:\n"
                        f"{schema_json}"
                    ),
                },
            )

        payload: dict[str, Any] = {
            "model": request.model or self._model,
            "messages": messages,
        }
        if request.parameters.temperature is not None:
            payload["temperature"] = request.parameters.temperature
        if request.parameters.max_output_tokens is not None:
            payload["max_tokens"] = request.parameters.max_output_tokens
        if request.structured_output is not None:
            payload["response_format"] = {"type": "json_object"}

        try:
            with httpx.Client(timeout=self._settings.timeout_seconds) as client:
                resp = client.post(
                    f"{DEFAULT_GROQ_BASE_URL}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise _map_http_error(exc) from exc

        choices = data.get("choices") or []
        text = ""
        finish_reason = None
        if choices and isinstance(choices[0], Mapping):
            text = str((choices[0].get("message") or {}).get("content") or "")
            finish_reason = choices[0].get("finish_reason")

        structured = None
        if request.structured_output is not None and text.strip():
            try:
                structured = json.loads(text)
            except json.JSONDecodeError:
                structured = None

        usage_raw = data.get("usage") or {}
        return GenerationResponse(
            text=text,
            provider=self.provider_name,
            model=str(payload["model"]),
            structured_output=structured,
            usage={
                "prompt_tokens": int(usage_raw.get("prompt_tokens") or 0),
                "completion_tokens": int(usage_raw.get("completion_tokens") or 0),
                "total_tokens": int(usage_raw.get("total_tokens") or 0),
            },
            finish_reason=finish_reason,
        )


class GroqChatModelAdapter(ChatModelAdapter):
    """LangChain ChatModelAdapter backed by Groq's fast inference API."""

    provider_name = "groq"
    capabilities = ModelCapabilities(
        structured_output=True,
        structured_output_strict=False,
        tool_calling=True,
        streaming=True,
        multimodal=False,
    )

    def __init__(
        self,
        settings: ProviderSettings | None = None,
        app_settings: AppSettings | None = None,
    ) -> None:
        self._app_settings = app_settings or get_settings()
        self._settings = settings or self._app_settings.generation
        self._api_key = self._settings.api_key or self._app_settings.groq_api_key
        raw_model = str(self._settings.model or self._app_settings.groq_model or "").strip()
        if not raw_model:
            raise ValueError("Groq model is not configured in .env")
        self.model_name = raw_model
        self._chat_model: _GroqLangChainChatModel | None = None

    def get_chat_model(self) -> _GroqLangChainChatModel:
        if not self._api_key:
            raise GroqCredentialsError("GROQ_API_KEY is not configured")
        if self._chat_model is None:
            self._chat_model = _GroqLangChainChatModel(
                api_key=self._api_key,
                model_name=self.model_name,
                timeout_seconds=self._settings.timeout_seconds,
            )
        return self._chat_model

    def invoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        try:
            return self.get_chat_model().invoke(list(messages), **kwargs)
        except Exception as exc:
            raise self.normalize_error(exc) from exc

    async def ainvoke(self, messages: Sequence[Any], **kwargs: Any) -> Any:
        try:
            return await self.get_chat_model().ainvoke(list(messages), **kwargs)
        except Exception as exc:
            raise self.normalize_error(exc) from exc

    async def astream(self, messages: Sequence[Any], **kwargs: Any) -> AsyncIterator[str]:
        try:
            async for chunk in self.get_chat_model().astream(list(messages), **kwargs):
                content = getattr(chunk, "content", "")
                if isinstance(content, str) and content:
                    yield content
        except Exception as exc:
            raise self.normalize_error(exc) from exc

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        self.require_capability("structured_output")
        schema_dict = schema.model_json_schema() if hasattr(schema, "model_json_schema") else dict(schema)

        def _invoke_structured(messages: Sequence[Any]) -> Any:
            model = self.get_chat_model()
            instruction = SystemMessage(
                content=(
                    "You must respond with ONLY one valid JSON object matching this JSON Schema. "
                    "Do not include markdown fences or extra commentary.\n"
                    f"{json.dumps(schema_dict)}"
                )
            )
            ai_msg = model.invoke([instruction, *list(messages)], json_mode=True)
            raw_text = str(getattr(ai_msg, "content", "") or "").strip()
            if hasattr(schema, "model_validate_json"):
                return schema.model_validate_json(raw_text)
            return json.loads(raw_text)

        return RunnableLambda(_invoke_structured)

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        self.require_capability("tool_calling")
        return self.get_chat_model()

    def extract_usage(self, response: Any) -> TokenUsage:
        usage_meta = getattr(response, "usage_metadata", None) or {}
        if isinstance(usage_meta, Mapping) and usage_meta:
            return TokenUsage(
                prompt_tokens=int(usage_meta.get("input_tokens") or 0),
                completion_tokens=int(usage_meta.get("output_tokens") or 0),
                total_tokens=int(usage_meta.get("total_tokens") or 0),
            )
        return TokenUsage()

    def normalize_error(self, error: Exception) -> LLMProviderError:
        return _map_http_error(error)
