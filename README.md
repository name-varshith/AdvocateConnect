# AdvocateConnect

AdvocateConnect is a Django application that connects clients with advocate profiles. It includes client registration and phone OTP verification, role-based client and advocate login, dashboards, advocate search, and profile pages.

## Local development (Windows PowerShell)

From this directory, create and activate a virtual environment, install Django, and enable development mode:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DJANGO_DEBUG = "true"
```

In local development, Django creates a temporary secret key if `DJANGO_SECRET_KEY` is not set. This key changes when the server restarts, which can sign out local sessions.

Create the local database and run the app:

```powershell
py manage.py migrate
py manage.py createsuperuser
py manage.py runserver
```

Open `http://127.0.0.1:8000/`. Client registration is at `/accounts/register/`; client and advocate login pages are at `/accounts/login/client/` and `/accounts/login/advocate/`.

Development OTPs are printed in the server terminal only. This behavior requires `DJANGO_DEBUG=true` and must never be enabled in production. No SMS is sent by this development OTP flow. The local SQLite database is excluded from Git, so a fresh checkout starts with an empty database; use the Django admin to add advocate profiles.

## Production configuration

Set these variables in the deployment environment (never commit real values):

- `DJANGO_DEBUG=false`
- `DJANGO_SECRET_KEY` to a newly generated, persistent, private Django secret key
- `DJANGO_ALLOWED_HOSTS` to a comma-separated list of the deployment hostnames

For example, generate a key locally with `py -c "import secrets; print(secrets.token_urlsafe(50))"`, then store it in the hosting provider's private environment settings. Do not put it in source code, GitHub, or chat.

## Tests

Run the Django checks and test suites with:

```powershell
py manage.py check
py manage.py test
```

## SMS status

The active registration OTP flow is development-only and prints the OTP to the server terminal. It does not send SMS. `MSG91_SETUP.md` describes the future provider setup; do not enable live delivery until the code path, account, sender, template, and DLT configuration are ready and a test recipient is approved.
