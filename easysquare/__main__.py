"""Command-line entry point for the Easysquare MVP."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import sys

import aiohttp

from .client import (
    AuthenticationError,
    ConsumptionEntry,
    EasysquareClient,
    EasysquareConfig,
    EasysquareError,
)


async def _fetch_entries(
    config: EasysquareConfig,
    username: str,
    password: str,
) -> list[ConsumptionEntry]:
    """Fetch consumption data with a caller-managed aiohttp session."""
    async with aiohttp.ClientSession() as session:
        async with EasysquareClient(session=session, config=config) as client:
            await client.login(username, password)
            return await client.get_consumption_entries()


def main() -> int:
    """Run the command-line client and print consumption data as JSON."""
    parser = argparse.ArgumentParser(
        description="Fetch Easysquare heating and hot-water consumption data."
    )
    defaults = EasysquareConfig()
    parser.add_argument(
        "--base-url",
        default=os.getenv("EASYSQUARE_BASE_URL", defaults.base_url),
    )
    parser.add_argument(
        "--login-page-path",
        default=os.getenv("EASYSQUARE_LOGIN_PAGE_PATH", defaults.login_page_path),
    )
    parser.add_argument(
        "--authentication-path",
        default=os.getenv(
            "EASYSQUARE_AUTHENTICATION_PATH",
            defaults.authentication_path,
        ),
    )
    parser.add_argument(
        "--boxlist-path",
        default=os.getenv("EASYSQUARE_BOXLIST_PATH", defaults.boxlist_path),
    )
    parser.add_argument(
        "--logout-path",
        default=os.getenv("EASYSQUARE_LOGOUT_PATH", defaults.logout_path),
    )
    parser.add_argument(
        "--logout-on-close",
        action=argparse.BooleanOptionalAction,
        default=defaults.logout_on_close,
        help="Log out when closing the client session (enabled by default).",
    )
    logout_env = os.getenv("EASYSQUARE_LOGOUT_ON_CLOSE")
    if logout_env is not None:
        normalized_logout_env = logout_env.lower()
        if normalized_logout_env in {"1", "true", "yes", "on"}:
            parser.set_defaults(logout_on_close=True)
        elif normalized_logout_env in {"0", "false", "no", "off"}:
            parser.set_defaults(logout_on_close=False)
        else:
            parser.error(
                "EASYSQUARE_LOGOUT_ON_CLOSE must be a boolean "
                "(true/false, yes/no, on/off, or 1/0)"
            )
    parser.add_argument(
        "--application",
        default=os.getenv("EASYSQUARE_APPLICATION", "ESQ_TENA_CSM"),
    )
    parser.add_argument(
        "--sap-client",
        default=os.getenv("EASYSQUARE_SAP_CLIENT", "581"),
    )
    parser.add_argument("--username", default=os.getenv("EASYSQUARE_USERNAME"))
    args = parser.parse_args()

    username = args.username or input("Easysquare username/email: ").strip()
    password = os.getenv("EASYSQUARE_PASSWORD")
    if password is None:
        password = getpass.getpass("Easysquare password: ")

    config = EasysquareConfig(
        base_url=args.base_url,
        login_page_path=args.login_page_path,
        authentication_path=args.authentication_path,
        boxlist_path=args.boxlist_path,
        logout_path=args.logout_path,
        logout_on_close=args.logout_on_close,
        application=args.application,
        sap_client=args.sap_client,
    )

    try:
        entries = asyncio.run(_fetch_entries(config, username, password))
    except AuthenticationError as err:
        print(f"Authentication failed: {err}", file=sys.stderr)
        return 2
    except EasysquareError as err:
        print(f"Easysquare request failed: {err}", file=sys.stderr)
        return 1

    print(json.dumps(entries, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
