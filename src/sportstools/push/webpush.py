"""Web push: a notification sent to a device that turned them on, through its browser's push
service.

A browser that turns notifications on for the web app hands it a subscription: an address at
the push service of the browser's maker (Google's for Chrome, Mozilla's for Firefox, Apple's
for Safari, Microsoft's for Edge) and two keys of the device's own. The service sends each
notification there as one POST:

- Encrypted to the device's keys (RFC 8291), so the push service passes it on without being
  able to read it.
- Signed with the service's own key (VAPID, RFC 8292). The browser subscribed for that key
  alone, so the push service takes a notification for the device only from whoever holds it.

The service's key is a secret, kept in `.env` as `sportstools push-key` writes it. The
subscriptions are kept in the store (`store.py`).
"""

import base64
import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from enum import StrEnum
from typing import Self
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

# The setting that holds the service's key, which `sportstools push-key` writes to `.env`.
PUSH_KEY = "SPORTSTOOLS_PUSH_KEY"

# The push services of the browsers the app installs in. A subscription anywhere else is
# refused, so the service never sends a request to an address of a page's choosing.
PUSH_HOSTS = (
    # Chrome, and Android's other browsers.
    "fcm.googleapis.com",
    # Firefox.
    "updates.push.services.mozilla.com",
    # Safari, and the app on an iPhone's home screen.
    "web.push.apple.com",
    # Edge, at hosts such as wns2-by3p.notify.windows.com.
    "notify.windows.com",
)

# How long the signature on a request lasts. RFC 8292 allows up to a day.
TOKEN_LIFE = timedelta(hours=12)

# How soon a phone saving its battery should wake for a notification (RFC 8030). Every
# notification goes at normal, the lineup alerts included, as the owner chose on 2026-12-21.
# A phone in Android's Doze may show one late, or never if it has not woken before the
# notification's TTL runs out. For a lineup alert on a starter with a game, that is the
# round's first kickoff, which the watch's lead (60 minutes by default) is meant to leave
# room before, so a phone that stays asleep past it can still miss one. An alert with no
# game, sent once a week, lasts until the week's last kickoff (`push/lineup.py`).
URGENCY = "normal"

# The sizes RFC 8291 and RFC 8188 set, in octets.
_PRIVATE = 32
_POINT = 65  # a public key on P-256, as an uncompressed point
_SECRET = 16
_SALT = 16
_TAG = 16
# One record holds the whole message, and a push service need take no more than 4096 octets.
RECORD_SIZE = 4096
_HEADER = _SALT + 4 + 1 + _POINT
# The longest message that fits: the header, the padding delimiter and the tag take the rest.
MOST_OCTETS = RECORD_SIZE - _HEADER - 1 - _TAG

# What a push service answers for a subscription that has ended: the device turned
# notifications off, or the browser dropped it. It is no use sending there again.
GONE = frozenset({404, 410})

# What a push service answers for a request that sending again cannot change, as the owner
# chose on 2026-12-22: one it cannot read (400), one whose signature it refused (401), one
# signed with a key other than the one the device subscribed for (403), or one too long
# (413). Every request for a notification is made the same way, so the same one sent again
# gets the same answer. RFC 8292 has a 401 for a request with no signature, and this sender
# signs every one, so a 401 here is a push service's own word for a signature it would not
# take.
REFUSED = frozenset({400, 401, 403, 413})

# What a push service answers while it takes no more notifications for the device (RFC
# 8030), with a Retry-After header that may say how long to wait before the next.
BUSY = 429
# What a push service answers while it cannot take notifications for now (RFC 9110), with a
# Retry-After header that may say for how long. With one, it asks the watch to wait, as a 429
# does, as the owner chose on 2026-12-22; with none, it is a failure like any other, tried
# again at the next try.
UNAVAILABLE = 503
# What Microsoft's push service answers once a sender has gone past its throttle limit, as its
# page on push request and response headers, written for Windows apps, gives it, saying to
# send again after the Retry-After in the answer. So with one, it asks the watch to wait, as a
# 503 does, and with none, it is a failure like any other, tried again at the next try.
THROTTLED = 406

