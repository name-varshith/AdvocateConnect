# MSG91 SMS OTP setup

The current registration flow generates and verifies six-digit OTPs locally. It stores only Django's password hash, with a five-minute expiry and five-attempt limit, and prints development OTPs to the server terminal. It does not send SMS. The MSG91 adapter and configuration notes below are preparatory; the active registration flow must be explicitly updated and safely tested before live delivery is enabled.

## MSG91 account configuration

1. [Create an MSG91 account](https://control.msg91.com/signup/) and obtain its Auth Key from the account dashboard.
2. For Indian destinations, complete DLT registration and approval for the entity, sender/header, and exact OTP message content. Map the approved sender and template in MSG91.
3. Create an SMS Flow template whose variable carries the OTP. The default API variable name is `VAR1`; it must match the variable name in the flow and its approved DLT mapping. Copy the Flow template ID.

MSG91's Flow API binds the sender to the configured template and accepts `template_id`, recipient mobile numbers in country-code format, and matching variable values. This project sends the number as digits, such as `919876543210`.

## Server environment

The app reads settings directly from environment variables; it does not load a `.env` file. Keep the Auth Key out of source control and chat. In PowerShell, set the values for the server process after the MSG91 setup is approved:

```powershell
$env:OTP_DELIVERY_BACKEND = "msg91"
$env:MSG91_OTP_SMS_ENABLED = "true"
$env:MSG91_AUTH_KEY = "set-this-in-your-private-environment"
$env:MSG91_FLOW_ID = "your-approved-flow-id"
$env:MSG91_OTP_VARIABLE = "VAR1"
```

For development and automated checks, leave `OTP_DELIVERY_BACKEND` as `console` (the default). Real SMS also requires `MSG91_OTP_SMS_ENABLED=true`; this switch defaults to false so configuring credentials alone cannot send messages.

## Safe verification

The accounts app tests mock the HTTP call and confirm the request shape, local hash/expiry behavior, and disabled-delivery guard. They do not contact MSG91 or send SMS. A real delivery check should be done only after the account, sender, and template are approved and the project owner chooses a test number.
