import base64
from unittest import mock

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from payments import daraja


def reply(status=200, body=None):
    response = mock.Mock(status_code=status)
    response.json.return_value = body if body is not None else {}
    return response


@override_settings(
    DARAJA_BASE_URL="https://sandbox.example", DARAJA_CONSUMER_KEY="key", DARAJA_CONSUMER_SECRET="secret",
    DARAJA_SHORTCODE="174379", DARAJA_PASSKEY="pass", DARAJA_CALLBACK_URL="https://x.test/cb/",
    DARAJA_TILL_NUMBER="",
)
class DarajaClientTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    @mock.patch("payments.daraja.requests.get")
    def test_token_is_fetched_once_then_cached(self, get):
        get.return_value = reply(body={"access_token": "tok", "expires_in": "3599"})
        self.assertEqual(daraja.get_access_token(), "tok")
        self.assertEqual(daraja.get_access_token(), "tok")
        self.assertEqual(get.call_count, 1)
        _, kwargs = get.call_args
        self.assertEqual(kwargs["auth"], ("key", "secret"))
        self.assertEqual(kwargs["timeout"], daraja.TIMEOUT)

    @mock.patch("payments.daraja.requests.get", side_effect=requests.Timeout("slow"))
    def test_network_failure_becomes_daraja_error(self, get):
        with self.assertRaises(daraja.DarajaError):
            daraja.get_access_token()

    @mock.patch("payments.daraja.requests.get")
    def test_bad_credentials_become_daraja_error(self, get):
        get.return_value = reply(status=400)
        with self.assertRaises(daraja.DarajaError):
            daraja.get_access_token()

    def test_password_is_base64_of_shortcode_passkey_timestamp(self):
        expected = base64.b64encode(b"174379pass20261108120000").decode()
        self.assertEqual(daraja.stk_password("20261108120000"), expected)

    @mock.patch("payments.daraja.requests.post")
    @mock.patch("payments.daraja.get_access_token", return_value="tok")
    def test_stk_push_sends_daraja_phone_format_and_returns_ids(self, _token, post):
        post.return_value = reply(body={"ResponseCode": "0", "CheckoutRequestID": "ws_CO_1", "MerchantRequestID": "m1"})
        result = daraja.stk_push("+254712345678", 800, "KZ-204317")
        self.assertEqual(result["CheckoutRequestID"], "ws_CO_1")
        body = post.call_args.kwargs["json"]
        self.assertEqual((body["PartyA"], body["PhoneNumber"], body["Amount"]), ("254712345678", "254712345678", 800))
        self.assertEqual(body["CallBackURL"], "https://x.test/cb/")
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer tok"})
        self.assertEqual(post.call_args.kwargs["timeout"], daraja.TIMEOUT)

    @mock.patch("payments.daraja.requests.post")
    @mock.patch("payments.daraja.get_access_token", return_value="tok")
    def test_stk_push_refused_by_daraja_raises(self, _token, post):
        post.return_value = reply(body={"ResponseCode": "1", "ResponseDescription": "Rejected"})
        with self.assertRaises(daraja.DarajaError):
            daraja.stk_push("+254712345678", 800, "KZ-204317")

    @mock.patch("payments.daraja.requests.post")
    @mock.patch("payments.daraja.get_access_token", side_effect=["old", "new"])
    def test_a_rejected_token_is_replaced_once(self, token, post):
        post.side_effect = [
            reply(status=401, body={"errorMessage": "Invalid Access Token"}),
            reply(body={"ResponseCode": "0", "CheckoutRequestID": "ws_CO_2"}),
        ]
        self.assertEqual(daraja.stk_push("+254712345678", 800, "KZ-204317")["CheckoutRequestID"], "ws_CO_2")
        self.assertEqual(post.call_count, 2)

    @mock.patch("payments.daraja.requests.post")
    @mock.patch("payments.daraja.get_access_token", return_value="tok")
    def test_paybill_pays_the_shortcode_itself(self, _token, post):
        post.return_value = reply(body={"ResponseCode": "0", "CheckoutRequestID": "ws_CO_3"})
        daraja.stk_push("+254712345678", 800, "KZ-204317")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["TransactionType"], "CustomerPayBillOnline")
        self.assertEqual((body["BusinessShortCode"], body["PartyB"]), ("174379", "174379"))

    @override_settings(DARAJA_SHORTCODE="5000123", DARAJA_TILL_NUMBER="8800456")
    @mock.patch("payments.daraja.requests.post")
    @mock.patch("payments.daraja.get_access_token", return_value="tok")
    def test_till_signs_with_the_store_number_and_pays_the_till(self, _token, post):
        post.return_value = reply(body={"ResponseCode": "0", "CheckoutRequestID": "ws_CO_4"})
        daraja.stk_push("+254712345678", 800, "KZ-204317")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["TransactionType"], "CustomerBuyGoodsOnline")
        self.assertEqual((body["BusinessShortCode"], body["PartyB"]), ("5000123", "8800456"))
        expected = base64.b64encode(f"5000123pass{body['Timestamp']}".encode()).decode()
        self.assertEqual(body["Password"], expected)