# The longest wait a Retry-After is taken to ask for, so the time a wait ends is one the
# watches can count to and keep: a longer one, as a date thousands of years off, is taken as
# this. A year, as Claude chose: since the owner's choice of 2026-12-23 a device is sent
# nothing while it waits, in any week, so a wait cut to a week, as it was while only the
# copies of a week's alerts waited, would end before its push service asked.
LONGEST_WAIT = timedelta(days=365)

# What a push service's refusal means, where it says more than its status.
_REFUSALS = {
    400: "which could not read the request",
    401: (
        "which refused the service's signature: if the key was replaced, turn notifications "
        "off and on again on that device"
    ),
    403: (
        "which refused the service's key: if the key was replaced, turn notifications off "
        "and on again on that device"
    ),
    413: "which found the notification too long",
    429: "which is taking no more notifications for now",
}

# Seconds, as Retry-After gives them: ASCII digits alone.
_SECONDS = re.compile(r"[0-9]+")

_BASE64URL = re.compile(r"[A-Za-z0-9_-]*")

# An address as a browser gives it: visible ASCII alone, as it writes any other character of
# one another way, such as `%20`. So one with a space or a control character is no browser's.
_ADDRESS = re.compile(r"[!-~]+")
# A host's name as a lookup takes it, in lower case: no part of it empty or over 63 characters.
_HOST = re.compile(r"[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})*")


class PushError(Exception):
    """A key or a subscription that cannot be used, in words a page can show."""


def encode(data: bytes) -> str:
    """Octets as base64url without padding, as browsers and RFC 8292 write keys."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def decode(text: str) -> bytes:
    """base64url, with or without its padding. Raises PushError for anything else."""
    bare = text.rstrip("=")
    if not _BASE64URL.fullmatch(bare) or len(bare) % 4 == 1:
        raise PushError("That is not base64url.")
    return base64.urlsafe_b64decode(bare + "=" * (-len(bare) % 4))


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _public_key(point: bytes) -> ec.EllipticCurvePublicKey:
    """A device's public key from its point. Raises ValueError for one not on P-256."""
    if len(point) != _POINT:
        raise ValueError("not an uncompressed point")
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)


def _json_part(value: object) -> str:
    return encode(json.dumps(value, separators=(",", ":")).encode("utf-8"))


class PushKey:
    """The service's own key, which signs every notification it sends.

    A browser subscribes for this key's public half, so a notification signed with another
    key is refused: a new key means turning notifications on again on each device.
    """

    def __init__(self, private: ec.EllipticCurvePrivateKey) -> None:
        self._private = private

    @classmethod
    def generate(cls) -> Self:
        return cls(ec.generate_private_key(ec.SECP256R1()))

    @classmethod
    def from_setting(cls, text: str) -> Self:
        """The key as the setting holds it: its 32-octet private value, in base64url."""
        try:
            raw = decode(text.strip())
            if len(raw) != _PRIVATE:
                raise PushError("not 32 octets")
            return cls(ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1()))
        except (PushError, ValueError) as error:
            raise PushError(
                f"{PUSH_KEY} is not a key that `sportstools push-key` makes. Make a new one "
                "with it."
            ) from error

    def setting(self) -> str:
        """The key as the setting holds it."""
        return encode(self._private.private_numbers().private_value.to_bytes(_PRIVATE, "big"))

    @property
    def public(self) -> str:
        """The public half, as a browser takes it to subscribe: an uncompressed point, in
        base64url."""
        return encode(_point(self._private.public_key()))

    def authorization(self, endpoint: str, contact: str | None, now: float) -> str:
        """The Authorization header of a request to a push service, as RFC 8292 has it.

        It holds a token signed with the key for the push service's origin, which lasts
        `TOKEN_LIFE` from `now`, in seconds since 1970. `contact`, a mailto: or https:
        address, is whom the push service may write to about the requests.
        """
        parts = urlsplit(endpoint)
        claims: dict[str, str | int] = {
            "aud": f"{parts.scheme}://{parts.netloc}",
            "exp": int(now + TOKEN_LIFE.total_seconds()),
        }
        if contact:
            claims["sub"] = contact
        signed = f"{_json_part({'typ': 'JWT', 'alg': 'ES256'})}.{_json_part(claims)}"
        der = self._private.sign(signed.encode("ascii"), ec.ECDSA(hashes.SHA256()))
        # A JSON web token's signature is the two numbers side by side, not DER.
        r, s = decode_dss_signature(der)
        signature = encode(r.to_bytes(_PRIVATE, "big") + s.to_bytes(_PRIVATE, "big"))
        return f"vapid t={signed}.{signature}, k={self.public}"


