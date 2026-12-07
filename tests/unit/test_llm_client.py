import asyncio
import logging

from infrastructure.clients import llm_client as llm_client_module
from infrastructure.clients.llm_client import (
    LLMClient,
    LLMResult,
    LLMStreamChunk,
    OpenAIClient,
    _clamp_max_tokens,
    _parse_max_output_tokens,
    create_client,
)


def test_create_client_supports_deepseek_openai_compatible_api():
    client = create_client(
        provider="deepseek",
        api_key="test-key",
        api_base="https://api.deepseek.com/v1",
    )

    assert isinstance(client, OpenAIClient)
    assert client.api_key == "test-key"
    assert client.api_base == "https://api.deepseek.com/v1"


def test_clamp_max_tokens_caps_oversized_value():
    assert _clamp_max_tokens(16384) == 4096
    assert _clamp_max_tokens(8192) == 4096


def test_clamp_max_tokens_keeps_within_limit():
    assert _clamp_max_tokens(4096) == 4096
    assert _clamp_max_tokens(500) == 500


def test_clamp_max_tokens_non_positive_falls_back_to_default():
    assert _clamp_max_tokens(0) == 4096
    assert _clamp_max_tokens(-1) == 4096


def test_llm_client_generate_clamps_max_tokens(monkeypatch):
    captured = {}

    class FakeClient:
        async def generate(self, model, messages, temperature, max_tokens):
            captured["max_tokens"] = max_tokens
            return LLMResult(content="ok", prompt_tokens=1, completion_tokens=1, generation_time=0)

    monkeypatch.setattr(llm_client_module, "create_client", lambda *a, **k: FakeClient())

    client = LLMClient()
    asyncio.run(
        client.generate(
            provider="deepseek",
            model="glm-5.2",
            api_key="k",
            system_prompt="s",
            user_prompt="u",
            max_tokens=16384,
        )
    )
    assert captured["max_tokens"] == 4096


def test_llm_client_generate_stream_clamps_max_tokens(monkeypatch):
    captured = {}

    class FakeClient:
        async def generate_stream(self, model, messages, temperature, max_tokens):
            captured["max_tokens"] = max_tokens
            yield LLMStreamChunk(content="x", finish_reason="stop")

    monkeypatch.setattr(llm_client_module, "create_client", lambda *a, **k: FakeClient())

    async def run():
        client = LLMClient()
        async for _ in client.generate_stream(
            provider="deepseek",
            model="glm-5.2",
            api_key="k",
            system_prompt="s",
            user_prompt="u",
            max_tokens=8192,
        ):
            pass

    asyncio.run(run())
    assert captured["max_tokens"] == 4096


def test_parse_max_output_tokens_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("LLM_MAX_OUTPUT_TOKENS", raising=False)
    assert _parse_max_output_tokens() == 4096


def test_parse_max_output_tokens_uses_env(monkeypatch):
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "8192")
    assert _parse_max_output_tokens() == 8192


def test_parse_max_output_tokens_falls_back_on_invalid(monkeypatch):
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "abc")
    assert _parse_max_output_tokens() == 4096


def test_parse_max_output_tokens_falls_back_on_non_positive(monkeypatch):
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "0")
    assert _parse_max_output_tokens() == 4096


def test_clamp_max_tokens_warns_on_truncation(caplog, monkeypatch):
    monkeypatch.setattr(llm_client_module, "DEFAULT_MAX_OUTPUT_TOKENS", 4096)
    with caplog.at_level(logging.WARNING, logger="infrastructure.clients.llm_client"):
        result = _clamp_max_tokens(16384)
    assert result == 4096
    assert any("exceeds model output limit" in r.message for r in caplog.records)


def test_clamp_max_tokens_no_warning_when_within_limit(caplog, monkeypatch):
    monkeypatch.setattr(llm_client_module, "DEFAULT_MAX_OUTPUT_TOKENS", 4096)
    with caplog.at_level(logging.WARNING, logger="infrastructure.clients.llm_client"):
        _clamp_max_tokens(2048)
    assert not any("exceeds model output limit" in r.message for r in caplog.records)
