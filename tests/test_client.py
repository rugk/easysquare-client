"""Tests for Easysquare client HTTP behavior."""

import unittest
from unittest.mock import AsyncMock, MagicMock, Mock

import aiohttp

from easysquare.client import EasysquareClient, EasysquareConfig
from easysquare.errors import AuthenticationError, EasysquareError


_BOXLIST_XML = b"""<boxlist xmlns="http://www.openpromos.com/OPPC/XMLForms">
  <box boxid="HEATING">
    <head>
      <id>11111111-1111-4111-8111-111111111111</id>
      <sortCriteria><criterion>2026-10</criterion></sortCriteria>
      <details><row title="Verbrauch">42,5 kWh</row></details>
    </head>
  </box>
</boxlist>"""


async def _chunks(*values: bytes):
    for value in values:
        yield value


def _response_context(
    *,
    status: int = 200,
    chunks: tuple[bytes, ...] = (),
) -> tuple[MagicMock, MagicMock]:
    response = MagicMock()
    response.status = status
    response.raise_for_status = Mock()
    response.content.iter_chunked = Mock(side_effect=lambda _: _chunks(*chunks))

    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=response)
    context.__aexit__ = AsyncMock(return_value=None)
    return context, response


def _session(
    *,
    chunks: tuple[bytes, ...] = (_BOXLIST_XML,),
    auth_status: int = 200,
) -> tuple[MagicMock, MagicMock, MagicMock]:
    session = MagicMock()
    get_context, get_response = _response_context(chunks=chunks)
    post_context, post_response = _response_context(status=auth_status)
    session.get.return_value = get_context
    session.post.return_value = post_context
    return session, get_response, post_response


async def _login(client: EasysquareClient) -> None:
    """Establish an authenticated test session through the public login method."""
    await client.login("user", "password")