def _derive(material: bytes, *, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length, salt=salt, info=info).derive(material)


def encrypt(
    message: bytes,
    receiver: bytes,
    secret: bytes,
    *,
    sender: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """A message encrypted for a device, as RFC 8291 has it: `receiver` is the device's
    public key, as an uncompressed point, and `secret` the secret it shares with the service.

    Each message gets a key and a salt of its own. A test passes the RFC's own, to check the
    result against its example. Raises PushError for a message too long for one record.
    """
    if len(message) > MOST_OCTETS:
        raise PushError(f"A notification holds at most {MOST_OCTETS} octets.")
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(_SALT)
    shared = sender.exchange(ec.ECDH(), _public_key(receiver))
    own = _point(sender.public_key())
    keying = _derive(shared, salt=secret, info=b"WebPush: info\x00" + receiver + own, length=32)
    key = _derive(keying, salt=salt, info=b"Content-Encoding: aes128gcm\x00", length=16)
    nonce = _derive(keying, salt=salt, info=b"Content-Encoding: nonce\x00", length=12)
    # The one record is the last, so it ends with the delimiter 2, and has no padding.
    record = AESGCM(key).encrypt(nonce, message + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(own)]) + own + record


@dataclass(frozen=True)
class Subscription:
    """Where a device gets its notifications, and the keys they are encrypted to."""

    endpoint: str
    # The device's public key, and the secret it shares with the service, in base64url.
    p256dh: str
    auth: str


def device_name(endpoint: str) -> str:
    """A device as the store's tags name it: the first 16 hex digits of its endpoint's
    SHA-256. An endpoint is a capability URL, so it is kept out of the tags and of what the
    watches print."""
    return hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def _known_host(endpoint: str) -> bool:
    """Whether an address is a push service's, over https on its usual port, and one that a
    request can be made for."""
    # The whole address is checked, its path too.
    if not _ADDRESS.fullmatch(endpoint):
        return False
    try:
        parts = urlsplit(endpoint)
        port = parts.port
        # What sends the request has limits of its own, such as on an address's length. It
        # decodes a host's `xn--` parts only once the host is read, so it is read here.
        _ = httpx.URL(endpoint).host
    except ValueError, httpx.InvalidURL:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and port in {None, 443}
        and parts.username is None
        and _HOST.fullmatch(host) is not None
        and any(host == known or host.endswith(f".{known}") for known in PUSH_HOSTS)
    )


def subscription(endpoint: str, p256dh: str, auth: str) -> Subscription:
    """A subscription as a browser gives it, checked. Raises PushError."""
    if not _known_host(endpoint):
        raise PushError(
            "This browser's push service is not one the app sends to: those of Chrome, "
            "Firefox, Safari and Edge."
        )
    try:
        _public_key(decode(p256dh))
        if len(decode(auth)) != _SECRET:
            raise PushError("not 16 octets")
    except (PushError, ValueError) as error:
        raise PushError(
            "The keys this browser gave for its notifications cannot be used."
        ) from error
    return Subscription(endpoint, p256dh, auth)


class Outcome(StrEnum):
    SENT = "sent"
    # The subscription has ended, so the device is not sent to again.
    GONE = "gone"
    # The address or a key kept for the device is not one that can be used, so nothing was
    # sent, and no later try could send it either.
    UNUSABLE = "unusable"
    # The push service refused it for good (REFUSED), so it is not sent to the device again.
    REFUSED = "refused"
    # The push service asked the watch to wait before it sends the device more (BUSY, or
    # UNAVAILABLE or THROTTLED with a Retry-After), so it is sent nothing before the time it
    # asked for, or, when it said none, before the next try.
    BUSY = "busy"
    # Anything else, such as an HTTP 500 or no answer, which a later try may get past.
    FAILED = "failed"


