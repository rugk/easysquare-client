"""Tests for parsing the visible fields in box-list responses."""

import unittest

from easysquare.client import parse_boxlist


class ParseBoxlistTests(unittest.TestCase):
    """Tests for parsing Easysquare box-list XML responses."""

    def test_extracts_heating_and_hot_water_entries(self) -> None:
        """Extract visible category, period, consumption, and percentage fields."""
        xml = """<?xml version=\"1.0\"?>
        <root>
          <entry>
            <id>0A10B1B9-0208-1FD1-B9DD-F7B6DC1D5810</id>
            <formId>A3E114BA-E14A-EF68-D5EC-BF6C69219F92</formId>
            <timestamp>2026-11-23T03:30:15Z</timestamp>
            <description>Lesen Sie hier Ihre monatlichen Verbräuche!</description>
            <value>196,517 kWh</value>
            <comparison>166,66 %</comparison>
            <comparison>-4,03 %</comparison>
            <period>2026-10</period>
            <icon>sap-icon://Promos/running-costs</icon>
            <title>Heizverbräuche 2026</title>
          </entry>
          <entry>
            <id>0A10B1B9-0208-1FD1-B9DD-F7B7D7931810</id>
            <formId>FF71315A-65EC-39E8-24E3-CF9C910FA3F0</formId>
            <timestamp>2026-11-23T03:30:15Z</timestamp>
            <value>37,681 kWh</value>
            <comparison>-7,42 %</comparison>
            <period>2026-10</period>
            <icon>sap-icon://Promos/bathtub</icon>
            <title>Warmwasserverbräuche 2026</title>
          </entry>
        </root>"""

        result = parse_boxlist(xml)

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["category"], "heating")
        self.assertEqual(result[0]["period"], "2026-10")
        self.assertEqual(result[0]["consumption_kwh"], ["196,517"])
        self.assertEqual(result[0]["percentages"], ["166,66 %", "-4,03 %"])
        self.assertEqual(result[1]["category"], "hot_water")
        self.assertEqual(result[1]["consumption_kwh"], ["37,681"])

    def test_accepts_doctype_and_large_valid_xml(self) -> None:
        """Parse valid XML even with a DOCTYPE."""
        xml = (
            b"<!DOCTYPE root>"
            b"<root><entry>"
            b"<id>0A10B1B9-0208-1FD1-B9DD-F7B6DC1D5810</id>"
            b"<period>2026-10</period>"
            b"<title>Heizverbr&#228;uche 2026</title>"
            b"</entry>"
            b"</root>"
        )

        result = parse_boxlist(xml)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["category"], "heating")


if __name__ == "__main__":
    unittest.main()
