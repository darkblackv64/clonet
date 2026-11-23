import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

MODEL_NAME = os.getenv('OPENROUTER_MODEL', 'anthropic/claude-haiku-4.5')
API_KEY = os.getenv('OPENROUTER_API_KEY')
# Output cap per model call. Without it the client asks OpenRouter for the
# model's maximum (64k for Haiku), and OpenRouter refuses any request it
# can't afford at that size (HTTP 402), even when the real answer is short.
LLM_MAX_TOKENS = int(os.getenv('LLM_MAX_TOKENS', '4096'))

PORT = int(os.getenv('PORT', '8000'))
FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:3000')

def _cors_origins() -> list[str]:
    """Origins the browser app may call this API from.

    `CORS_ALLOW_ORIGINS` is a comma-separated list. When unset, only `FRONTEND_URL`
    and the local dev address are allowed. Set it to `*` only for throwaway demos:
    it lets any website's JavaScript call this API with a user's bearer token.
    """
    raw = os.getenv('CORS_ALLOW_ORIGINS', '').strip()
    if raw:
        return [o.strip().rstrip('/') for o in raw.split(',') if o.strip()]
    origins = [FRONTEND_URL.rstrip('/'), 'http://localhost:3000', 'http://127.0.0.1:3000']
    return list(dict.fromkeys(origins))


CORS_CONFIG = {
    'allow_origins': _cors_origins(),
    'allow_credentials': False,
    'allow_methods': ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
    'allow_headers': ['Authorization', 'Content-Type', 'Accept'],
    'expose_headers': [],
}

ELEVENLABS_API_KEY = os.getenv('ELEVENLABS_API_KEY')

def get_llm() -> ChatOpenAI:
    """Get configured ChatOpenAI model.

    Returns:
        Configured ChatOpenAI instance
    """
    return ChatOpenAI(
        model=MODEL_NAME,
        api_key=API_KEY,
        base_url='https://openrouter.ai/api/v1',
        temperature=0.0,
        max_tokens=LLM_MAX_TOKENS,
    )
