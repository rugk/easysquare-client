# Easysquare consumption data MVP

A small standalone Python client and CLI for retrieving the Easysquare heating
and hot-water consumption box list. It keeps HTTP cookies in a `requests`
session and does not request individual detail forms by default.

## Run

Python 3.11+ is required.

```sh
python -m pip install -e .
EASYSQUARE_USERNAME='your-login' python -m easysquare
```

The password is prompted securely, or can be supplied through
`EASYSQUARE_PASSWORD`. Configuration can be adjusted with `--base-url`,
`--application`, and `--sap-client`, or corresponding environment variables.

## Tests

```sh
python -m unittest discover -s tests
```

## Limitations and security

This MVP is based on one supplied Easysquare portal capture. Its application ID,
SAP client, API version, and localized category labels may differ on other
instances. The attached excerpts do not preserve full XML element names, so the
initial parser extracts visible identifiers, periods, kWh strings, and
percentages without guessing the meaning of comparison values. Validate it
against a newly captured, sanitized raw response before relying on it.

Use HTTPS. Do not log or commit passwords, encoded credentials, session cookies,
unredacted HAR files, or responses containing tenant personal data.
