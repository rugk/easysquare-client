# Agent instructions

## Project purpose

This repository contains a small, standalone Python client for retrieving heating and hot-water consumption data from an Easysquare tenant portal. Keep portal-specific retrieval and parsing independent from any future Home Assistant integration.

## Development practices

- Use Python 3.11+ and follow the existing package structure under `easysquare/`.
- Keep HTTP access in the client layer and parsing logic testable independently.
- Add or update tests under `tests/` for parser and client behavior. Run them with `python -m unittest discover -s tests`.
- Keep endpoint settings configurable where practical; do not assume portal application IDs or SAP parameters are universal.
- Treat the remote XML as untrusted input. Avoid loading external entities or schemas, impose reasonable response limits, and fail clearly on unexpected response formats.
- Do not infer the meaning of localized fields or comparison values without evidence from the raw response structure.

### Code-style
- avoid using abbreviations in variables etc.

## Security and privacy

- Never commit credentials, encoded credentials, session cookies, unredacted HAR files, or tenant personal information.
- Do not log passwords, cookies, or full detailed-form responses. Prefer the box-list endpoint, which provides the consumption data needed by the MVP while avoiding the detailed form's personal tenant/address fields.
- Use HTTPS and secure credential prompting/configuration. Treat any captured session cookie as sensitive and potentially exposed.
- In documentation and test fixtures, use sanitized or synthetic examples.

## Scope

The current endpoint behavior and XML parsing are based on a single supplied portal capture. Document uncertainty and avoid presenting instance-specific identifiers, labels, or versions as a guaranteed public API contract.
