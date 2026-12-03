import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import PhoneOTP, UserProfile
from .sms import MSG91_FLOW_URL, OTPDeliveryError, send_msg91_otp
from .utils import generate_otp


class OTPDeliveryTests(TestCase):
    @override_settings(
        OTP_DELIVERY_BACKEND='msg91',
        MSG91_OTP_SMS_ENABLED=True,
        MSG91_AUTH_KEY='test-auth-key',
        MSG91_FLOW_ID='test-flow-id',
        MSG91_OTP_VARIABLE='VAR1',
    )
    @patch('accounts.sms.urlopen')
    def test_send_uses_msg91_flow_without_real_network(self, mock_urlopen):
        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"type":"success","message":"request-id"}'

        mock_urlopen.return_value = FakeResponse()

        send_msg91_otp('+919876543210', '123456')

        request = mock_urlopen.call_args.args[0]
        self.assertEqual(request.full_url, MSG91_FLOW_URL)
        payload = json.loads(request.data)
        self.assertEqual(payload['template_id'], 'test-flow-id')
        self.assertEqual(payload['recipients'], [
            {'mobiles': '919876543210', 'VAR1': '123456'}
        ])
        self.assertEqual(mock_urlopen.call_args.kwargs['timeout'], 10)

    @override_settings(MSG91_OTP_SMS_ENABLED=False)
    @patch('accounts.sms.urlopen')
    def test_disabled_delivery_never_calls_msg91(self, mock_urlopen):
        with self.assertRaises(OTPDeliveryError):
            send_msg91_otp('+919876543210', '123456')
        mock_urlopen.assert_not_called()

    @override_settings(
        DEBUG=True,
        OTP_DELIVERY_BACKEND='msg91',
        MSG91_OTP_SMS_ENABLED=True,
    )
    @patch('accounts.utils.print')
    def test_generated_otp_remains_hashed_and_expires_in_five_minutes(
        self, mock_print
    ):
        user = get_user_model().objects.create_user(
            username='otp-test', password='test-password'
        )
        UserProfile.objects.create(
            user=user, role='client', phone='+919876543210'
        )

        PhoneOTP.objects.create(
            user=user,
            otp_hash='old-hash',
            expires_at=timezone.now() + timedelta(minutes=2),
            attempts=4,
            is_used=True,
        )
        otp = generate_otp(user)
        record = PhoneOTP.objects.get(user=user)

        self.assertNotEqual(record.otp_hash, otp)
        self.assertTrue(check_password(otp, record.otp_hash))
        self.assertAlmostEqual(
            (record.expires_at - timezone.now()).total_seconds(),
            timedelta(minutes=5).total_seconds(),
            delta=2,
        )
        self.assertEqual(record.attempts, 0)
        self.assertFalse(record.is_used)
        mock_print.assert_called_once_with(
            f'DEVELOPMENT OTP for {user.username}: {otp}'
        )

    @override_settings(DEBUG=False)
    @patch('accounts.utils.print')
    def test_otp_is_not_printed_outside_development(self, mock_print):
        user = get_user_model().objects.create_user(
            username='prod-test', password='test-password'
        )
        with self.assertRaises(OTPDeliveryError):
            generate_otp(user)
        mock_print.assert_not_called()
        self.assertFalse(PhoneOTP.objects.filter(user=user).exists())


class OTPVerificationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='verify-client', password='correct-horse-battery'
        )
        self.profile = UserProfile.objects.create(
            user=self.user,
            role='client',
            phone='+919876543210',
            phone_verified=False,
        )
        self.otp = '482731'
        self.record = PhoneOTP.objects.create(
            user=self.user,
            otp_hash=make_password(self.otp),
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        self.url = reverse('verify_otp', kwargs={'username': self.user.username})

    def test_successful_otp_logs_client_in_and_opens_advocate_directory(self):
        response = self.client.post(self.url, {'otp': self.otp}, follow=True)
        self.profile.refresh_from_db()
        self.record.refresh_from_db()
        self.assertTrue(self.profile.phone_verified)
        self.assertTrue(self.record.is_used)
        self.assertRedirects(response, reverse('client_dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.assertContains(response, 'Find an advocate')
        self.assertContains(response, 'Phone verified successfully')

    def test_invalid_otp_is_rejected_and_counts_attempt(self):
        response = self.client.post(self.url, {'otp': '000000'})
        self.record.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.record.attempts, 1)
        self.assertFalse(self.profile.phone_verified)
        self.assertContains(response, 'Invalid OTP')

    def test_non_six_digit_otp_is_rejected_and_counts_attempt(self):
        response = self.client.post(self.url, {'otp': '12ab'})
        self.record.refresh_from_db()
        self.assertEqual(self.record.attempts, 1)
        self.assertContains(response, 'exactly six digits')

    def test_expired_otp_is_rejected(self):
        self.record.expires_at = timezone.now() - timedelta(seconds=1)
        self.record.save(update_fields=['expires_at'])
        response = self.client.post(self.url, {'otp': self.otp})
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.phone_verified)
        self.assertContains(response, 'OTP expired')

    def test_used_otp_cannot_be_reused(self):
        self.record.is_used = True
        self.record.save(update_fields=['is_used'])
        response = self.client.post(self.url, {'otp': self.otp})
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.phone_verified)
        self.assertContains(response, 'already been used')

    def test_missing_otp_record_redirects_safely(self):
        self.record.delete()
        response = self.client.get(self.url, follow=True)
        self.assertRedirects(response, reverse('client_register'))
        self.assertContains(response, 'OTP not found')

    def test_missing_user_returns_404(self):
        response = self.client.get(
            reverse('verify_otp', kwargs={'username': 'missing-user'})
        )
        self.assertEqual(response.status_code, 404)

    @override_settings(DEBUG=True)
    @patch('accounts.utils.print')
    @patch('accounts.sms.urlopen')
    def test_development_resend_rotates_code_and_resets_attempts(
        self, mock_urlopen, mock_print
    ):
        self.record.attempts = 3
        self.record.created_at = timezone.now() - timedelta(seconds=61)
        self.record.save(update_fields=['attempts', 'created_at'])

        response = self.client.post(self.url, {'action': 'resend'})
        self.record.refresh_from_db()
        fresh_otp = mock_print.call_args.args[0].rsplit(': ', 1)[1]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.record.attempts, 0)
        self.assertFalse(self.record.is_used)
        self.assertTrue(check_password(fresh_otp, self.record.otp_hash))
        self.assertContains(response, 'fresh development OTP')
        mock_urlopen.assert_not_called()

    def test_development_resend_has_a_cooldown(self):
        self.record.attempts = 2
        self.record.save(update_fields=['attempts'])
        response = self.client.post(self.url, {'action': 'resend'})
        self.record.refresh_from_db()
        self.assertEqual(self.record.attempts, 2)
        self.assertContains(response, 'Please wait')

    @override_settings(DEBUG=True)
    @patch('accounts.utils.print')
    def test_registration_creates_client_and_does_not_expose_otp_in_response(
        self, mock_print
    ):
        response = self.client.post(reverse('client_register'), {
            'username': 'new-client',
            'first_name': 'New',
            'last_name': 'Client',
            'email': 'new-client@example.com',
            'phone': '+919812345678',
            'password1': 'Strong-pass-593!x',
            'password2': 'Strong-pass-593!x',
        })
        user = get_user_model().objects.get(username='new-client')
        record = PhoneOTP.objects.get(user=user)
        printed_otp = mock_print.call_args.args[0].rsplit(': ', 1)[1]
        self.assertRedirects(
            response,
            reverse('verify_otp', kwargs={'username': user.username}),
        )
        self.assertNotIn(record.otp_hash, response.content.decode())
        self.assertTrue(check_password(printed_otp, record.otp_hash))
        self.assertNotIn(printed_otp, response.content.decode())
        self.assertEqual(mock_print.call_count, 1)


