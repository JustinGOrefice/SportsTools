"""Web push's encryption and signature, checked against RFC 8291's example and by verifying
the signature with the key's public half."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from sportstools.push.webpush import (
    LONGEST_WAIT,
    MOST_OCTETS,
    Delivery,
    Outcome,
    PushError,
    PushKey,
    Subscription,
    decode,
    encode,
    encrypt,
    retry_after,
    send,
    subscription,
)

# RFC 8291, section 5 and appendix A: the keys, salt and secret of its example.
RFC_MESSAGE = b"When I grow up, I want to be a watermelon"
RFC_SECRET = "BTBZMqHH6r4Tts7J_aSIgg"  # noqa: S105  # gitleaks:allow - RFC 8291 publishes it
RFC_RECEIVER_PRIVATE = "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"
RFC_RECEIVER = (
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
)
RFC_SENDER_PRIVATE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
RFC_SENDER = (
    "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8"
)
RFC_SALT = "DGv6ra1nlYgDCS1FRnbzlw"
RFC_BODY = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
    "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
    "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
)

ENDPOINT = "https://fcm.googleapis.com/fcm/send/made-up-device"
NOW = 1_797_000_000.0


def private(text: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(decode(text), "big"), ec.SECP256R1())


def derive(material: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length, salt=salt, info=info).derive(material)


def decrypt(body: bytes) -> bytes:
    """What the device of RFC 8291's example reads from a body sent to it, as its browser
    would, with its own private key."""
    salt, size, length = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    sender = body[21 : 21 + length]
    assert (size, length) == (4096, 65)
    sender_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender)
    shared = private(RFC_RECEIVER_PRIVATE).exchange(ec.ECDH(), sender_key)
    info = b"WebPush: info\x00" + decode(RFC_RECEIVER) + sender
    keying = derive(shared, decode(RFC_SECRET), info, 32)
    key = derive(keying, salt, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = derive(keying, salt, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(key).decrypt(nonce, body[21 + length :], None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


def test_a_message_is_encrypted_as_rfc_8291s_example() -> None:
    body = encrypt(
        RFC_MESSAGE,
        decode(RFC_RECEIVER),
        decode(RFC_SECRET),
        sender=private(RFC_SENDER_PRIVATE),
        salt=decode(RFC_SALT),
    )

    assert encode(body) == RFC_BODY
    assert decrypt(body) == RFC_MESSAGE


def test_each_message_gets_a_key_and_salt_of_its_own() -> None:
    first = encrypt(RFC_MESSAGE, decode(RFC_RECEIVER), decode(RFC_SECRET))
    second = encrypt(RFC_MESSAGE, decode(RFC_RECEIVER), decode(RFC_SECRET))

    assert first[:16] != second[:16]
    assert first[21:86] != second[21:86]
    # The salt, the record size and the sender's key, then the message, the delimiter and
    # the tag.
    assert len(first) == 86 + len(RFC_MESSAGE) + 1 + 16


def test_a_message_too_long_for_one_record_is_refused() -> None:
    receiver, secret = decode(RFC_RECEIVER), decode(RFC_SECRET)

    assert len(encrypt(b"x" * MOST_OCTETS, receiver, secret)) == 4096
    with pytest.raises(PushError, match="at most 3993 octets"):
        encrypt(b"x" * (MOST_OCTETS + 1), receiver, secret)


@pytest.mark.parametrize("text", ["", "AA", "AAA", "AAAA", "AAAA=="])
def test_base64url_is_read_with_or_without_padding(text: str) -> None:
    assert encode(decode(text)) == text.rstrip("=")


@pytest.mark.parametrize("text", ["A", "AA+A", "AA/A", "AA A", "AAAAA"])
def test_anything_else_is_not_base64url(text: str) -> None:
    with pytest.raises(PushError):
        decode(text)


def test_a_key_is_kept_as_its_private_value_and_read_back() -> None:
    key = PushKey.generate()

    again = PushKey.from_setting(f" {key.setting()}\n")

    assert again.public == key.public
    assert len(decode(key.setting())) == 32
    point = decode(key.public)
    assert len(point) == 65
    assert point[0] == 4


def test_the_rfc_senders_key_has_the_rfcs_public_half() -> None:
    assert PushKey.from_setting(RFC_SENDER_PRIVATE).public == RFC_SENDER


@pytest.mark.parametrize("setting", ["", "not a key", encode(b"short"), encode(bytes(32))])
def test_a_setting_that_is_not_a_key_is_refused_in_words(setting: str) -> None:
    with pytest.raises(PushError, match=r"SPORTSTOOLS_PUSH_KEY is not a key that"):
        PushKey.from_setting(setting)


def token_parts(header: str) -> tuple[dict[str, str], dict[str, object], str, str]:
    """The token's header and claims, the part that is signed, and the key it names."""
    assert header.startswith("vapid t=")
    token, _, key = header.removeprefix("vapid t=").partition(", k=")
    head, claims, _signature = token.split(".")
    return json.loads(decode(head)), json.loads(decode(claims)), f"{head}.{claims}", key