@dataclass(frozen=True)
class Delivery:
    outcome: Outcome
    # Why it failed, as the end of a sentence: "its push service answered HTTP 500".
    reason: str = ""
    # For BUSY, how long the push service asked to be left before the next notification, when
    # its Retry-After said: always, for an UNAVAILABLE or a THROTTLED.
    wait: timedelta | None = None


def retry_after(text: str, now: float) -> timedelta | None:
    """How long a Retry-After header asks to wait (RFC 9110): a number of seconds, or an
    HTTP date, counted from `now`, in seconds since 1970. None for anything else. A time
    past is no wait, and a wait past LONGEST_WAIT is LONGEST_WAIT."""
    text = text.strip()
    most = LONGEST_WAIT.total_seconds()
    if _SECONDS.fullmatch(text):
        digits = text.lstrip("0")
        # More digits than LONGEST_WAIT's seconds have is longer, and is not read, since
        # Python reads no number of thousands of digits.
        if len(digits) > len(str(int(most))):
            return LONGEST_WAIT
        return timedelta(seconds=min(int(digits or "0"), most))
    # A year too long for a C long raises OverflowError on some Python versions, and
    # ValueError on others.
    try:
        moment = parsedate_to_datetime(text)
    except ValueError, OverflowError:
        return None
    # An HTTP date is in GMT, so one that names no zone, as "-0000" does, is taken as GMT.
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    seconds = (moment - datetime.fromtimestamp(now, UTC)).total_seconds()
    return timedelta(seconds=min(max(seconds, 0.0), most))


def send(  # noqa: PLR0913 - what one request needs, each named
    http: httpx.Client,
    to: Subscription,
    message: bytes,
    key: PushKey,
    *,
    contact: str | None,
    ttl: timedelta,
    now: float,
) -> Delivery:
    """Send a message to one device, at normal urgency.

    `ttl` is how long the push service may hold it for a device that is switched off.
    The request is not redirected, so it goes only to the push service.

    What is wrong with one device, or with its push service's answer, is an outcome and
    not an error, and a caller goes on to the others.
    """
    try:
        # Checked as a device that turns notifications on is, since what the store holds may
        # be damaged, or older than one of the checks.
        subscription(to.endpoint, to.p256dh, to.auth)
    except PushError:
        return Delivery(Outcome.UNUSABLE)
    body = encrypt(message, decode(to.p256dh), decode(to.auth))
    headers = {
        "Authorization": key.authorization(to.endpoint, contact, now),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(max(0, int(ttl.total_seconds()))),
        "Urgency": URGENCY,
    }
    try:
        response = http.post(to.endpoint, content=body, headers=headers, follow_redirects=False)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        # The last two are not httpx's HTTPError. It raises InvalidURL for an answer that
        # redirects to an address it cannot read, and looking up a name can raise a
        # UnicodeError, which is a ValueError. The address and the keys passed the checks
        # above, so neither says that the device cannot be sent to, and it is tried again.
        return Delivery(
            Outcome.FAILED, f"its push service could not be reached ({type(error).__name__})"
        )
    return _answered(response, now)


def _answered(response: httpx.Response, now: float) -> Delivery:
    """What a push service's answer says came of a notification."""
    status = response.status_code
    if status in GONE:
        return Delivery(Outcome.GONE)
    if response.is_success:
        return Delivery(Outcome.SENT)
    reason = f"its push service answered HTTP {status}"
    if status in _REFUSALS:
        reason += f", {_REFUSALS[status]}"
    if status in REFUSED:
        return Delivery(Outcome.REFUSED, reason)
    if status in {BUSY, UNAVAILABLE, THROTTLED}:
        wait = retry_after(response.headers.get("Retry-After", ""), now)
        if status == BUSY or wait is not None:
            return Delivery(Outcome.BUSY, reason, wait)
    # Any other answer is tried again, as is one that never came, and a 503 or 406 with no
    # Retry-After it can read: what another 4xx means is each push service's own, and some
    # pass, so taking one as final could lose an alert that a later try would get through.
    return Delivery(Outcome.FAILED, reason)
