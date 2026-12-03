import re

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from advocates.models import Advocate

User = get_user_model()


class ClientRegistrationForm(UserCreationForm):

    first_name = forms.CharField(max_length=50)
    last_name = forms.CharField(max_length=50)

    email = forms.EmailField(required=True)

    phone = forms.CharField(
        max_length=16,
        help_text='Use international format, for example +919876543210.',
    )

    class Meta:
        model = User
        fields = [
            'username',
            'first_name',
            'last_name',
            'email',
            'phone',
            'password1',
            'password2'
        ]

    def clean_email(self):
        email = self.cleaned_data['email']

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "This email is already registered."
            )

        return email

    def clean_phone(self):
        phone = re.sub(r'[\s().-]', '', self.cleaned_data['phone'])
        if not re.fullmatch(r'\+[1-9]\d{7,14}', phone):
            raise forms.ValidationError(
                'Enter a valid international number, including the + and country code.'
            )
        return phone


class UsernameOrEmailAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label='Username or email',
        widget=forms.TextInput(attrs={
            'autofocus': True,
            'autocomplete': 'username',
            'placeholder': 'Username or email address',
        }),
    )

    def clean(self):
        identifier = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        if identifier and password:
            username = identifier
            if '@' in identifier:
                matches = User._default_manager.filter(email__iexact=identifier)
                if matches.count() == 1:
                    username = matches.get().get_username()
                elif matches.exists():
                    raise ValidationError(
                        self.error_messages['invalid_login'],
                        code='invalid_login',
                        params={'username': self.username_field.verbose_name},
                    )

            self.user_cache = authenticate(
                self.request, username=username, password=password
            )
            if self.user_cache is None:
                raise ValidationError(
                    self.error_messages['invalid_login'],
                    code='invalid_login',
                    params={'username': self.username_field.verbose_name},
                )
            self.confirm_login_allowed(self.user_cache)
        return self.cleaned_data


class AdvocateProfileForm(forms.ModelForm):
    class Meta:
        model = Advocate
        fields = [
            'name', 'district', 'city', 'practice_area', 'experience',
            'seniority', 'phone', 'email', 'description',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')
        self.fields['phone'].help_text = (
            'Include your country code, for example +919876543210.'
        )

    def clean_phone(self):
        phone = re.sub(r'[\s().-]', '', self.cleaned_data['phone'])
        if not re.fullmatch(r'\+[1-9]\d{7,14}', phone):
            raise forms.ValidationError(
                'Enter a valid international number, including the + and country code.'
            )
        return phone
