"""Server-side Turnix ICE provisioning scoped to one Streamlit session."""

from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
import time
from urllib.parse import urlsplit

import requests


ENDPOINT = "https://turnix.io/api/v1/credentials/ice"
TTL_SECONDS = 3600
REFRESH_MARGIN = 60


class TurnixError(ValueError):
    """A sanitized provisioning error safe to display to the operator or user."""


def _ice_url_is_valid(url):
    if not isinstance(url, str) or any(char.isspace() for char in url):
        return False
    scheme, _, address = url.partition(":")
    if scheme not in ("stun", "stuns", "turn", "turns"):
        return False
    parsed = urlsplit("//" + address)
    return (bool(parsed.hostname) and parsed.username is None and not parsed.path
            and "#" not in address and (parsed.port is None or parsed.port > 0)
            and ("?" not in address or (scheme in ("turn", "turns")
                                         and parsed.query in ("transport=udp", "transport=tcp"))))


@dataclass(repr=False)
class IceLease:
    servers: list
    expires_at: float

    def needs_refresh(self, now=None):
        return self.expires_at <= (time.time() if now is None else now) + REFRESH_MARGIN


def _parse_lease(payload, token, now):
    expires = datetime.fromisoformat(payload["expiresAt"].replace("Z", "+00:00"))
    if expires.tzinfo is None:
        raise ValueError
    entries = payload["iceServers"]
    if not isinstance(entries, list) or not entries:
        raise ValueError

    servers = []
    has_relay = False
    for entry in entries:
        urls = entry["urls"]
        if isinstance(urls, str):
            urls = [urls]
        if not isinstance(urls, list) or not urls or not all(map(_ice_url_is_valid, urls)):
            raise ValueError
        if any(token in url for url in urls):
            raise ValueError
        server = {"urls": urls}
        if any(url.startswith(("turn:", "turns:")) for url in urls):
            has_relay = True
            for field_name in ("username", "credential"):
                value = entry[field_name]
                if not isinstance(value, str) or not value.strip() or token in value:
                    raise ValueError
                server[field_name] = value
        servers.append(server)

    lease = IceLease(servers, expires.timestamp())
    if not has_relay or lease.needs_refresh(now):
        raise ValueError
    return lease


def _retry_delay(response, now, default):
    raw = response.headers.get("Retry-After", "")
    try:
        seconds = float(raw) if raw.isascii() and raw.isdecimal() else parsedate_to_datetime(raw).timestamp() - now
    except (TypeError, ValueError, OverflowError):
        return default
    return max(default, min(seconds, 900))


class CredentialCache:
    def __init__(self):
        self.lease = None
        self._token_digest = None
        self._failure = None
        self._retry_at = 0

    def discard(self):
        """Require a new lease for the next peer while retaining any retry cooldown."""
        self.lease = None

    def _reject(self, message, delay):
        self._failure = message
        self._retry_at = time.monotonic() + delay
        raise TurnixError(message) from None

    def get(self, token):
        if not isinstance(token, str) or not token.strip():
            raise TurnixError("Turnix is selected. Set TURNIX_API_TOKEN in the server configuration.")
        token = token.strip()
        digest = sha256(token.encode()).digest()
        if digest != self._token_digest:
            self.discard()
            self._failure = None
            self._token_digest = digest
        if self.lease and not self.lease.needs_refresh():
            return self.lease
        if self._failure and time.monotonic() < self._retry_at:
            raise TurnixError(self._failure)

        try:
            response = requests.post(ENDPOINT, headers={"Authorization": f"Bearer {token}",
                                                        "Content-Type": "application/json"},
                                     json={"ttl": TTL_SECONDS}, timeout=(3.05, 5), allow_redirects=False)
        except requests.Timeout:
            self._reject("Turnix did not respond in time. Wait briefly and try again.", 10)
        except requests.RequestException:
            self._reject("Turnix could not be reached. Wait briefly and try again.", 10)

        now = time.time()
        if response.status_code in (401, 403):
            self._reject("Turnix denied the credential request. Ask the operator to check the project token.", 30)
        if response.status_code == 429:
            try:
                body = response.json()
                quota = isinstance(body, dict) and body.get("error") == "Usage limit exceeded"
            except ValueError:
                quota = False
            if quota:
                self._reject("The Turnix relay quota is exhausted. Check the billing-period usage in Turnix.",
                             _retry_delay(response, now, 300))
            self._reject("Turnix is rate limiting credential requests. Wait before trying again.",
                         _retry_delay(response, now, 30))
        if response.status_code >= 500:
            self._reject("The Turnix service is temporarily unavailable. Wait briefly and try again.", 10)
        if response.status_code != 200:
            self._reject("Turnix rejected the credential request. Ask the operator to check the project setup.", 30)

        try:
            self.lease = _parse_lease(response.json(), token, now)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            self._reject("Turnix returned invalid or expired ICE credentials. Try again or contact the operator.", 10)
        self._failure = None
        return self.lease
