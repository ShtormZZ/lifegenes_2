"""Admin sign-in for /admin: one password, a signed cookie.

The password comes from the LIFEGENES_ADMIN_PASSWORD environment variable; without it
nobody can sign in and the world can only be watched. A signed-in browser holds a cookie
"<expiry>.<HMAC-SHA256 of the expiry>". The HMAC key is LIFEGENES_SECRET (random at
every start if unset, which signs everybody out on a restart) plus the password, so a new
password also ends the old sessions. Nothing is stored on the server.
"""
import hashlib
import hmac
import os
import secrets
import time

COOKIE = "lifegenes_admin"
TTL_S = 30 * 24 * 3600        # a sign-in lasts 30 days
FAIL_DELAY_S = 1.0            # a wrong password is answered after this pause


class Admin:
    def __init__(self, password, secret=None):
        self._password = password or ""
        secret = secret if secret is not None else secrets.token_bytes(32)
        if isinstance(secret, str):
            secret = secret.encode()
        self._key = secret + b"\0" + self._password.encode()

    @classmethod
    def from_env(cls):
        return cls(os.environ.get("LIFEGENES_ADMIN_PASSWORD"), os.environ.get("LIFEGENES_SECRET"))

    @property
    def enabled(self):
        return bool(self._password)

    def check_password(self, password):
        return self.enabled and hmac.compare_digest(str(password).encode(), self._password.encode())

    def _sign(self, expiry):
        return hmac.new(self._key, str(expiry).encode(), hashlib.sha256).hexdigest()

    def token(self, now=None):
        expiry = int((time.time() if now is None else now) + TTL_S)
        return f"{expiry}.{self._sign(expiry)}"

    def valid(self, token, now=None):
        if not self.enabled or not token:
            return False
        expiry, _, sig = token.partition(".")
        if not expiry.isdigit() or not hmac.compare_digest(sig, self._sign(int(expiry))):
            return False
        return int(expiry) > (time.time() if now is None else now)
