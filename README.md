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
`--login-page-path`, `--authentication-path`, `--boxlist-path`, `--application`,
`--sap-client`, and `--logout-path`, or corresponding `EASYSQUARE_*`
environment variables. Logout-on-close is enabled by default; use
`--no-logout-on-close` or `EASYSQUARE_LOGOUT_ON_CLOSE=false` to disable it.
`client.logout()` is also available for explicit logout.
Endpoint paths are relative to `--base-url` (leading slashes are ignored).

## Output

Each JSON entry contains a numeric `consumption_kwh`, the period and IDs, the
portal's ISO-8601 `date` string, and a `comparisons` object with named numeric
fields: `month_over_month_pct`, `year_over_year_pct`,
`building_average_deviation_pct`, and `average_user_deviation_pct`. Missing or
placeholder values such as `-` are returned as `null`. Comparison names reflect
the observed labels and UI, but the two repeated `Gebäude-Ø` rows are still
provisional; see the API findings.

## Tests

```sh
python -m unittest discover -s tests
```

## Limitations and security

This MVP is based on one supplied Easysquare portal capture. Its application ID,
SAP client, API version, box IDs, and localized labels may differ on other
instances. The formatted XML preserves useful element structure, but the
comparison meanings and repeated labels are not a verified API contract.
Validate the mapping against another sanitized response before relying on it.

Use HTTPS. Do not log or commit passwords, encoded credentials, session cookies,
unredacted HAR files, or responses containing tenant personal data.
