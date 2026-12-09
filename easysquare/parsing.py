"""Parsing helpers for Easysquare box-list XML responses."""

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
_KWH_RE = re.compile(r"([+-]?\d+(?:[.,]\d+)?)\s*kWh\b", re.IGNORECASE)
_PERCENT_RE = re.compile(r"([+-]?\d+(?:[.,]\d+)?)\s*%")

_CATEGORY_BY_BOX_ID: dict[str, Literal["heating", "hot_water"]] = {
    "HEATING": "heating",
    "HOT_WATER": "hot_water",
}


class ConsumptionComparisons(TypedDict):
    """Named comparison values; meanings follow the observed UI provisionally."""

    month_over_month_pct: float | None
    year_over_year_pct: float | None
    building_average_deviation_pct: float | None
    average_user_deviation_pct: float | None


class ConsumptionEntry(TypedDict):
    """Typed consumption fields extracted from one box-list record."""

    category: Literal["heating", "hot_water"]
    period: str
    ids: list[str]
    date: str | None
    consumption_kwh: float | None
    comparisons: ConsumptionComparisons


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
            # The first row is only tentatively a building-average deviation;
            # the reported UI identifies the second as average-user deviation.
            building_average_rows = [
                value
                for title, value in detail_rows
                if title == "Gebäude-Ø"
            ]
            entries.append(
                {
                    "category": category,
                    "period": period,
                    "ids": ids,
                    "date": _direct_child_text(head, "date"),
                    "consumption_kwh": _parse_value(
                        _first_row_value(detail_rows, "Verbrauch"),
                        _KWH_RE,
                    ),
                    "comparisons": {
                        "month_over_month_pct": _parse_value(
                            _first_row_value(detail_rows, "Monatsabw."),
                            _PERCENT_RE,
                        ),
                        "year_over_year_pct": _parse_value(
                            _first_row_value(detail_rows, "Jahresabw."),
                            _PERCENT_RE,
                        ),
                        "building_average_deviation_pct": _parse_value(
                            building_average_rows[0]
                            if building_average_rows
                            else None,
                            _PERCENT_RE,
                        ),
                        "average_user_deviation_pct": _parse_value(
                            building_average_rows[1]
                            if len(building_average_rows) > 1
                            else None,
                            _PERCENT_RE,
                        ),
                    },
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


def _detail_rows(head: ET.Element) -> list[tuple[str, str]]:
    details = next(
        (child for child in head if _local_name(child.tag) == "details"),
        None,
    )
    if details is None:
        return []
    return [
        (" ".join(row.get("title", "").split()), _text(row))
        for row in _children(details, "row")
    ]


def _first_row_value(
    rows: list[tuple[str, str]],
    title: str,
) -> str | None:
    return next((value for row_title, value in rows if row_title == title), None)


def _parse_value(value: str | None, pattern: re.Pattern[str]) -> float | None:
    if value is None:
        return None
    match = pattern.search(value)
    if match is None:
        return None
    return float(match.group(1).replace(",", "."))


def _direct_child_text(element: ET.Element, name: str) -> str | None:
    child = next(
        (child for child in element if _local_name(child.tag) == name),
        None,
    )
    if child is None:
        return None
    value = _text(child)
    return value or None


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if _local_name(child.tag) == name]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(element: ET.Element) -> str:
    return " ".join(" ".join(element.itertext()).split())