def test_the_authorization_is_a_token_signed_for_the_push_services_origin() -> None:
    key = PushKey.from_setting(RFC_SENDER_PRIVATE)
    header = key.authorization(ENDPOINT, "mailto:owner@example.com", NOW)

    head, claims, signed, named = token_parts(header)

    assert head == {"typ": "JWT", "alg": "ES256"}
    assert claims == {
        "aud": "https://fcm.googleapis.com",
        "exp": int(NOW) + 12 * 60 * 60,
        "sub": "mailto:owner@example.com",
    }
    assert named == RFC_SENDER
    raw = decode(header.partition(", k=")[0].rsplit(".", 1)[1])
    assert len(raw) == 64
    signature = encode_dss_signature(
        int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
    )
    public = private(RFC_SENDER_PRIVATE).public_key()
    public.verify(signature, signed.encode("ascii"), ec.ECDSA(hashes.SHA256()))
    with pytest.raises(InvalidSignature):
        public.verify(signature, b"another message", ec.ECDSA(hashes.SHA256()))


def test_a_token_without_a_contact_has_no_subject() -> None:
    header = PushKey.generate().authorization(
        "https://updates.push.services.mozilla.com/wpush/v2/made-up", None, NOW
    )

    _, claims, _, _ = token_parts(header)

    assert claims == {
        "aud": "https://updates.push.services.mozilla.com",
        "exp": int(NOW) + 43_200,
    }


def ascii_id(endpoint: str) -> str:
    """A test's name for an address: its start, with what cannot be shown escaped."""
    return ascii(endpoint[:60])


@pytest.mark.parametrize(
    "endpoint",
    [
        ENDPOINT,
        "https://updates.push.services.mozilla.com/wpush/v2/made-up",
        "https://web.push.apple.com/made-up",
        "https://wns2-by3p.notify.windows.com/w/?token=made-up",
        "https://FCM.googleapis.com:443/fcm/send/made-up",
    ],
)
def test_a_subscription_at_a_browsers_push_service_is_taken(endpoint: str) -> None:
    found = subscription(endpoint, RFC_RECEIVER, RFC_SECRET)

    assert found == Subscription(endpoint, RFC_RECEIVER, RFC_SECRET)


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/made-up",
        "https://fcm.googleapis.com.example.com/made-up",
        "https://notfcm.googleapis.com.evil/made-up",
        "https://example.com/fcm.googleapis.com",
        "https://fcm.googleapis.com:8443/made-up",
        "https://user@fcm.googleapis.com/made-up",
        "https://127.0.0.1/made-up",
        "https://fcm.googleapis.com:not-a-port/made-up",
        "not an address",
        # Nor is one that no browser gives: with a control character or a space anywhere in
        # it, or any other character that an address is not written with.
        "https://fcm.googleapis.com/fcm/send/made\tup",
        "https://fcm.googleapis.com/fcm/send/made\nup",
        "https://fcm.googleapis.com/fcm/send/made\rup",
        "https://fcm.googleapis.com/fcm/send/made\x00up",
        "https://fcm.googleapis.com/fcm/send/made\x7fup",
        "https://fcm.googleapis.com/fcm/send/made\x85up",
        "https://fcm.googleapis.com/fcm/send/made up",
        "https://fcm.googleapis.com/fcm/send/made\u00a0up",
        "https://fcm.googleapis.com/fcm/send/made-up ",
        "\nhttps://fcm.googleapis.com/fcm/send/made-up",
        "https://fcm.google\tapis.com/fcm/send/made-up",
        "https://made\u00e9up.notify.windows.com/w/",
        # Nor one whose host is no name to look up, or has an `xn--` part that stands for no
        # name, or that httpx finds too long.
        "https://.fcm.googleapis.com/fcm/send/made-up",
        "https://made..up.notify.windows.com/w/",
        f"https://{'x' * 64}.notify.windows.com/w/",
        "https://xn--zzzzzz-.notify.windows.com/w/made-up",
        f"https://fcm.googleapis.com/{'x' * 70_000}",
    ],
    ids=ascii_id,
)
def test_a_subscription_anywhere_else_is_refused(endpoint: str) -> None:
    with pytest.raises(PushError, match="not one the app sends to"):
        subscription(endpoint, RFC_RECEIVER, RFC_SECRET)


