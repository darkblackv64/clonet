import os

import httpx
from fastapi import APIRouter
from fastapi import Depends
from fastapi import File
from fastapi import HTTPException
from fastapi import UploadFile
from services.rate_limit import rate_limit

from auth import CurrentUser
from auth import get_current_user
from config import ELEVENLABS_API_KEY

router = APIRouter()

# ~25 MB is minutes of speech in webm/opus; anything bigger is not a voice note.
MAX_AUDIO_BYTES = 25 * 1024 * 1024


@router.post('/speech-to-text', dependencies=[Depends(rate_limit('voice', 20, 60))])
async def speech_to_text(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Transcribe audio to text using ElevenLabs Speech-to-Text API.

    Found unauthenticated via live testing: this was the only router in
    the app with no `get_current_user` dependency anywhere, on any
    endpoint -- confirmed live, a request with no Authorization header at
    all reached the real ElevenLabs API using this server's own API key
    (ElevenLabs returned a genuine validation error, not a 401 from us).
    Anyone who could reach this endpoint could burn the configured
    ElevenLabs quota/billing with zero attribution or rate limiting,
    completely bypassing the auth model every other endpoint in this app
    enforces.

    Args:
        file: Uploaded audio file from the client
    Returns:
        Dict with transcribed text
    """
    api_key = ELEVENLABS_API_KEY or os.getenv('ELEVENLABS_API_KEY')
    if not api_key:
        raise HTTPException(
            status_code=500,
            detail='ElevenLabs API key is not configured.',
        )
    try:
        audio_bytes = await file.read()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f'Failed to read uploaded audio: {exc}',
        ) from exc
    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail='Empty audio file received.',
        )
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f'Audio file too large (max {MAX_AUDIO_BYTES // (1024 * 1024)} MB).',
        )
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                'https://api.elevenlabs.io/v1/speech-to-text',
                headers={'xi-api-key': api_key},
                files={
                    'file': (
                        file.filename or 'audio.webm',
                        audio_bytes,
                        file.content_type or 'audio/webm',
                    )
                },
                data={'model_id': 'scribe_v2'},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f'Failed to contact ElevenLabs API: {exc}',
        ) from exc
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        # Always 502: the upstream's 401/402/429 describe *our* key and quota,
        # not the caller's login, and a passed-through 401 would make the
        # frontend think the user's session expired.
        raise HTTPException(
            status_code=502,
            detail=f'ElevenLabs API error ({exc.response.status_code}): {exc.response.text}',
        ) from exc
    data = response.json()
    text = data.get('text') or data.get('transcription')
    if not text:
        raise HTTPException(
            status_code=500,
            detail='No transcription returned from ElevenLabs.',
        )
    return {'text': text}

