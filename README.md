# Easysquare client

A small standalone Python client and CLI for retrieving the [Easysquare](https://www.easysquare.com/) heating
and hot-water consumption box list. It uses an `aiohttp` session for HTTP
requests and does not request individual detail forms by default.

## Run

Python 3.11+ is required.

The client API is asynchronous and accepts a caller-managed
`aiohttp.ClientSession`; Home Assistant can provide its shared session while
the standalone CLI creates and closes its own.

```sh
python -m pip install -e .
EASYSQUARE_USERNAME='your-login' python -m easysquare
```

The password is prompted securely, or can be supplied through
`EASYSQUARE_PASSWORD`. Configuration can be adjusted with `--login-url`,
`--authentication-path`, `--boxlist-path`, `--application`, `--sap-client`, and
`--logout-path`, or corresponding `EASYSQUARE_*` environment variables.
Provide the full login page URL (for example
`https://portal1s.easysquare.com/meinelwb/index.html`). Authentication and
logout paths are resolved relative to its containing directory; the box-list
path is resolved from the URL's origin. Logout-on-close is enabled by default; use
`--no-logout-on-close` or `EASYSQUARE_LOGOUT_ON_CLOSE=false` to disable it.
The async `client.logout()` method is also available for explicit logout.
Leading slashes on configurable endpoint paths are ignored.

## Output

Each JSON entry contains a numeric `consumption_kwh`, the period and IDs, the
portal's ISO-8601 `date` string, and a `comparisons` object with named numeric
fields: `month_over_month_pct`, `year_over_year_pct`,
`building_average_deviation_pct`, and `average_user_deviation_pct`. Missing or
placeholder values such as `-` are returned as `null`. Comparison names reflect
the observed labels and UI, but the two repeated `Gebäude-Ø` rows are still
provisional; see the API findings.

Shortened example:
```json
[
  {
    "category": "heating",
    "period": "2026-10",
    "ids": [
      "11111111-1111-4111-8111-111111111111",
      "22222222-2222-4222-8222-222222222222"
    ],
    "date": "2026-11-23T03:30:15Z",
    "consumption_kwh": 110.314,
    "comparisons": {
      "month_over_month_pct": 100.66,
      "year_over_year_pct": null,
      "building_average_deviation_pct": -7.03,
      "average_user_deviation_pct": -20.0
    }
  },
  {
    "category": "hot_water",
    "period": "2026-07",
    "ids": [
      "11111111-1111-4111-8111-111111111112",
      "22222222-2222-4222-8222-2222222222223"
    ],
    "date": "2026-05-23T03:41:56Z",
    "consumption_kwh": 47.811,
    "comparisons": {
      "month_over_month_pct": null,
      "year_over_year_pct": null,
      "building_average_deviation_pct": -22.06,
      "average_user_deviation_pct": -80.86
    }
  }
]
```

## Tests

```sh
python -m unittest discover -s tests
```

## Publishing

Publishing runs for a published GitHub Release. Before the first release,
configure a PyPI trusted publisher for the `rugk/ha-integration-easysquare`
repository, using the `publish.yml` workflow and the `pypi` environment. Tag
releases with the project version, such as `v0.1.0`; the workflow checks the tag,
runs tests, builds and validates distributions, then publishes stable releases.
Prereleases are built but not published.

## Limitations and security

This client is based on one supplied Easysquare portal capture. Its application ID,
SAP client, API version, box IDs, and localized labels may differ on other
instances. The formatted XML preserves useful element structure, but the
comparison meanings and repeated labels are not a verified API contract.
Validate the mapping against another sanitized response before relying on it.

Use HTTPS. Do not log or commit passwords, encoded credentials, session cookies,
unredacted HAR files, or responses containing tenant personal data.

## License

This project is licensed under the MIT License. See [LICENSE](./LICENSE).