@pytest.mark.parametrize(
    ("key", "secret"),
    [
        ("not base64url!", RFC_SECRET),
        (encode(b"\x04" + bytes(64)), RFC_SECRET),
        (RFC_RECEIVER[:-4], RFC_SECRET),
        (RFC_RECEIVER, encode(bytes(15))),
        (RFC_RECEIVER, "!"),
    ],
)
def test_a_subscription_with_keys_that_cannot_be_used_is_refused(key: str, secret: str) -> None:
    with pytest.raises(PushError, match="keys this browser gave"):
        subscription(ENDPOINT, key, secret)


class PushService:
    """Stands in for a push service: answers with `status` and `headers`, and keeps each
    request."""

    def __init__(
        self,
        status: int = 201,
        failure: Exception | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status = status
        self.failure = failure
        self.headers = headers or {}
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.failure is not None:
            raise self.failure
        return httpx.Response(self.status, headers=self.headers)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


DEVICE = Subscription(ENDPOINT, RFC_RECEIVER, RFC_SECRET)


def deliver(
    service: PushService, key: PushKey | None = None, *, to: Subscription = DEVICE
) -> Delivery:
    with service.client() as http:
        return send(
            http,
            to,
            b'{"title": "made up"}',
            key or PushKey.generate(),
            contact=None,
            ttl=timedelta(minutes=30),
            now=NOW,
        )


def test_a_notification_goes_to_the_device_encrypted_and_signed() -> None:
    service = PushService(201)
    key = PushKey.generate()

    assert deliver(service, key) == Delivery(Outcome.SENT)

    (request,) = service.requests
    assert str(request.url) == ENDPOINT
    assert request.method == "POST"
    assert request.headers["Content-Encoding"] == "aes128gcm"
    assert request.headers["TTL"] == "1800"
    # Every notification goes at normal urgency, so a phone saving its battery may hold it.
    assert request.headers["Urgency"] == "normal"
    assert request.headers["Authorization"].endswith(f", k={key.public}")
    # The device's own key reads what the push service cannot.
    assert b"made up" not in request.content
    assert decrypt(request.content) == b'{"title": "made up"}'


@pytest.mark.parametrize("status", [404, 410])
def test_a_subscription_that_has_ended_is_gone(status: int) -> None:
    assert deliver(PushService(status)) == Delivery(Outcome.GONE)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (500, "its push service answered HTTP 500"),
        # With no Retry-After it can read, a 503 or a 406 is a failure like any other.
        (503, "its push service answered HTTP 503"),
        (406, "its push service answered HTTP 406"),
        # What another answer means is each push service's own, and some pass, so each is
        # tried again.
        (301, "its push service answered HTTP 301"),
    ],
)
@pytest.mark.parametrize("headers", [{}, {"Retry-After": "soon"}])
def test_an_answer_that_may_pass_is_one_to_try_again(
    status: int, reason: str, headers: dict[str, str]
) -> None:
    delivery = deliver(PushService(status, headers=headers))

    assert delivery == Delivery(Outcome.FAILED, reason)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (400, "its push service answered HTTP 400, which could not read the request"),
        # This sender signs every request, so a 401 is a signature the push service would
        # not take, as the owner chose on 2026-12-22.
        (
            401,
            (
                "its push service answered HTTP 401, which refused the service's signature: if "
                "the key was replaced, turn notifications off and on again on that device"
            ),
        ),
        (
            403,
            (
                "its push service answered HTTP 403, which refused the service's key: if the "
                "key was replaced, turn notifications off and on again on that device"
            ),
        ),
        (413, "its push service answered HTTP 413, which found the notification too long"),
    ],
)
def test_a_refusal_that_sending_again_cannot_change_says_why(status: int, reason: str) -> None:
    delivery = deliver(PushService(status))

    assert delivery == Delivery(Outcome.REFUSED, reason)


