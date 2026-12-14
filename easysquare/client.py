"""Easysquare consumption-data client."""

from __future__ import annotations

import asyncio
import base64
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

import aiohttp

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

    login_url: str = "https://portal1s.easysquare.com/meinelwb/index.html"
    application: str = "ESQ_TENA_CSM"
    sap_client: str = "581"
    api_version: str = "6.280"
    portal_version: str = "6.280.5"
    language: str = "de"
    timeout_seconds: float = 30.0
    max_response_bytes: int = MAX_RESPONSE_BYTES
    authentication_path: str = "api5/authenticate"
    boxlist_path: str = "prorex/xmlforms"
    logout_path: str = "api5/logoff"
    logout_on_close: bool = True


class EasysquareClient:
    """Authenticate and retrieve consumption entries from the box list."""

    def __init__(
        self,
        config: EasysquareConfig | None = None,
        *,
        session: aiohttp.ClientSession,
    ) -> None:
        self.config = config or EasysquareConfig()
        self.session = session
        self._logged_in = False

    async def close(self) -> None:
        """Optionally log out without closing the caller-owned HTTP session."""
        if self.config.logout_on_close and self._logged_in:
            await self.logout()

    async def __aenter__(self) -> EasysquareClient:
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    async def login(self, username: str, password: str) -> None:
        """Log in and retain the portal's cookies in the caller's session.

        Username uppercasing follows the supplied portal notes and should be
        verified for other Easysquare instances.
        """
        login_page = self.config.login_url
        login_directory = _url_directory(login_page)
        auth_url = _endpoint_url(
            login_directory,
            self.config.authentication_path,
        )
        origin = urlsplit(login_page)
        origin_header = f"{origin.scheme}://{origin.netloc}"

        try:
            async with self.session.get(
                login_page,
                timeout=self.config.timeout_seconds,
            ) as response:
                response.raise_for_status()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise EasysquareError(
                "Could not reach the Easysquare login endpoint"
            ) from err

        credential_string = urlencode(
            {"user": username.upper(), "password": password}
        )
        encoded_credentials = base64.b64encode(
            credential_string.encode("utf-8")
        ).decode("ascii")

        try:
            async with self.session.post(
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
            ) as response:
                if response.status == 401:
                    raise AuthenticationError(
                        "Easysquare rejected the username or password"
                    )
                response.raise_for_status()
        except aiohttp.ClientResponseError as err:
            raise AuthenticationError(
                f"Easysquare login failed with HTTP {err.status}"
            ) from err
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise EasysquareError(
                "Could not reach the Easysquare login endpoint"
            ) from err

        self._logged_in = True

    async def logout(self) -> None:
        """Log out of the portal using the authenticated session cookies."""
        if not self._logged_in:
            raise EasysquareError("Call login() before logging out")

        login_page = self.config.login_url
        logout_url = _endpoint_url(
            _url_directory(login_page),
            self.config.logout_path,
        )
        timestamp = str(int(time.time() * 1000))

        try:
            async with self.session.get(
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
            ) as response:
                response.raise_for_status()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise EasysquareError(
                "Could not reach the Easysquare logout endpoint"
            ) from err

        self._logged_in = False

    async def get_consumption_entries(self) -> list[ConsumptionEntry]:
        """Fetch and parse the consumption box list."""
        if not self._logged_in:
            raise EasysquareError("Call login() before requesting consumption data")

        origin = urlsplit(self.config.login_url)
        portal_origin = urlunsplit(
            (origin.scheme, origin.netloc, "", "", "")
        )
        url = _endpoint_url(portal_origin, self.config.boxlist_path)
        login_page = self.config.login_url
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
            async with self.session.get(
                url,
                params=params,
                headers={
                    "Accept": "text/plain, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": login_page,
                },
                timeout=self.config.timeout_seconds,
            ) as response:
                response.raise_for_status()
                content = await _read_bounded_response(
                    response,
                    self.config.max_response_bytes,
                )
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise EasysquareError(
                "Could not retrieve the Easysquare consumption box list"
            ) from err

        return parse_boxlist(content, max_bytes=self.config.max_response_bytes)


def _url_directory(url: str) -> str:
    """Return a URL's containing directory without query or fragment."""
    parsed_url = urlsplit(url)
    directory = parsed_url.path.rsplit("/", 1)[0] + "/"
    return urlunsplit(
        parsed_url._replace(path=directory, query="", fragment="")
    )


def _endpoint_url(endpoint_base_url: str, path: str) -> str:
    """Append a configurable endpoint path to a URL directory or origin."""
    parsed_base = urlsplit(endpoint_base_url)
    base_path = parsed_base.path.rstrip("/")
    endpoint_path = path.strip("/")
    resolved_path = (
        f"{base_path}/{endpoint_path}"
        if base_path
        else f"/{endpoint_path}"
    )
    if path.endswith("/") and not resolved_path.endswith("/"):
        resolved_path += "/"
    return urlunsplit(parsed_base._replace(path=resolved_path))


async def _read_bounded_response(
    response: aiohttp.ClientResponse,
    max_bytes: int,
) -> bytes:
    """Read a streamed response without exceeding the configured size limit."""
    content = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        if not chunk:
            continue
        if len(content) + len(chunk) > max_bytes:
            raise EasysquareError(
                f"Easysquare response exceeds the {max_bytes}-byte limit"
            )
        content.extend(chunk)
    return bytes(content)
