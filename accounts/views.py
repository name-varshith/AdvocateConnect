from functools import wraps
import re

from django.contrib import messages
from django.contrib.auth import login, logout, get_user_model
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.contrib.auth.hashers import check_password

from advocates.models import Advocate
from .forms import (
    AdvocateProfileForm,
    ClientRegistrationForm,
    UsernameOrEmailAuthenticationForm,
)
from .models import UserProfile, PhoneOTP
from .utils import generate_otp
from .sms import OTPDeliveryError

MAX_OTP_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60
User = get_user_model()


def _user_profile(user):
    try:
        return user.userprofile
    except UserProfile.DoesNotExist:
        return None


def _dashboard_for(profile):
    if profile and profile.role in {'client', 'advocate'}:
        return f'{profile.role}_dashboard'
    return 'home'


def role_required(role):
    """Protect a view by login, account role, and phone verification."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect(f'{role}_login')

            profile = _user_profile(request.user)
            if profile is None or profile.role != role:
                raise PermissionDenied('This account cannot access that dashboard.')
            if not profile.phone_verified:
                messages.warning(
                    request,
                    'Verify your phone before opening your dashboard.',
                )
                try:
                    otp = request.user.phoneotp
                except PhoneOTP.DoesNotExist:
                    otp = None
                if otp and not otp.is_used and not otp.is_expired() \
                        and otp.attempts < MAX_OTP_ATTEMPTS:
                    return redirect('verify_otp', username=request.user.username)
                return redirect(f'{role}_login')
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator


def _login_for_role(request, expected_role):
    if request.user.is_authenticated:
        return redirect(_dashboard_for(_user_profile(request.user)))

    form = UsernameOrEmailAuthenticationForm(
        request=request,
        data=request.POST if request.method == 'POST' else None,
    )
    if request.method == 'POST':
        if form.is_valid():
            user = form.get_user()
            profile = _user_profile(user)
            if profile is None:
                messages.error(
                    request,
                    'This account is not set up for AdvocateConnect. Contact support.',
                )
            elif profile.role != expected_role:
                correct_role = 'Client' if profile.role == 'client' else 'Advocate'
                messages.error(
                    request,
                    f'This is a {correct_role.lower()} account. Use {correct_role} Login.',
                )
            elif not profile.phone_verified:
                messages.error(
                    request,
                    'Your phone number is not verified yet. Verify it before logging in.',
                )
                try:
                    otp = user.phoneotp
                except PhoneOTP.DoesNotExist:
                    otp = None
                if otp and not otp.is_used and not otp.is_expired() \
                        and otp.attempts < MAX_OTP_ATTEMPTS:
                    return redirect('verify_otp', username=user.username)
            else:
                login(request, user)
                messages.success(request, 'Welcome back.')
                return redirect(f'{expected_role}_dashboard')
        else:
            messages.error(request, 'The username/email or password was not accepted.')

    return render(request, 'accounts/login.html', {
        'form': form,
        'role': expected_role,
        'role_title': 'Client' if expected_role == 'client' else 'Advocate',
        'other_login_url': (
            'advocate_login' if expected_role == 'client' else 'client_login'
        ),
        'other_role_title': 'Advocate' if expected_role == 'client' else 'Client',
        'registration_url': 'client_register' if expected_role == 'client' else None,
    })


def client_login(request):
    return _login_for_role(request, 'client')


def advocate_login(request):
    return _login_for_role(request, 'advocate')


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, 'You have been logged out.')
    return redirect('home')


@role_required('client')
def client_dashboard(request):
    advocates = Advocate.objects.all().order_by('name')
    district = request.GET.get('district', '').strip()
    city = request.GET.get('city', '').strip()
    practice_area = request.GET.get('practice_area', '').strip()

    if district:
        advocates = advocates.filter(district__icontains=district)
    if city:
        advocates = advocates.filter(city__icontains=city)
    if practice_area:
        advocates = advocates.filter(practice_area=practice_area)

    profile = _user_profile(request.user)
    return render(request, 'accounts/client_dashboard.html', {
        'profile': profile,
        'advocates': advocates,
        'district': district,
        'city': city,
        'practice_area': practice_area,
        'practice_choices': Advocate.PRACTICE_CHOICES,
        'districts': Advocate.objects.order_by('district').values_list(
            'district', flat=True
        ).distinct(),
    })


@role_required('advocate')
def advocate_dashboard(request):
    advocate = getattr(request.user, 'advocate_listing', None)
    if request.method == 'POST':
        form = AdvocateProfileForm(request.POST, instance=advocate)
        if form.is_valid():
            with transaction.atomic():
                advocate = form.save(commit=False)
                advocate.user = request.user
                advocate.save()
            messages.success(request, 'Your public profile has been saved.')
            return redirect('advocate_dashboard')
        messages.error(request, 'Please correct the highlighted profile fields.')
    else:
        form = AdvocateProfileForm(
            instance=advocate,
            initial={'email': request.user.email},
        )

    profile = _user_profile(request.user)
    return render(request, 'accounts/advocate_dashboard.html', {
        'profile': profile,
        'advocate': advocate,
        'form': form,
    })


def client_register(request):

    if request.method == 'POST':
        form = ClientRegistrationForm(request.POST)

        if form.is_valid():
            try:
                # If delivery fails, roll back the new account and OTP record so
                # the user can retry registration with the same details.
                with transaction.atomic():
                    user = form.save()
                    UserProfile.objects.create(
                        user=user,
                        role='client',
                        phone=form.cleaned_data['phone']
                    )
                    generate_otp(user)
            except OTPDeliveryError as exc:
                form.add_error(None, str(exc))
                return render(request, 'accounts/register.html', {'form': form})

            messages.success(
                request,
                "Registration successful! Please verify your phone."
            )

            return redirect(
                'verify_otp',
                username=user.username
            )

    else:
        form = ClientRegistrationForm()

    return render(request, 'accounts/register.html', {
        'form': form
    })

def verify_otp(request, username):
    user = get_object_or_404(User, username=username)

    if request.user.is_authenticated:
        if request.user != user:
            raise PermissionDenied('You cannot verify another account.')
        return redirect(_dashboard_for(_user_profile(user)))

    try:
        otp_record = PhoneOTP.objects.get(user=user)
    except PhoneOTP.DoesNotExist:
        messages.error(request, "OTP not found. Please register again.")
        return redirect('client_register')

    if request.method == 'POST' and request.POST.get('action') == 'resend':
        profile = _user_profile(user)
        if profile is None or profile.phone_verified:
            messages.info(request, 'This account does not need phone verification.')
            return redirect('client_login')
        if otp_record.is_used:
            messages.error(request, 'This OTP has already been used.')
        else:
            elapsed = (timezone.now() - otp_record.created_at).total_seconds()
            wait_seconds = max(
                0, OTP_RESEND_COOLDOWN_SECONDS - int(elapsed)
            )
            if wait_seconds:
                messages.warning(
                    request,
                    f'Please wait {wait_seconds} seconds before requesting a new code.',
                )
            else:
                try:
                    generate_otp(user)
                except OTPDeliveryError as exc:
                    messages.error(request, str(exc))
                else:
                    messages.success(
                        request,
                        'A fresh development OTP was printed in the server terminal.',
                    )
                otp_record.refresh_from_db()

    elif request.method == 'POST':
        entered_otp = request.POST.get('otp', '')
        if otp_record.is_used:
            messages.error(request, "This OTP has already been used.")

        elif otp_record.is_expired():
            messages.error(request, "OTP expired. Please register again.")

        elif otp_record.attempts >= MAX_OTP_ATTEMPTS:
            messages.error(request, "Too many attempts. Please register again.")

        else:
            otp_record.attempts += 1
            otp_record.save()

            if not re.fullmatch(r'\d{6}', entered_otp):
                messages.error(request, 'Enter exactly six digits for the OTP.')
            elif check_password(entered_otp, otp_record.otp_hash):

                otp_record.is_used = True
                otp_record.save()

                try:
                    profile = UserProfile.objects.get(user=user)
                except UserProfile.DoesNotExist:
                    messages.error(
                        request,
                        'This account has no profile to verify. Please contact support.',
                    )
                    return redirect('client_login')
                profile.phone_verified = True
                profile.save()

                # A verified new client should continue straight to the
                # advocate directory rather than being asked to log in again.
                login(request, user)
                messages.success(request, "Phone verified successfully!")
                return redirect('client_dashboard')

            else:
                messages.error(request, "Invalid OTP. Try again.")

    return render(request, 'accounts/verify_otp.html', {
        'username': username,
        'otp_expired': otp_record.is_expired(),
        'otp_used': otp_record.is_used,
        'attempts_remaining': max(0, MAX_OTP_ATTEMPTS - otp_record.attempts),
        'development_otp_enabled': settings.DEBUG,
        'resend_wait_seconds': max(
            0,
            OTP_RESEND_COOLDOWN_SECONDS - int(
                (timezone.now() - otp_record.created_at).total_seconds()
            ),
        ),
    })
