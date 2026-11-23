"""Encrypt (or re-encrypt under a new key) every row in `integration_credentials`.

Run after setting CREDENTIALS_ENCRYPTION_KEY. Safe to re-run: each value is decrypted
(if needed) and encrypted again under the FIRST configured key, so the same script
handles first-time encryption and key rotation (`CREDENTIALS_ENCRYPTION_KEY=new,old`).

    uv run python scripts/encrypt_existing_credentials.py --dry-run   # count only
    uv run python scripts/encrypt_existing_credentials.py             # do it

Back up the table first. Needs DATABASE_URL.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncpg  # noqa: E402

from integrations import token_crypto  # noqa: E402
from integrations.credentials_store import _raw_database_url  # noqa: E402


async def main(dry_run: bool) -> int:
    if not token_crypto.is_enabled():
        print('CREDENTIALS_ENCRYPTION_KEY is not set; nothing to encrypt with.', file=sys.stderr)
        return 2
    conn = await asyncpg.connect(_raw_database_url())
    try:
        rows = await conn.fetch(
            'SELECT id, access_token, refresh_token, user_token, extra FROM integration_credentials'
        )
        changed = 0
        for row in rows:
            extra_raw = row['extra']
            if isinstance(extra_raw, str):
                extra_raw = json.loads(extra_raw)
            new = (
                token_crypto.encrypt(token_crypto.decrypt(row['access_token'])),
                token_crypto.encrypt(token_crypto.decrypt(row['refresh_token'])),
                token_crypto.encrypt(token_crypto.decrypt(row['user_token'])),
                token_crypto.encrypt_extra(token_crypto.decrypt_extra(extra_raw)),
            )
            changed += 1
            if dry_run:
                continue
            await conn.execute(
                'UPDATE integration_credentials SET access_token=$2, refresh_token=$3, '
                'user_token=$4, extra=$5::jsonb WHERE id=$1',
                row['id'], new[0], new[1], new[2], json.dumps(new[3]) if new[3] else None,
            )
        verb = 'would re-encrypt' if dry_run else 're-encrypted'
        print(f'{verb} {changed} of {len(rows)} row(s)')
        return 0
    finally:
        await conn.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--dry-run', action='store_true')
    raise SystemExit(asyncio.run(main(parser.parse_args().dry_run)))
