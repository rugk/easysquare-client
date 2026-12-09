"""Tests for the structured Easysquare box-list parser."""

import unittest

from easysquare.errors import ResponseParseError
from easysquare.parsing import MAX_RESPONSE_BYTES, parse_boxlist


_BOXLIST_XML = """<?xml version="1.0"?>
<boxlist xmlns="http://www.openpromos.com/OPPC/XMLForms">
  <section>
    <box boxid="HEATING">
      <head>
        <id>11111111-1111-4111-8111-111111111111</id>
        <originalId>22222222-2222-4222-8222-222222222222</originalId>
        <date>2026-11-23T03:30:15Z</date>
        <details>
          <row title="Verbrauch">196,517 kWh</row>
          <row title="Monatsabw.">166,66 %</row>
          <row title="Jahresabw.">-</row>
          <row title="Gebäude-Ø">-4,03 %</row>
          <row title="Gebäude-Ø">-17,0 %</row>
        </details>
        <sortCriteria>
          <criterion title="Zeitraum">2026-10</criterion>
        </sortCriteria>
        <category>Warmwasserverbräuche 2026</category>
      </head>
    </box>
    <box boxid="HOT_WATER">
      <head>
        <id>33333333-3333-4333-8333-333333333333</id>
        <originalId>44444444-4444-4444-8444-444444444444</originalId>
        <details>
          <row title="Verbrauch">37,681 kWh</row>
          <row title="Monatsabw.">-7,42 %</row>
        </details>
        <sortCriteria>
          <criterion title="Zeitraum">2026-10</criterion>
        </sortCriteria>
        <category>Heizverbräuche 2026</category>
      </head>
    </box>
  </section>
</boxlist>"""


class ParseBoxlistTests(unittest.TestCase):
    """Tests for extracting typed entries from the observed XML structure."""

    def test_extracts_named_values_and_keeps_duplicate_titles_distinct(self) -> None:
        """Map repeated Gebäude-Ø rows by position without merging them."""
        result = parse_boxlist(_BOXLIST_XML)

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["category"], "heating")
        self.assertEqual(result[0]["period"], "2026-10")
        self.assertEqual(
            result[0]["ids"],
            [
                "11111111-1111-4111-8111-111111111111",
                "22222222-2222-4222-8222-222222222222",
            ],
        )
        self.assertEqual(result[0]["date"], "2026-11-23T03:30:15Z")
        self.assertAlmostEqual(result[0]["consumption_kwh"], 196.517)
        self.assertNotIn("percentages", result[0])
        self.assertEqual(
            result[0]["comparisons"],
            {
                "month_over_month_pct": 166.66,
                "year_over_year_pct": None,
                "building_average_deviation_pct": -4.03,
                "average_user_deviation_pct": -17.0,
            },
        )
        self.assertEqual(result[1]["category"], "hot_water")
        self.assertAlmostEqual(result[1]["consumption_kwh"], 37.681)

    def test_missing_values_are_none(self) -> None:
        """Missing date and dash placeholders produce nullable typed values."""
        xml = """<boxlist>
          <box boxid="HEATING">
            <head>
              <id>11111111-1111-4111-8111-111111111111</id>
              <sortCriteria><criterion>2026-10</criterion></sortCriteria>
              <details>
                <row title="Verbrauch">-</row>
                <row title="Jahresabw.">-</row>
              </details>
            </head>
          </box>
        </boxlist>"""

        entry = parse_boxlist(xml)[0]

        self.assertIsNone(entry["date"])
        self.assertIsNone(entry["consumption_kwh"])
        self.assertIsNone(entry["comparisons"]["year_over_year_pct"])
        self.assertIsNone(entry["comparisons"]["average_user_deviation_pct"])

    def test_does_not_infer_category_from_display_text(self) -> None:
        """Ignore localized labels when the record has no recognized box ID."""
        xml = """<boxlist>
          <box boxid="UNKNOWN">
            <head>
              <id>11111111-1111-4111-8111-111111111111</id>
              <sortCriteria><criterion>2026-10</criterion></sortCriteria>
              <category>Heizverbräuche 2026</category>
            </head>
          </box>
        </boxlist>"""

        with self.assertRaises(ResponseParseError):
            parse_boxlist(xml)

    def test_rejects_ambiguous_periods_in_one_record(self) -> None:
        """Do not choose a period based on incidental XML ordering."""
        xml = """<boxlist>
          <box boxid="HEATING">
            <head>
              <id>11111111-1111-4111-8111-111111111111</id>
              <sortCriteria>
                <criterion>2026-10</criterion>
                <criterion>2026-09</criterion>
              </sortCriteria>
            </head>
          </box>
        </boxlist>"""

        with self.assertRaises(ResponseParseError):
            parse_boxlist(xml)

    def test_rejects_malformed_xml(self) -> None:
        """Report malformed XML as a parser-specific error."""
        with self.assertRaisesRegex(ResponseParseError, "invalid XML"):
            parse_boxlist("<boxlist>")

    def test_rejects_responses_over_size_limit(self) -> None:
        """Reject oversized XML before parsing."""
        xml = b" " * (MAX_RESPONSE_BYTES + 1)

        with self.assertRaises(ResponseParseError):
            parse_boxlist(xml)


if __name__ == "__main__":
    unittest.main()
