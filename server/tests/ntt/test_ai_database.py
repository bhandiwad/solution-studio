"""Production AI uses a separately validated ledger identity, never SET ROLE."""
from unittest.mock import Mock
import pytest
from services.ntt import ai

@pytest.fixture(autouse=True)
def clear_engine():
    ai.engine.cache_clear()
    yield
    ai.engine.cache_clear()

def test_production_requires_explicit_agent_login(monkeypatch):
    monkeypatch.setenv('AURORA_ENV', 'production')
    monkeypatch.delenv('NTT_AGENT_DATABASE_URL', raising=False)
    with pytest.raises(RuntimeError, match='restricted agent-ledger login'):
        ai.engine()

def test_dedicated_login_is_validated_before_cached_use(monkeypatch):
    import sqlalchemy
    from pandita_harness.agent import storage
    result = Mock()
    create, check = Mock(return_value=result), Mock()
    monkeypatch.setenv('NTT_AGENT_DATABASE_URL', 'postgresql+psycopg2://ledger:fixture@db/studio')
    monkeypatch.setattr(sqlalchemy, 'create_engine', create)
    monkeypatch.setattr(storage, 'check_role', check)
    assert ai.engine() is result and ai.engine() is result
    check.assert_called_once_with(result)
    assert create.call_args.kwargs['hide_parameters'] is True

def test_privileged_agent_login_is_rejected_and_not_cached(monkeypatch):
    import sqlalchemy
    from pandita_harness.agent import storage
    result = Mock()
    monkeypatch.setenv('NTT_AGENT_DATABASE_URL', 'postgresql+psycopg2://owner:fixture@db/studio')
    monkeypatch.setattr(sqlalchemy, 'create_engine', Mock(return_value=result))
    monkeypatch.setattr(storage, 'check_role', Mock(side_effect=RuntimeError('privileged role')))
    with pytest.raises(RuntimeError, match='privileged role'): ai.engine()
    result.dispose.assert_called_once()
    assert ai.engine.cache_info().currsize == 0
