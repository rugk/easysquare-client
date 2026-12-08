"""Tests for Easysquare client HTTP behavior."""

import unittest
from unittest.mock import MagicMock, patch

from easysquare.client import EasysquareClient, EasysquareConfig
from easysquare.errors import EasysquareError


_BOXLIST_XML = b"""<boxlist xmlns="http://www.openpromos.com/OPPC/XMLForms">
  <box boxid="HEATING">
    <head>
      <id>11111111-1111-4111-8111-111111111111</id>
      <sortCriteria><criterion>2026-10</criterion></sortCriteria>
      <details><row title="Verbrauch">42,5 kWh</row></details>
    </head>
  </box>
</boxlist>"""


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
        response.iter_content.return_value = [_BOXLIST_XML]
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

        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0]["consumption_kwh"], 42.5)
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

    def test_closes_only_a_session_created_by_the_client(self) -> None:
        """Injected sessions remain owned by and open for their caller."""
        session = MagicMock()
        client = EasysquareClient(session=session)

        client.close()

        session.close.assert_not_called()

        with patch("easysquare.client.requests.Session") as session_factory:
            owned_session = session_factory.return_value
            owned_client = EasysquareClient()

            owned_client.close()

        owned_session.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
