"""Thin client for Safaricom's Daraja API. It talks to Daraja and nothing else.

Booking and money rules live in services.py, so this module can be mocked in tests
and replaced if the provider ever changes.
"""

import base64
import logging
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

NAIROBI = ZoneInfo("Africa/Nairobi")

# (connect, read) seconds. Without a timeout a hung Safaricom call would freeze a web worker.
TIMEOUT = (5, 30)

TOKEN_CACHE_KEY = "daraja:access_token"
# Daraja tokens last 3599 seconds. Refresh a minute early so we never send one that just expired.
TOKEN_SAFETY_MARGIN = 60


class DarajaError(Exception):
    """Daraja could not be reached, or refused the request."""


def _url(path):
    return f"{settings.DARAJA_BASE_URL}{path}"


def _json(response):
    try:
        return response.json()
    except ValueError:
        raise DarajaError(f"Daraja sent a reply that isn't JSON (HTTP {response.status_code}).")


def get_access_token(force_refresh=False):
    """OAuth token for Daraja calls, reused from the cache until it is about to expire."""
    if not force_refresh:
        token = cache.get(TOKEN_CACHE_KEY)
        if token:
            return token
    try:
        response = requests.get(
            _url("/oauth/v1/generate"),
            params={"grant_type": "client_credentials"},
            auth=(settings.DARAJA_CONSUMER_KEY, settings.DARAJA_CONSUMER_SECRET),
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise DarajaError(f"Could not reach Daraja to get a token: {exc}") from exc
    if response.status_code != 200:
        raise DarajaError(f"Daraja refused the token request (HTTP {response.status_code}). Check the consumer key and secret.")
    data = _json(response)
    token = data.get("access_token")
    if not token:
        raise DarajaError("Daraja's token reply had no access_token.")
    cache.set(TOKEN_CACHE_KEY, token, max(int(data.get("expires_in", 3599)) - TOKEN_SAFETY_MARGIN, 1))
    return token


def _post(path, body):
    """POST to Daraja with a bearer token. A rejected token is replaced once and the call repeated."""
    for attempt in (1, 2):
        token = get_access_token(force_refresh=attempt == 2)
        try:
            response = requests.post(_url(path), json=body, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise DarajaError(f"Could not reach Daraja: {exc}") from exc
        if response.status_code == 401 and attempt == 1:
            cache.delete(TOKEN_CACHE_KEY)
            continue
        break
    data = _json(response)
    if response.status_code != 200:
        raise DarajaError(f"Daraja refused the request (HTTP {response.status_code}): {data.get('errorMessage', data)}")
    return data


PAYBILL = "CustomerPayBillOnline"
BUY_GOODS = "CustomerBuyGoodsOnline"


def receiving_party():
    """(TransactionType, PartyB): where the customer's money goes.

    A Paybill is a single number: the money goes to DARAJA_SHORTCODE itself.
    A Buy Goods till has two: DARAJA_SHORTCODE is the till's store number (Daraja signs and
    bills against it), and the money goes to DARAJA_TILL_NUMBER, the number customers see.
    """
    till = settings.DARAJA_TILL_NUMBER
    if till:
        return BUY_GOODS, till
    return PAYBILL, settings.DARAJA_SHORTCODE


def stk_password(timestamp):
    """Base64 of shortcode + passkey + timestamp, as the STK Push API requires.

    For a till the shortcode here is the store number, not the till number.
    """
    raw = f"{settings.DARAJA_SHORTCODE}{settings.DARAJA_PASSKEY}{timestamp}"
    return base64.b64encode(raw.encode()).decode()


def daraja_phone(phone):
    """+254712345678 -> 254712345678: Daraja wants no plus sign."""
    return phone.lstrip("+")


def stk_push(phone, amount_kes, account_reference, description="Kazi Connect"):
    """Ask Daraja to show an M-Pesa PIN prompt on the customer's phone (SR-F-PAY-01).

    Returns Daraja's reply, including CheckoutRequestID. That only means the prompt was sent:
    whether the customer paid arrives later at the callback URL.
    """
    timestamp = timezone.now().astimezone(NAIROBI).strftime("%Y%m%d%H%M%S")
    msisdn = daraja_phone(phone)
    transaction_type, party_b = receiving_party()
    data = _post("/mpesa/stkpush/v1/processrequest", {
        "BusinessShortCode": settings.DARAJA_SHORTCODE,
        "Password": stk_password(timestamp),
        "Timestamp": timestamp,
        "TransactionType": transaction_type,
        "Amount": amount_kes,
        "PartyA": msisdn,
        "PartyB": party_b,
        "PhoneNumber": msisdn,
        "CallBackURL": settings.DARAJA_CALLBACK_URL,
        "AccountReference": account_reference[:12],
        "TransactionDesc": description[:13],
    })
    if str(data.get("ResponseCode")) != "0" or not data.get("CheckoutRequestID"):
        raise DarajaError(f"Daraja did not accept the STK Push: {data.get('ResponseDescription', data)}")
    return data
