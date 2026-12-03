"""SMS delivery adapters for account verification."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings


class OTPDeliveryError(Exception):
    """Raised when an OTP cannot be delivered safely."""


MSG91_FLOW_URL = 'https://control.msg91.com/api/v5/flow'


def _msg91_mobile(phone):
    """Return a country-code-prefixed number in MSG91's digits-only format."""
    number = re.sub(r'[\s().-]', '', phone or '')
    if number.startswith('+'):
        number = number[1:]
    if not re.fullmatch(r'[1-9]\d{7,14}', number):
        raise OTPDeliveryError(
            'Enter a valid mobile number with its country code.'
        )
    return number


def send_msg91_otp(phone, otp):
    """Send an already-generated OTP through an approved MSG91 SMS flow."""
    if not settings.MSG91_OTP_SMS_ENABLED:
        raise OTPDeliveryError('SMS delivery is currently disabled.')
    if not settings.MSG91_AUTH_KEY or not settings.MSG91_FLOW_ID:
        raise OTPDeliveryError('MSG91 is not fully configured on the server.')

    variable = settings.MSG91_OTP_VARIABLE
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', variable):
        raise OTPDeliveryError('The MSG91 template variable is misconfigured.')

    payload = {
        'template_id': settings.MSG91_FLOW_ID,
        'recipients': [
            {
                'mobiles': _msg91_mobile(phone),
                variable: otp,
            }
        ],
    }
    request = Request(
        MSG91_FLOW_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'accept': 'application/json',
            'authkey': settings.MSG91_AUTH_KEY,
            'content-type': 'application/json',
        },
        method='POST',
    )

    try:
        with urlopen(request, timeout=10) as response:
            body = response.read().decode('utf-8')
            if response.status < 200 or response.status >= 300:
                raise OTPDeliveryError('MSG91 could not accept the OTP message.')
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeError) as exc:
        # Never include provider response bodies, auth keys, or OTPs in errors.
        raise OTPDeliveryError(
            'Could not send the verification code. Please try again later.'
        ) from exc

    try:
        result = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise OTPDeliveryError(
            'MSG91 returned an unexpected response. Please try again later.'
        ) from exc

    if not isinstance(result, dict) or str(result.get('type', '')).lower() not in {
        'success', 'accepted'
    }:
        raise OTPDeliveryError(
            'MSG91 could not accept the OTP message. Check the server configuration.'
        )
