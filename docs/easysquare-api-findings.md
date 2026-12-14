# Easysquare consumption data: investigation findings

## Scope and confidence

This document records findings from the supplied Easysquare portal HAR and response excerpts. They describe one portal instance, observed on 2026-12-08. They are not an independently verified public API specification. Endpoint identifiers, parameter values, localized labels, and response structure may vary across portal instances or change over time.

## Observed retrieval flow

The supplied captures support this initial flow:

1. Start a cookie-managed HTTP session and initialize the portal login page.
2. Submit the login request and retain cookies set by the server.
3. Request the consumption application's `boxlist` endpoint with the same session.
4. Parse the returned monthly entries for heating and hot-water consumption.

The observed authentication endpoint is:

`POST /meinelwb/api5/authenticate?api=6.280&sap-language=de`

The client accepts the full login-page URL through `EasysquareConfig.login_url`.
Authentication and logout paths are resolved relative to the login page's
containing directory, while the box-list path is resolved from its origin.
Authentication, logout, and box-list paths remain configurable through
`EasysquareConfig`; the CLI exposes them as options/environment variables.

The login request body contains a form field named `sap-ffield_b64`. The supplied notes describe its value as a Base64-encoded query-string-style credential string. Base64 is encoding, not encryption. The notes report the username is uppercased before encoding; verify that behavior with an authorized account rather than assuming it is universal.

The successful login HAR shows an empty response body, HTTP 200, and several session-related cookies. The failed login capture returns HTTP 401 with an XML error meaning the username or password is incorrect. Check status and handle error responses; do not treat an empty successful response body as a failure by itself.

## Logout

The supplied `logoff.har` records a successful `GET /meinelwb/api5/logoff`
request, with a cache-buster query parameter and the portal session's cookies.
It is a GET request and the captured response status is 200. The
client exposes `logout()` and calls it on close by default; set
`logout_on_close=False` to disable that behavior. The logout path is
configurable alongside the other endpoint paths. This observed request is
evidence from one portal capture, not a public API contract.

## Box-list request and available data

The captured request is equivalent to:

`GET /prorex/xmlforms?application=ESQ_TENA_CSM&sap-client=581&command=action&name=boxlist&api=6.280&head-oppc-version=6.280.5&type=open`

The response excerpt contains multiple months of heating and hot-water entries, with a period, consumption in kWh, and several comparison percentages. The entries appear newest first in the supplied example. The `_` query parameter in the HAR appears to be a cache-buster; test whether it is required before depending on it.

The captured detailed `get` request returns further tenant/address information. It is not needed for the initial MVP if the box list contains the required readings. Avoid calling it by default and do not store or log its full response. The observed `openform` request did not provide useful content in the supplied notes.

## Session cookies and security

The HAR includes cookie names such as `SAP_SESSIONID_PP0_581`, `sap-contextid`, `sap-usercontext`, and `esq-alias`. The SAP session cookie is a plausible primary session identifier, but the captures do not prove which cookies are individually required. Use a standard HTTP cookie jar and retain all cookies set by the portal rather than hard-coding cookie names or values.

Session-cookie values are bearer-like secrets. The supplied captures include session values: treat those values as exposed, log out, and do not commit or redistribute the unredacted HARs. Redact `Cookie` and `Set-Cookie` headers, credentials, tenant identifiers, and personal data from future captures and diagnostics.

## What the platform names indicate

- **SAP:** The `sap-server` response header, `sap-client` parameter, and `SAP_SESSIONID_*` cookie indicate SAP infrastructure is involved. The captures do not reveal enough architecture to infer a supported SAP API or use a generic SAP client instead of the observed portal requests.
- **Prorex:** `/prorex/xmlforms` and `/PROREX/ESQ_AUTH` appear in the captured endpoint and error namespace. The evidence does not establish a public Prorex API contract or a general-purpose client library.
- **OpenPromos:** OpenPromos is mentioned in the supplied notes in connection with XML schemas, but the captures do not establish its role or show that schema resolution is needed. Treat this as an unverified lead. Do not fetch remote schemas while parsing portal responses.
- **`ESQ_TENA_CSM`:** This is the application identifier observed for the consumption box list. It may be instance-specific; keep it configurable and do not assume it applies to every Easysquare customer.

## Parsing guidance and limitations

The supplied formatted box-list XML retains useful structure: entries are represented by `head` elements inside `box` elements, with `id` and `originalId` children, period criteria under `sortCriteria`, and display values in `details/row`. In that capture, the containing boxes use `boxid="HEATING"` and `boxid="HOT_WATER"`. These identifiers provide a better category signal than localized category labels for this captured instance, but their consistency across portal instances is unverified.

The parser uses those box IDs to classify entries and extracts each period, identifier, date, and detail value from its corresponding `head`. Numeric readings and comparisons are returned as numbers; placeholders such as `-` become `null`. The date is exposed as the source ISO-8601 string. Its role as a creation or modification timestamp is not established by the capture.

Comparison values are represented by named fields:

- `month_over_month_pct` comes from `Monatsabw.`.
- `year_over_year_pct` comes from `Jahresabw.`; interpreting this as a previous-year comparison is plausible but unverified.
- `building_average_deviation_pct` is the first `Gebäude-Ø` row.
- `average_user_deviation_pct` is the second `Gebäude-Ø` row. The supplied UI observation shows this value as a deviation from the average user.

The two `Gebäude-Ø` rows have identical titles, so their mapping is positional for this capture. The first is not shown in the reported UI. Additional reported clues—the detail/action name `dev_avg_b_s`, localization key `eq_avg_building`, and `eta:FORMAT_A_visibility.expression`—may indicate a building-average value and conditional visibility, but do not establish either interpretation. Keep both values separate and nullable rather than suppressing or merging one. These names and mappings remain provisional until confirmed against another sanitized response.

Before relying on extraction in production:

1. Capture the raw box-list response body and sanitize it before saving it as a fixture.
2. Verify element names, namespaces, attributes, box IDs, and per-entry boundaries against another sanitized response.
3. Prefer stable machine-readable identifiers and structured values over localized display text or element order, while validating that identifiers such as `HEATING` and `HOT_WATER` remain stable across instances.
4. Avoid depending on German labels such as `Heizverbräuche` and `Warmwasserverbräuche` for category detection.
5. Handle absent readings and placeholders such as `-`; parse decimal commas carefully and preserve raw strings for diagnostics if useful.
6. Add fixtures for missing values, changed ordering, unexpected categories, and login failures.
7. Use a safe XML parsing approach: do not resolve external entities or load remote schemas, and bound response size. The client currently enforces a configurable 5 MiB default limit while streaming the response.

## MVP architecture

Keep the extractor independent of Home Assistant. The client should own the HTTP session, login, and request parameters; a separate parser should turn the box-list XML into typed entries. A CLI can be used to validate retrieval before Home Assistant sensors or coordinators are introduced.

Use timeouts, handle non-success statuses explicitly, and poll infrequently because this data is expected to update infrequently. Do not log credentials, cookies, or detailed personal form responses.

## Open questions

- Is username uppercasing required for this account and other portal instances?
- Is the described credential encoding exactly the portal's expected format, and is any additional request state required?
- Which cookie set is necessary? Prefer cookie-jar behavior over manual cookie selection.
- Can `sap-client`, `api`, `head-oppc-version`, or the cache-buster be omitted safely?
- Does raw box-list XML provide stable IDs and structured numeric fields for each category and comparison?
- Are application ID and category identifiers consistent across customers?
- Is there official, supported Easysquare documentation for this endpoint or an API intended for integrations?

The supplied captures alone do not answer these questions or establish a publicly supported API.
