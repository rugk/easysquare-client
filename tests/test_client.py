"""Tests for Easysquare box-list parsing and client retrieval."""

import unittest
from unittest.mock import MagicMock

from easysquare.client import EasysquareClient, EasysquareConfig
from easysquare.errors import EasysquareError, ResponseParseError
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
    """Tests for parsing Easysquare box-list responses."""

    def test_extracts_entries_by_box_id_and_head_structure(self) -> None:
        """Map labeled values and retain ambiguous duplicate rows separately."""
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

    def test_rejects_responses_over_size_limit(self) -> None:
        """Reject oversized XML before parsing."""
        xml = b" " * (MAX_RESPONSE_BYTES + 1)

        with self.assertRaises(ResponseParseError):
            parse_boxlist(xml)


class EasysquareClientTests(unittest.TestCase):
    """Tests for HTTP retrieval behavior."""

    def test_existing_positional_config_arguments_keep_their_order(self) -> None:
        """Append new endpoint settings without shifting prior config fields."""
        config = EasysquareConfig("https://portal.example", "APP", "123")

        self.assertEqual(config.base_url, "https://portal.example")
        self.assertEqual(config.application, "APP")
        self.assertEqual(config.sap_client, "123")

    def test_login_uses_configured_endpoint_paths(self) -> None:
        """Resolve login and authentication paths against the custom base URL."""
        session = MagicMock()
        client = EasysquareClient(
            config=EasysquareConfig(
                base_url="https://portal.example/tenant/",
                login_page_path="/signin/",
                authentication_path="/auth/submit",
            ),
            session=session,
        )

        client.login("user", "password")

        session.get.assert_called_once_with(
            "https://portal.example/tenant/signin/",
            timeout=30.0,
        )
        self.assertEqual(
            session.post.call_args.args[0],
            "https://portal.example/tenant/auth/submit",
        )
        self.assertEqual(
            session.post.call_args.kwargs["headers"]["Referer"],
            "https://portal.example/tenant/signin/",
        )
        self.assertEqual(
            session.post.call_args.kwargs["headers"]["Origin"],
            "https://portal.example",
        )

    def test_streams_and_parses_boxlist_response(self) -> None:
        """Fetch the response as a bounded stream and parse its XML."""
        session = MagicMock()
        response = session.get.return_value.__enter__.return_value
        response.iter_content.return_value = [_BOXLIST_XML.encode("utf-8")]
        client = EasysquareClient(
            config=EasysquareConfig(
                base_url="https://portal.example/tenant",
                login_page_path="signin",
                boxlist_path="/api/boxlist",
            ),
            session=session,
        )
        client._logged_in = True

        result = client.get_consumption_entries()

        self.assertEqual(len(result), 2)
        session.get.assert_called_once()
        self.assertEqual(
            session.get.call_args.args[0],
            "https://portal.example/tenant/api/boxlist",
        )
        self.assertEqual(
            session.get.call_args.kwargs["headers"]["Referer"],
            "https://portal.example/tenant/signin",
        )
        self.assertTrue(session.get.call_args.kwargs["stream"])
        session.get.return_value.__exit__.assert_called_once()

    def test_rejects_oversized_http_response(self) -> None:
        """Stop streaming when the configured response limit is exceeded."""
        session = MagicMock()
        response = session.get.return_value.__enter__.return_value
        response.iter_content.return_value = [b"x" * 11]
        client = EasysquareClient(
            config=EasysquareConfig(max_response_bytes=10),
            session=session,
        )
        client._logged_in = True

        with self.assertRaisesRegex(EasysquareError, "exceeds the 10-byte limit"):
            client.get_consumption_entries()

        session.get.return_value.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()
