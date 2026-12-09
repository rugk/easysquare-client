"""Tests for Easysquare client HTTP behavior."""

import unittest
from unittest.mock import MagicMock, patch

import requests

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


def _login(client: EasysquareClient, session: MagicMock) -> None:
    """Establish an authenticated test session through the public login method."""
    session.post.return_value.status_code = 200
    client.login("user", "password")
    session.reset_mock()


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
        _login(client, session)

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

    def test_logout_uses_configured_get_endpoint(self) -> None:
        """Send the captured GET logoff request using the session cookie jar."""
        session = MagicMock()
        client = EasysquareClient(
            config=EasysquareConfig(
                base_url="https://portal.example/tenant",
                login_page_path="signin",
                logout_path="/account/logout",
            ),
            session=session,
        )
        _login(client, session)

        client.logout()

        session.get.assert_called_once()
        call = session.get.call_args
        self.assertEqual(call.args[0], "https://portal.example/tenant/account/logout")
        self.assertEqual(call.kwargs["params"], {"_": call.kwargs["headers"]["utc"]})
        self.assertEqual(call.kwargs["headers"]["Accept"], "*/*")
        self.assertEqual(call.kwargs["headers"]["Referer"], "https://portal.example/tenant/signin")
        self.assertTrue(call.kwargs["headers"]["oppc-id"])
        with self.assertRaisesRegex(EasysquareError, "Call login"):
            client.get_consumption_entries()
        session.get.assert_called_once()

    def test_logout_is_optional_on_close(self) -> None:
        """Allow callers to disable the default logout-on-close behavior."""
        session = MagicMock()
        client = EasysquareClient(
            config=EasysquareConfig(logout_on_close=False),
            session=session,
        )
        _login(client, session)

        client.close()

        session.get.assert_not_called()
        session.close.assert_not_called()

        logout_session = MagicMock()
        logout_client = EasysquareClient(session=logout_session)
        _login(logout_client, logout_session)

        logout_client.close()

        logout_session.get.assert_called_once()
        logout_session.close.assert_not_called()

    def test_logout_on_close_defaults_to_enabled(self) -> None:
        """Enable logout-on-close by default while keeping it configurable."""
        self.assertTrue(EasysquareConfig().logout_on_close)

    def test_logout_request_failures_are_reported(self) -> None:
        """Keep the login state and report transport errors on logout."""
        session = MagicMock()
        client = EasysquareClient(session=session)
        _login(client, session)
        session.get.side_effect = requests.ConnectionError("offline")

        with self.assertRaisesRegex(EasysquareError, "logout endpoint"):
            client.logout()

        session.get.side_effect = None
        session.get.return_value.__enter__.return_value.iter_content.return_value = [
            _BOXLIST_XML
        ]
        self.assertEqual(len(client.get_consumption_entries()), 1)

    def test_rejects_oversized_http_response(self) -> None:
        """Stop streaming when the configured response limit is exceeded."""
        session = MagicMock()
        response = session.get.return_value.__enter__.return_value
        response.iter_content.return_value = [b"x" * 11]
        client = EasysquareClient(
            config=EasysquareConfig(max_response_bytes=10),
            session=session,
        )
        _login(client, session)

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
