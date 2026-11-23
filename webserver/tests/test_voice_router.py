"""Speech-to-text endpoint (routers/voice.py): validation and upstream failures."""

import io
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException
from fastapi import UploadFile

from routers import voice


def _audio(data=b'abc'):
    return UploadFile(file=io.BytesIO(data), filename='a.webm')


def _client(response=None, post_exc=None):
    client = MagicMock()
    client.post = AsyncMock(side_effect=post_exc) if post_exc else AsyncMock(return_value=response)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm


def _resp(status=200, json=None, text=''):
    r = httpx.Response(status, json=json, request=httpx.Request('POST', 'https://x')) if json is not None \
        else httpx.Response(status, text=text, request=httpx.Request('POST', 'https://x'))
    return r


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(voice, 'ELEVENLABS_API_KEY', 'k')


async def _call(upload, client):
    with patch('routers.voice.httpx.AsyncClient', return_value=client):
        return await voice.speech_to_text(file=upload, user=MagicMock())


async def test_returns_the_transcription():
    assert await _call(_audio(), _client(_resp(json={'text': 'hello'}))) == {'text': 'hello'}


async def test_missing_api_key_is_a_500(monkeypatch):
    monkeypatch.setattr(voice, 'ELEVENLABS_API_KEY', None)
    monkeypatch.delenv('ELEVENLABS_API_KEY', raising=False)
    with pytest.raises(HTTPException) as exc:
        await _call(_audio(), _client())
    assert exc.value.status_code == 500


async def test_empty_audio_is_a_400():
    with pytest.raises(HTTPException) as exc:
        await _call(_audio(b''), _client())
    assert exc.value.status_code == 400


async def test_oversized_audio_is_a_413_and_never_sent_upstream():
    client = _client(_resp(json={'text': 'x'}))
    with pytest.raises(HTTPException) as exc:
        await _call(_audio(b'x' * (voice.MAX_AUDIO_BYTES + 1)), client)
    assert exc.value.status_code == 413
    client.__aenter__.assert_not_called()


@pytest.mark.parametrize('upstream', [401, 402, 429, 500])
async def test_upstream_errors_are_502_never_the_callers_401(upstream):
    with pytest.raises(HTTPException) as exc:
        await _call(_audio(), _client(_resp(upstream, text='nope')))
    assert exc.value.status_code == 502 and str(upstream) in exc.value.detail


async def test_network_failure_is_a_502():
    with pytest.raises(HTTPException) as exc:
        await _call(_audio(), _client(post_exc=httpx.ConnectError('down')))
    assert exc.value.status_code == 502


async def test_empty_transcription_is_a_500():
    with pytest.raises(HTTPException) as exc:
        await _call(_audio(), _client(_resp(json={'text': ''})))
    assert exc.value.status_code == 500


async def test_accepts_the_alternate_transcription_key():
    assert await _call(_audio(), _client(_resp(json={'transcription': 'hi'}))) == {'text': 'hi'}