class RoleAuthenticationTests(TestCase):
    def make_account(self, username, email, role, verified=True, active=True):
        user = get_user_model().objects.create_user(
            username=username,
            email=email,
            password='correct-horse-battery',
            is_active=active,
            first_name=username.title(),
        )
        UserProfile.objects.create(
            user=user,
            role=role,
            phone='+919876543210',
            phone_verified=verified,
        )
        return user

    def test_client_can_login_by_username_and_logout(self):
        user = self.make_account('client-one', 'client@example.com', 'client')
        response = self.client.post(reverse('client_login'), {
            'username': user.username,
            'password': 'correct-horse-battery',
        })
        self.assertRedirects(response, reverse('client_dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('home'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_advocate_can_logout(self):
        advocate = self.make_account(
            'adv-logout', 'adv-logout@example.com', 'advocate'
        )
        self.client.force_login(advocate)
        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('home'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_client_can_login_by_email(self):
        user = self.make_account('client-two', 'CLIENT2@example.com', 'client')
        response = self.client.post(reverse('client_login'), {
            'username': 'client2@EXAMPLE.com',
            'password': 'correct-horse-battery',
        })
        self.assertRedirects(response, reverse('client_dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_advocate_login_redirects_to_separate_dashboard(self):
        self.make_account('advocate-one', 'advocate@example.com', 'advocate')
        response = self.client.post(reverse('advocate_login'), {
            'username': 'advocate@example.com',
            'password': 'correct-horse-battery',
        })
        self.assertRedirects(response, reverse('advocate_dashboard'))

    def test_wrong_role_is_not_authenticated(self):
        self.make_account('client-three', 'client3@example.com', 'client')
        response = self.client.post(reverse('advocate_login'), {
            'username': 'client-three',
            'password': 'correct-horse-battery',
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(response, 'This is a client account')

    def test_incorrect_password_is_rejected(self):
        self.make_account('client-four', 'client4@example.com', 'client')
        response = self.client.post(reverse('client_login'), {
            'username': 'client-four', 'password': 'wrong-password',
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(response, 'was not accepted')

    def test_inactive_account_is_rejected(self):
        self.make_account(
            'inactive', 'inactive@example.com', 'client', active=False
        )
        response = self.client.post(reverse('client_login'), {
            'username': 'inactive', 'password': 'correct-horse-battery',
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_unverified_account_cannot_login(self):
        self.make_account(
            'unverified', 'unverified@example.com', 'client', verified=False
        )
        response = self.client.post(reverse('client_login'), {
            'username': 'unverified', 'password': 'correct-horse-battery',
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(response, 'phone number is not verified')

    def test_dashboard_access_requires_authentication_and_correct_role(self):
        response = self.client.get(reverse('client_dashboard'))
        self.assertRedirects(response, reverse('client_login'))
        response = self.client.get(reverse('advocate_dashboard'))
        self.assertRedirects(response, reverse('advocate_login'))

        client_user = self.make_account('role-client', 'rolec@example.com', 'client')
        self.client.force_login(client_user)
        response = self.client.get(reverse('advocate_dashboard'))
        self.assertEqual(response.status_code, 403)

    def test_password_reset_uses_django_console_email_flow(self):
        self.make_account('reset-user', 'reset@example.com', 'client')
        response = self.client.post(reverse('password_reset'), {
            'email': 'reset@example.com',
        })
        self.assertRedirects(response, reverse('password_reset_done'))

    def test_auth_pages_render_with_shared_base(self):
        self.assertContains(self.client.get(reverse('client_login')), 'Client login')
        self.assertContains(self.client.get(reverse('advocate_login')), 'Advocate login')
        self.assertContains(self.client.get(reverse('client_register')), 'Create your client account')
