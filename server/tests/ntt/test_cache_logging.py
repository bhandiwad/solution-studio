"""OAuth cache startup must not disclose credentials through logs or errors."""
import importlib.util
from pathlib import Path
from unittest.mock import Mock
import pytest
import redis

@pytest.mark.parametrize('failure',[False,True])
def test_cache_credentials_are_never_logged(monkeypatch,caplog,failure):
    url='redis://:synthetic-password-that-must-stay-private@redis:6379/0'
    monkeypatch.setenv('REDIS_URL',url)
    client=Mock()
    if failure:client.ping.side_effect=redis.exceptions.ConnectionError('Unavailable '+url)
    monkeypatch.setattr(redis,'from_url',Mock(return_value=client))
    path=Path(__file__).resolve().parents[2]/'utils/auth/oauth2_state_cache.py'
    spec=importlib.util.spec_from_file_location('ntt_cache_logging_check',path)
    module=importlib.util.module_from_spec(spec)
    if failure:
        with pytest.raises(RuntimeError) as caught:spec.loader.exec_module(module)
        assert url not in str(caught.value)
        assert caught.value.__suppress_context__
    else:spec.loader.exec_module(module)
    assert url not in caplog.text
    assert 'synthetic-password-that-must-stay-private' not in caplog.text
