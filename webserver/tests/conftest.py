"""Keep the test run away from real databases and paid services.

`config.py` calls `load_dotenv()`, which would copy the developer's `.env` (hosted
Supabase URL, API keys) into the test process. Code that opens its own connection
(`crm_proposals.record_proposal`, `credentials_store`) would then write to that
database. This file runs before any test module imports `config`, and `load_dotenv`
never overrides variables that are already set, so setting them here wins.
"""

import os

# Unroutable on purpose: an accidental connection fails loudly instead of touching real data.
_DEAD_URL = 'postgresql://nobody:nobody@127.0.0.1:1/not_a_real_database'

_test_db = os.getenv('TEST_DATABASE_URL')
os.environ['DATABASE_URL'] = _test_db.replace('+asyncpg', '', 1) if _test_db else _DEAD_URL

# Blank, not deleted: load_dotenv only skips variables that exist.
for _name in (
    'ZEROBOUNCE_API_KEY', 'ELEVENLABS_API_KEY', 'TAVILY_API_KEY', 'OPENROUTER_API_KEY',
    'SLACK_BOT_TOKEN', 'SLACK_APP_TOKEN', 'LANGSMITH_API_KEY',
):
    os.environ[_name] = ''
os.environ['LANGSMITH_TRACING'] = 'false'
