"""Easysquare consumption-data client."""

from __future__ import annotations

import base64
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

import requests

from .errors import AuthenticationError, EasysquareError, ResponseParseError
from .parsing import (
    MAX_RESPONSE_BYTES,
    ConsumptionComparisons,
    ConsumptionEntry,
    parse_boxlist,
)

__all__ = [
    "AuthenticationError",
    "ConsumptionComparisons",
    "ConsumptionEntry",
    "EasysquareClient",
    "EasysquareConfig",
    "EasysquareError",
    "ResponseParseError",
    "parse_boxlist",
]


@dataclass(frozen=True)
class EasysquareConfig:  # pylint: disable=too-many-instance-attributes
    """Portal and application settings for one Easysquare instance."""

    base_url: str = "https://portal1s.easysquare.com"
    application: str = "ESQ_TENA_CSM"
    sap_client: str = "581"
    api_version: str = "6.280"
    portal_version: str = "6.280.5"
    language: str = "de"
    timeout_seconds: float = 30.0
    max_response_bytes: int = MAX_RESPONSE_BYTES
    login_page_path: str = "meinelwb/index.html"
    authentication_path: str = "meinelwb/api5/authenticate"
    boxlist_path: str = "prorex/xmlforms"
    logout_path: str = "meinelwb/api5/logoff"
    logout_on_close: bool = True


class EasysquareClient:
    """Authenticate and retrieve consumption entries from the box list."""

    def __init__(
        self,
        config: EasysquareConfig | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config or EasysquareConfig()
        self.session = session if session is not None else requests.Session()
        self._owns_session = session is None
        self._logged_in = False

    def close(self) -> None:
        """Optionally log out, then close an HTTP session created by this client."""
        try:
            if self.config.logout_on_close and self._logged_in:
                self.logout()
        finally:
            if self._owns_session:
                self.session.close()

    def __enter__(self) -> EasysquareClient:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def login(self, username: str, password: str) -> None:
        """Log in and retain the portal's cookies in the session.

        Username uppercasing follows the supplied portal notes and should be
        verified for other Easysquare instances.
        """
        base_url = self.config.base_url.rstrip("/")
        login_page = _endpoint_url(base_url, self.config.login_page_path)
        auth_url = _endpoint_url(base_url, self.config.authentication_path)
        origin = urlsplit(base_url)
        origin_header = f"{origin.scheme}://{origin.netloc}"

        try:
            self.session.get(
                login_page,
                timeout=self.config.timeout_seconds,
            ).raise_for_status()

            credential_string = urlencode(
                {"user": username.upper(), "password": password}
            )
            encoded_credentials = base64.b64encode(
                credential_string.encode("utf-8")
            ).decode("ascii")

            response = self.session.post(
                auth_url,
                params={
                    "api": self.config.api_version,
                    "sap-language": self.config.language,
                },
                data={"sap-ffield_b64": encoded_credentials},
                headers={
                    "Accept": "text/html, */*; q=0.01",
                    "X-CSRF-Token": "fetch",
                    "X-Requested-With": "XMLHttpRequest",
                    "Origin": origin_header,
                    "Referer": login_page,
                    "oppc-id": str(uuid.uuid4()).upper(),
                },
                timeout=self.config.timeout_seconds,
            )
        except requests.RequestException as err:
            raise EasysquareError(
                "Could not reach the Easysquare login endpoint"
            ) from err

        if response.status_code == 401:
            raise AuthenticationError(
                "Easysquare rejected the username or password"
            )

        try:
            response.raise_for_status()
        except requests.HTTPError as err:
            raise AuthenticationError(
                f"Easysquare login failed with HTTP {response.status_code}"
            ) from err

        self._logged_in = True

    def logout(self) -> None:
        """Log out of the portal using the authenticated session cookies."""
        if not self._logged_in:
            raise EasysquareError("Call login() before logging out")

        base_url = self.config.base_url.rstrip("/")
        logout_url = _endpoint_url(base_url, self.config.logout_path)
        login_page = _endpoint_url(base_url, self.config.login_page_path)
        timestamp = str(int(time.time() * 1000))

        try:
            self.session.get(
                logout_url,
                params={"_": timestamp},
                headers={
                    "Accept": "*/*",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": login_page,
                    "oppc-id": str(uuid.uuid4()).upper(),
                    "utc": timestamp,
                },
                timeout=self.config.timeout_seconds,
            ).raise_for_status()
        except requests.RequestException as err:
            raise EasysquareError(
                "Could not reach the Easysquare logout endpoint"
            ) from err

        self._logged_in = False

    def get_consumption_entries(self) -> list[ConsumptionEntry]:
        """Fetch and parse the consumption box list."""
        if not self._logged_in:
            raise EasysquareError("Call login() before requesting consumption data")

        url = _endpoint_url(self.config.base_url, self.config.boxlist_path)
        login_page = _endpoint_url(
            self.config.base_url,
            self.config.login_page_path,
        )
        params = {
            "application": self.config.application,
            "sap-client": self.config.sap_client,
            "command": "action",
            "name": "boxlist",
            "api": self.config.api_version,
            "head-oppc-version": self.config.portal_version,
            "type": "open",
            "_": str(int(time.time() * 1000)),
        }

        try:
            with self.session.get(
                url,
                params=params,
                headers={
                    "Accept": "text/plain, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": login_page,
                },
                timeout=self.config.timeout_seconds,
                stream=True,
            ) as response:
                response.raise_for_status()
                content = _read_bounded_response(
                    response,
                    self.config.max_response_bytes,
                )
        except requests.RequestException as err:
            raise EasysquareError(
                "Could not retrieve the Easysquare consumption box list"
            ) from err

        return parse_boxlist(content, max_bytes=self.config.max_response_bytes)


def _endpoint_url(base_url: str, path: str) -> str:
    """Append a configurable endpoint path to the configured portal base URL."""
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def _read_bounded_response(
    response: requests.Response,
    max_bytes: int,
) -> bytes:
    """Read a streamed response without exceeding the configured size limit."""
    content = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        if len(content) + len(chunk) > max_bytes:
            raise EasysquareError(
                f"Easysquare response exceeds the {max_bytes}-byte limit"
            )
        content.extend(chunk)
    return bytes(content)