class EasysquareClientTests(unittest.IsolatedAsyncioTestCase):
    """Tests for asynchronous HTTP retrieval behavior."""

    def test_login_url_is_the_first_positional_config_value(self) -> None:
        """Accept the full login URL as the config's first positional value."""
        config = EasysquareConfig(
            "https://portal.example/meinelwb/index.html",
            "APP",
            "123",
        )

        self.assertEqual(
            config.login_url,
            "https://portal.example/meinelwb/index.html",
        )
        self.assertEqual(config.application, "APP")
        self.assertEqual(config.sap_client, "123")

    def test_client_keeps_config_as_its_first_positional_argument(self) -> None:
        """Retain the original config argument position after session injection."""
        session, _, _ = _session()
        config = EasysquareConfig(
            login_url="https://portal.example/meinelwb/index.html"
        )

        client = EasysquareClient(config, session=session)

        self.assertIs(client.config, config)

    async def test_login_uses_configured_endpoint_paths(self) -> None:
        """Resolve auth paths beside the configured full login URL."""
        session, _, _ = _session()
        client = EasysquareClient(
            session=session,
            config=EasysquareConfig(
                login_url="https://portal.example/tenant/index.html",
                authentication_path="/auth/submit",
            ),
        )

        await client.login("user", "password")

        session.get.assert_called_once_with(
            "https://portal.example/tenant/index.html",
            timeout=30.0,
        )
        self.assertEqual(
            session.post.call_args.args[0],
            "https://portal.example/tenant/auth/submit",
        )
        self.assertEqual(
            session.post.call_args.kwargs["headers"]["Referer"],
            "https://portal.example/tenant/index.html",
        )
        self.assertEqual(
            session.post.call_args.kwargs["headers"]["Origin"],
            "https://portal.example",
        )

    async def test_full_login_url_resolves_client_endpoints(self) -> None:
        """Resolve app endpoints beside the login page and boxlist at host root."""
        session, _, _ = _session()
        client = EasysquareClient(
            session=session,
            config=EasysquareConfig(
                login_url="https://portal.example/meinelwb/index.html",
            ),
        )

        await _login(client)
        await client.get_consumption_entries()
        await client.logout()

        self.assertEqual(
            session.get.call_args_list[0].args[0],
            "https://portal.example/meinelwb/index.html",
        )
        self.assertEqual(
            session.post.call_args.args[0],
            "https://portal.example/meinelwb/api5/authenticate",
        )
        self.assertEqual(
            session.get.call_args_list[1].args[0],
            "https://portal.example/prorex/xmlforms",
        )
        self.assertEqual(
            session.get.call_args_list[2].args[0],
            "https://portal.example/meinelwb/api5/logoff",
        )

    async def test_streams_and_parses_boxlist_response(self) -> None:
        """Fetch the response as a bounded stream and parse its XML."""
        session, _, _ = _session()
        client = EasysquareClient(
            session=session,
            config=EasysquareConfig(
                login_url="https://portal.example/tenant/signin",
                boxlist_path="/api/boxlist",
            ),
        )
        await _login(client)

        result = await client.get_consumption_entries()

        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0]["consumption_kwh"], 42.5)
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(
            session.get.call_args.args[0],
            "https://portal.example/api/boxlist",
        )
        self.assertEqual(
            session.get.call_args.kwargs["headers"]["Referer"],
            "https://portal.example/tenant/signin",
        )
        self.assertEqual(session.get.call_args.kwargs["timeout"], 30.0)
        session.get.return_value.__aexit__.assert_awaited()

    async def test_logout_uses_configured_get_endpoint(self) -> None:
        """Send the captured GET logoff request using the session cookie jar."""
        session, _, _ = _session()
        client = EasysquareClient(
            session=session,
            config=EasysquareConfig(
                login_url="https://portal.example/tenant/signin",
                logout_path="/account/logout",
            ),
        )
        await _login(client)

        await client.logout()

        call = session.get.call_args
        self.assertEqual(call.args[0], "https://portal.example/tenant/account/logout")
        self.assertEqual(call.kwargs["params"], {"_": call.kwargs["headers"]["utc"]})
        self.assertEqual(call.kwargs["headers"]["Accept"], "*/*")
        self.assertEqual(
            call.kwargs["headers"]["Referer"],
            "https://portal.example/tenant/signin",
        )
        self.assertTrue(call.kwargs["headers"]["oppc-id"])
        with self.assertRaisesRegex(EasysquareError, "Call login"):
            await client.get_consumption_entries()
        self.assertEqual(session.get.call_count, 2)

    async def test_rejects_unauthorized_login(self) -> None:
        """Translate an unauthorized response into an authentication error."""
        session, _, _ = _session(auth_status=401)
        client = EasysquareClient(session=session)

        with self.assertRaisesRegex(AuthenticationError, "rejected"):
            await client.login("user", "password")

    async def test_logout_is_optional_on_close(self) -> None:
        """Allow callers to disable the default logout-on-close behavior."""
        session, _, _ = _session()
        client = EasysquareClient(
            session=session,
            config=EasysquareConfig(logout_on_close=False),
        )
        await _login(client)

        await client.close()

        session.get.assert_called_once()
        session.close.assert_not_called()

        logout_session, _, _ = _session()
        logout_client = EasysquareClient(session=logout_session)
        await _login(logout_client)

        await logout_client.close()

        self.assertEqual(logout_session.get.call_count, 2)
        logout_session.close.assert_not_called()

    def test_logout_on_close_defaults_to_enabled(self) -> None:
        """Enable logout-on-close by default while keeping it configurable."""
        self.assertTrue(EasysquareConfig().logout_on_close)

    async def test_logout_request_failures_are_reported(self) -> None:
        """Keep the login state and report transport errors on logout."""
        session, _, _ = _session()
        client = EasysquareClient(session=session)
        await _login(client)
        session.get.side_effect = aiohttp.ClientConnectionError("offline")

        with self.assertRaisesRegex(EasysquareError, "logout endpoint"):
            await client.logout()

        session.get.side_effect = None
        self.assertEqual(len(await client.get_consumption_entries()), 1)

    async def test_rejects_oversized_http_response(self) -> None:
        """Stop streaming when the configured response limit is exceeded."""
        session, _, _ = _session(chunks=(b"x" * 11,))
        client = EasysquareClient(
            session=session,
            config=EasysquareConfig(max_response_bytes=10),
        )
        await _login(client)

        with self.assertRaisesRegex(EasysquareError, "exceeds the 10-byte limit"):
            await client.get_consumption_entries()

        session.get.return_value.__aexit__.assert_awaited()

    async def test_client_does_not_close_the_caller_owned_session(self) -> None:
        """Leave shared sessions open when the client is closed."""
        session, _, _ = _session()
        client = EasysquareClient(
            session=session,
            config=EasysquareConfig(logout_on_close=False),
        )

        await client.close()

        session.close.assert_not_called()


if __name__ == "__main__":
    unittest.main()
