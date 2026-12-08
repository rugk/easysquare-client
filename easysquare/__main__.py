"""Command-line entry point for the Easysquare MVP."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from .client import (
    AuthenticationError,
    EasysquareClient,
    EasysquareConfig,
    EasysquareError,
)


def main() -> int:
    """Run the command-line client and print consumption data as JSON."""
    parser = argparse.ArgumentParser(
        description="Fetch Easysquare heating and hot-water consumption data."
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv(
            "EASYSQUARE_BASE_URL", "https://portal1s.easysquare.com"
        ),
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
        application=args.application,
        sap_client=args.sap_client,
    )

    try:
        with EasysquareClient(config) as client:
            client.login(username, password)
            entries = client.get_consumption_entries()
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
