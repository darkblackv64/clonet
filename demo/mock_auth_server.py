"""A stand-in for Supabase login, for the local demo ONLY.

Serves the few endpoints the app calls (password sign-in, current user, token refresh,
JWKS public keys) and signs ES256 tokens the real API accepts. It has one hard-coded fake
user and keeps no state. Never expose it beyond localhost.

    uv run --project ../webserver python mock_auth_server.py     # listens on :54321
"""

import base64
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

USER_ID = '11111111-1111-4111-8111-111111111111'
EMAIL = 'demo@example.com'
PASSWORD = 'demo-password'
PORT = int(os.getenv('AUTH_PORT', '54321'))
# 127.0.0.1 by default. docker-compose sets 0.0.0.0 inside the container and
# publishes the port on the host's 127.0.0.1 only.
HOST = os.getenv('AUTH_HOST', '127.0.0.1')
KID = 'demo-key-1'

_private = ec.generate_private_key(ec.SECP256R1())
_numbers = _private.public_key().public_numbers()


def _b64(n: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes(32, 'big')).rstrip(b'=').decode()


JWKS = {'keys': [{'kty': 'EC', 'crv': 'P-256', 'alg': 'ES256', 'use': 'sig', 'kid': KID,
                  'x': _b64(_numbers.x), 'y': _b64(_numbers.y)}]}


def _user() -> dict:
    return {'id': USER_ID, 'aud': 'authenticated', 'role': 'authenticated', 'email': EMAIL,
            'email_confirmed_at': '2026-01-01T00:00:00Z', 'phone': '', 'app_metadata': {},
            'user_metadata': {'email_verified': True, 'full_name': 'Demo User'},
            'created_at': '2026-01-01T00:00:00Z', 'updated_at': '2026-01-01T00:00:00Z'}


def _session() -> dict:
    now = int(time.time())
    claims = {'sub': USER_ID, 'aud': 'authenticated', 'role': 'authenticated', 'email': EMAIL,
              'iat': now, 'exp': now + 3600, 'user_metadata': {'email_verified': True}}
    token = jwt.encode(claims, _private, algorithm='ES256', headers={'kid': KID})
    return {'access_token': token, 'token_type': 'bearer', 'expires_in': 3600,
            'expires_at': now + 3600, 'refresh_token': 'demo-refresh', 'user': _user()}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body=None) -> None:
        data = json.dumps(body).encode() if body is not None else b''
        self.send_response(code)
        self.send_header('Access-Control-Allow-Origin', self.headers.get('Origin') or '*')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET,POST,PUT,OPTIONS')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self._send(204)

    def do_GET(self):
        path = urlparse(self.path).path
        if path.endswith('/.well-known/jwks.json'):
            return self._send(200, JWKS)
        if path.endswith('/auth/v1/user'):
            if (self.headers.get('Authorization') or '').startswith('Bearer '):
                return self._send(200, _user())
            return self._send(401, {'msg': 'no token'})
        self._send(404, {'msg': 'not found'})

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(length) if length else b'{}'
        try:
            body = json.loads(raw or b'{}')
        except ValueError:
            body = {}
        path = urlparse(self.path).path
        grant = self.path.split('grant_type=')[-1].split('&')[0] if 'grant_type=' in self.path else ''
        if path.endswith('/auth/v1/token') and grant == 'password':
            if body.get('email') == EMAIL and body.get('password') == PASSWORD:
                return self._send(200, _session())
            return self._send(400, {'error': 'invalid_grant', 'error_description': 'Invalid login credentials'})
        if path.endswith('/auth/v1/token') and grant == 'refresh_token':
            return self._send(200, _session())
        if path.endswith('/auth/v1/logout'):
            return self._send(204)
        # One fixed user: no real sign-up or reset. Answer like Supabase does
        # (an error the page shows, a neutral 200 for reset) so the new pages
        # can be clicked through in the demo.
        if path.endswith('/auth/v1/signup'):
            return self._send(422, {'code': 422, 'error_code': 'signup_disabled',
                                    'msg': f'Sign-up is off in the demo. Sign in as {EMAIL} / {PASSWORD}.'})
        if path.endswith('/auth/v1/recover'):
            return self._send(200, {})
        self._send(404, {'msg': 'not found'})

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    print(f'Demo auth server on http://{HOST}:{PORT}  (login: {EMAIL} / {PASSWORD})')
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
