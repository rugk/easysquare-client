"""Easysquare consumption-data client."""

from __future__ import annotations

import base64
import re
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import requests


_UUID_RE = re.compile(
    r"\b[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}\b"
)
_MONTH_RE = re.compile(r"(?<![\d-])\d{4}-(?:0[1-9]|1[0-2])(?!-\d)")
_KWH_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*kWh\b", re.IGNORECASE)
_PERCENT_RE = re.compile(r"[+-]?\d+(?:[.,]\d+)?\s*%")


class EasysquareError(Exception):
    """Base error for Easysquare client failures."""


class AuthenticationError(EasysquareError):
    """Raised when the portal rejects or fails to establish a login."""


class ResponseParseError(EasysquareError):
    """Raised when the portal response cannot be parsed."""


@dataclass(frozen=True)
class EasysquareConfig:
    """Portal and application settings for one Easysquare instance."""

    base_url: str = "https://portal1s.easysquare.com"
    application: str = "ESQ_TENA_CSM"
    sap_client: str = "581"
    api_version: str = "6.280"
    portal_version: str = "6.280.5"
    language: str = "de"
    timeout_seconds: float = 30.0


class EasysquareClient:
    """Authenticate and retrieve consumption entries from the box list."""

    def __init__(
        self,
        config: EasysquareConfig | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config or EasysquareConfig()
        self.session = session or requests.Session()
        self._logged_in = False

    def close(self) -> None:
        """Close the underlying HTTP session."""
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
        login_page = f"{base_url}/meinelwb/index.html"
        auth_url = f"{base_url}/meinelwb/api5/authenticate"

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
                    "Origin": base_url,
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

    def get_consumption_entries(self) -> list[dict[str, Any]]:
        """Fetch and parse the consumption box list."""
        if not self._logged_in:
            raise EasysquareError("Call login() before requesting consumption data")

        url = f"{self.config.base_url.rstrip('/')}/prorex/xmlforms"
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
            response = self.session.get(
                url,
                params=params,
                headers={
                    "Accept": "text/plain, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": (
                        f"{self.config.base_url.rstrip('/')}/meinelwb/index.html"
                    ),
                },
                timeout=self.config.timeout_seconds,
            )
            response.raise_for_status()
        except requests.RequestException as err:
            raise EasysquareError(
                "Could not retrieve the Easysquare consumption box list"
            ) from err

        return parse_boxlist(response.content)


def parse_boxlist(xml_content: str | bytes) -> list[dict[str, object]]:
    """Extract recognizable monthly entries from a box-list XML response.

    The supplied formatted examples do not retain original XML element names.
    This initial parser therefore extracts visible category names, periods,
    UUIDs, kWh strings, and percentages without assigning meanings to metrics.
    """
    _validate_xml_content(xml_content)

    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as err:
        raise ResponseParseError("Easysquare returned invalid XML") from err

    parents = {child: parent for parent in root.iter() for child in parent}
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    for element in root.iter():
        category = _category_from_text(_direct_text(element))
        if category is None:
            continue

        candidate = _find_consumption_candidate(element, parents)
        if candidate is None:
            continue

        candidate_text = _normalized_text(candidate)
        ids = _UUID_RE.findall(candidate_text)
        months = _MONTH_RE.findall(candidate_text)
        if not ids or not months:
            continue

        key = (category, months[-1], ids[0])
        if key in seen:
            continue
        seen.add(key)

        entries.append(
            {
                "category": category,
                "period": months[-1],
                "ids": list(dict.fromkeys(ids)),
                "consumption_kwh": _KWH_RE.findall(candidate_text),
                "percentages": _PERCENT_RE.findall(candidate_text),
            }
        )

    if not entries:
        raise ResponseParseError(
            "No recognizable monthly consumption entries found. "
            "The portal response structure may have changed."
        )

    return entries


def _validate_xml_content(xml_content: str | bytes) -> None:
    """Reject unsafe or unusably large XML responses before parsing."""
    if isinstance(xml_content, bytes):
        if b"<!DOCTYPE" in xml_content.upper():
            raise ResponseParseError("DOCTYPE declarations are not allowed")
    elif "<!DOCTYPE" in xml_content.upper():
        raise ResponseParseError("DOCTYPE declarations are not allowed")

    if len(xml_content) > 5_000_000:
        raise ResponseParseError("Easysquare XML response is unexpectedly large")


def _find_consumption_candidate(
    element: ET.Element,
    parents: dict[ET.Element, ET.Element],
) -> ET.Element | None:
    """Find the nearest ancestor containing a UUID and month."""
    candidate: ET.Element | None = element
    while candidate is not None:
        candidate_text = _normalized_text(candidate)
        if _UUID_RE.search(candidate_text) and _MONTH_RE.search(candidate_text):
            break
        candidate = parents.get(candidate)
    return candidate


def _normalized_text(element: ET.Element) -> str:
    """Join and normalize text in an XML element and its descendants."""
    return " ".join(" ".join(element.itertext()).split())


def _category_from_text(text: str) -> str | None:
    """Map captured German category labels to MVP category names."""
    if "Warmwasserverbräuche" in text:
        return "hot_water"
    if "Heizverbräuche" in text:
        return "heating"
    return None

def _direct_text(element: ET.Element) -> str:
    """Return normalized text contained directly in one XML element."""
    return " ".join((element.text or "").split())