# What a push service that takes no more for now says.
SLOW_DOWN = "its push service answered HTTP 429, which is taking no more notifications for now"


@pytest.mark.parametrize(
    ("headers", "wait"),
    [
        ({"Retry-After": "120"}, timedelta(minutes=2)),
        # NOW is 2:40 PM GMT on 11 December 2026.
        ({"Retry-After": "Fri, 11 Dec 2026 14:50:00 GMT"}, timedelta(minutes=10)),
        ({}, None),
        ({"Retry-After": "soon"}, None),
    ],
)
def test_a_push_service_that_takes_no_more_for_now_says_how_long_to_wait(
    headers: dict[str, str], wait: timedelta | None
) -> None:
    delivery = deliver(PushService(429, headers=headers))

    assert delivery == Delivery(Outcome.BUSY, SLOW_DOWN, wait)


@pytest.mark.parametrize("status", [500, 408])
def test_a_retry_after_is_read_only_with_a_429_a_503_or_a_406(status: int) -> None:
    delivery = deliver(PushService(status, headers={"Retry-After": "120"}))

    assert delivery == Delivery(Outcome.FAILED, f"its push service answered HTTP {status}")


@pytest.mark.parametrize(
    ("retry_after", "wait"),
    [
        ("120", timedelta(minutes=2)),
        ("Fri, 11 Dec 2026 14:50:00 GMT", timedelta(minutes=10)),
        ("0", timedelta(0)),
    ],
)
def test_a_push_service_past_its_throttle_limit_asks_the_watch_to_wait(
    retry_after: str, wait: timedelta
) -> None:
    delivery = deliver(PushService(406, headers={"Retry-After": retry_after}))

    # Microsoft's push service answers a sender past its throttle limit so, and its page on
    # push request and response headers says to send again after the Retry-After.
    assert delivery == Delivery(Outcome.BUSY, "its push service answered HTTP 406", wait)


@pytest.mark.parametrize(
    ("retry_after", "wait"),
    [
        ("120", timedelta(minutes=2)),
        ("Fri, 11 Dec 2026 14:50:00 GMT", timedelta(minutes=10)),
        # A time it names, even now or past, asks the watch to wait until the next try.
        ("0", timedelta(0)),
        ("Thu, 10 Dec 2026 14:40:00 GMT", timedelta(0)),
    ],
)
def test_a_push_service_unavailable_for_a_time_it_names_asks_the_watch_to_wait(
    retry_after: str, wait: timedelta
) -> None:
    delivery = deliver(PushService(503, headers={"Retry-After": retry_after}))

    # As a 429 does, as the owner chose on 2026-12-22.
    assert delivery == Delivery(Outcome.BUSY, "its push service answered HTTP 503", wait)


@pytest.mark.parametrize(
    ("text", "wait"),
    [
        ("0", timedelta(0)),
        (" 90 ", timedelta(seconds=90)),
        ("0007", timedelta(seconds=7)),
        ("0000000000005", timedelta(seconds=5)),
        ("100000", timedelta(seconds=100_000)),
        # Longer than a week, since a device is sent nothing while it waits, in any week.
        ("604801", timedelta(seconds=604801)),
        ("1209600", timedelta(days=14)),
        # Longer than a year is as long as the longest.
        ("31536001", LONGEST_WAIT),
        ("9" * 5000, LONGEST_WAIT),
        ("Fri, 11 Dec 2026 14:40:30 GMT", timedelta(seconds=30)),
        ("Fri, 25 Dec 2026 14:40:00 GMT", timedelta(days=14)),
        # A date with no zone, or in the asctime form, is in GMT.
        ("Fri, 11 Dec 2026 14:40:30 -0000", timedelta(seconds=30)),
        ("Fri Dec 11 14:40:30 2026", timedelta(seconds=30)),
        # A time past is no wait, and one over a year off is as far as the longest.
        ("Thu, 10 Dec 2026 14:40:00 GMT", timedelta(0)),
        ("Mon, 11 Dec 2028 14:40:00 GMT", LONGEST_WAIT),
        # Anything else asks for none.
        ("", None),
        ("-5", None),
        ("1.5", None),
        ("\u0661\u0662", None),
        ("Fri, 32 Dec 2026 14:40:00 GMT", None),
        # A year too long for a C long.
        ("Mon, 01 Jan 99999999999999999999 00:00:00 GMT", None),
        ("next week", None),
    ],
)
def test_a_retry_after_is_seconds_or_a_date(text: str, wait: timedelta | None) -> None:
    read = retry_after(text, NOW)

    assert read == wait


