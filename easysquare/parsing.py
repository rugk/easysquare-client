"""Parsing helpers for Easysquare box-list responses."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Literal, TypedDict

from .errors import ResponseParseError


MAX_RESPONSE_BYTES = 5 * 1024 * 1024

_UUID_RE = re.compile(
    r"\b[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}\b"
)
_MONTH_RE = re.compile(r"(?<![\d-])\d{4}-(?:0[1-9]|1[0-2])(?!-\d)")
_KWH_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*kWh\b", re.IGNORECASE)
_PERCENT_RE = re.compile(r"[+-]?\d+(?:[.,]\d+)?\s*%")

_CATEGORY_BY_BOX_ID: dict[str, Literal["heating", "hot_water"]] = {
    "HEATING": "heating",
    "HOT_WATER": "hot_water",
}


class ConsumptionEntry(TypedDict):
    """Visible consumption fields extracted from one box-list record."""

    category: Literal["heating", "hot_water"]
    period: str
    ids: list[str]
    consumption_kwh: list[str]
    percentages: list[str]


def parse_boxlist(
    xml_content: str | bytes,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> list[ConsumptionEntry]:
    """Extract monthly entries from the observed namespaced box-list format."""
    content_size = (
        len(xml_content.encode("utf-8"))
        if isinstance(xml_content, str)
        else len(xml_content)
    )
    if content_size > max_bytes:
        raise ResponseParseError(
            f"Easysquare response exceeds the {max_bytes}-byte limit"
        )

    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as err:
        raise ResponseParseError("Easysquare returned invalid XML") from err

    entries: list[ConsumptionEntry] = []
    seen: set[tuple[str, str, str]] = set()

    for box in root.iter():
        if _local_name(box.tag) != "box":
            continue

        category = _CATEGORY_BY_BOX_ID.get(box.get("boxid", ""))
        if category is None:
            continue

        for head in _children(box, "head"):
            ids = _extract_ids(head)
            period = _extract_period(head)
            if not ids or period is None:
                continue

            key = (category, period, ids[0])
            if key in seen:
                continue
            seen.add(key)

            detail_rows = _detail_rows(head)
            entries.append(
                {
                    "category": category,
                    "period": period,
                    "ids": ids,
                    "consumption_kwh": [
                        value
                        for row in detail_rows
                        for value in _KWH_RE.findall(row)
                    ],
                    "percentages": [
                        value
                        for row in detail_rows
                        for value in _PERCENT_RE.findall(row)
                    ],
                }
            )

    if not entries:
        raise ResponseParseError(
            "No recognizable monthly consumption entries found. "
            "The portal response structure may have changed."
        )

    return entries


def _extract_ids(head: ET.Element) -> list[str]:
    values = (
        _text(child)
        for child in head
        if _local_name(child.tag) in {"id", "originalId"}
    )
    return list(
        dict.fromkeys(
            match for value in values for match in _UUID_RE.findall(value)
        )
    )


def _extract_period(head: ET.Element) -> str | None:
    sort_criteria = next(
        (child for child in head if _local_name(child.tag) == "sortCriteria"),
        None,
    )
    if sort_criteria is None:
        return None

    periods = {
        match
        for criterion in _children(sort_criteria, "criterion")
        for match in _MONTH_RE.findall(_text(criterion))
    }
    return next(iter(periods)) if len(periods) == 1 else None


def _detail_rows(head: ET.Element) -> list[str]:
    details = next(
        (child for child in head if _local_name(child.tag) == "details"),
        None,
    )
    if details is None:
        return []
    return [_text(row) for row in _children(details, "row")]


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if _local_name(child.tag) == name]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(element: ET.Element) -> str:
    return " ".join(" ".join(element.itertext()).split())
