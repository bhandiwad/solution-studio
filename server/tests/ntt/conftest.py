"""Explicit provider-boundary fixture for proposal contract unit tests.

Durable harness, tenant and role behaviour is covered by the scoped integration tests.
"""
from types import SimpleNamespace
import pytest


@pytest.fixture
def design_provider_boundary(monkeypatch):
    from services.ntt import ai, conversation

    async def complete(purpose, messages, *, schema=None, max_tokens=6000, timeout=60, **kwargs):
        provider = ai.PlatformProvider({purpose: schema})
        result = await provider.generate(
            SimpleNamespace(model_ref=purpose, model_name='fixture'), messages[0][1],
            [{'role': 'user', 'content': message[1]} for message in messages[1:]], [], max_tokens, timeout)
        return SimpleNamespace(content=result.text, response_metadata={})

    monkeypatch.setattr(ai, 'complete', complete)