def test_a_retry_after_whose_year_python_cannot_hold_is_no_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Some Python versions raise OverflowError for a year too long for a C long, where
    # 3.15.2 raises ValueError, and a push service's bad header would stop the watch.
    def overflow(text: str) -> datetime:
        raise OverflowError(text)

    monkeypatch.setattr("sportstools.push.webpush.parsedate_to_datetime", overflow)

    read = retry_after("Mon, 01 Jan 99999999999999999999 00:00:00 GMT", NOW)

    assert read is None


def test_now_is_the_time_the_retry_after_dates_count_from() -> None:
    now = datetime.fromtimestamp(NOW, UTC)

    assert now == datetime(2026, 12, 11, 14, 40, tzinfo=UTC)


def test_a_push_service_that_cannot_be_reached_says_so() -> None:
    service = PushService(failure=httpx.ConnectError("made up"))

    assert deliver(service) == Delivery(
        Outcome.FAILED, "its push service could not be reached (ConnectError)"
    )


@pytest.mark.parametrize(
    "device",
    [
        Subscription("https://fcm.googleapis.com/fcm/send/made\tup", RFC_RECEIVER, RFC_SECRET),
        Subscription("https://fcm.googleapis.com/fcm/send/made up", RFC_RECEIVER, RFC_SECRET),
        Subscription("https://[fcm.googleapis.com/made-up", RFC_RECEIVER, RFC_SECRET),
        Subscription(f"https://{'x' * 64}.notify.windows.com/w/", RFC_RECEIVER, RFC_SECRET),
        Subscription("https://xn--zzzzzz-.notify.windows.com/w/made-up", RFC_RECEIVER, RFC_SECRET),
        Subscription("", RFC_RECEIVER, RFC_SECRET),
        # A public key that is not base64url, one too short, and a point not on the curve.
        Subscription(ENDPOINT, "not base64url!", RFC_SECRET),
        Subscription(ENDPOINT, RFC_RECEIVER[:-4], RFC_SECRET),
        Subscription(ENDPOINT, encode(b"\x04" + bytes(64)), RFC_SECRET),
        # A secret that is not base64url, and one of the wrong length, with which a message
        # is encrypted without an error but no device can read it.
        Subscription(ENDPOINT, RFC_RECEIVER, "A"),
        Subscription(ENDPOINT, RFC_RECEIVER, encode(bytes(15))),
    ],
    ids=[
        "a tab",
        "a space",
        "a bracket",
        "a long name",
        "a name that does not decode",
        "no address",
        "a key not base64url",
        "a short key",
        "a key not on the curve",
        "a secret not base64url",
        "a short secret",
    ],
)
def test_a_device_kept_with_what_cannot_be_used_is_sent_nothing(device: Subscription) -> None:
    service = PushService()

    delivery = deliver(service, to=device)

    assert delivery == Delivery(Outcome.UNUSABLE)
    assert service.requests == []


def test_a_message_too_long_says_nothing_of_the_device() -> None:
    service = PushService()

    # It is the same for every device, so none is taken for one that cannot be used.
    with service.client() as http, pytest.raises(PushError, match="at most 3993 octets"):
        send(
            http,
            DEVICE,
            b"x" * (MOST_OCTETS + 1),
            PushKey.generate(),
            contact=None,
            ttl=timedelta(minutes=30),
            now=NOW,
        )


@pytest.mark.parametrize(
    ("service", "error"),
    [
        # An answer that redirects to an address httpx cannot read, which it reads even when
        # it is not to follow it.
        (PushService(301, headers={"Location": "https:made-up"}), "InvalidURL"),
        # A name the lookup cannot take.
        (PushService(failure=UnicodeError("label too long")), "UnicodeError"),
    ],
    ids=["InvalidURL", "UnicodeError"],
)
def test_an_error_that_is_not_httpxs_own_is_one_to_try_again(
    service: PushService, error: str
) -> None:
    delivery = deliver(service)

    # Nothing is wrong with the device's address or keys, so it is not taken out for it.
    assert delivery == Delivery(Outcome.FAILED, f"its push service could not be reached ({error})")
