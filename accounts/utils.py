import secrets
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.conf import settings
from django.utils import timezone

from .models import PhoneOTP
from .sms import OTPDeliveryError


def generate_otp(user):
    # This flow intentionally supports local development only. Never print an
    # OTP or create an account that cannot safely deliver verification in a
    # non-debug deployment.
    if not settings.DEBUG:
        raise OTPDeliveryError(
            'Development OTP verification is disabled outside local development.'
        )

    otp = str(secrets.randbelow(900000) + 100000)
    otp_hash = make_password(otp)
    now = timezone.now()

    PhoneOTP.objects.update_or_create(
        user=user,
        defaults={
            'otp_hash': otp_hash,
            'created_at': now,
            'expires_at': now + timedelta(minutes=5),
            'attempts': 0,
            'is_used': False,
        }
    )

    # Local development convenience only. Do not enable DEBUG in production.
    print(f'DEVELOPMENT OTP for {user.username}: {otp}')

    return otp
