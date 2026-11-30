"""Show Al-Marsad as an activity on your Discord desktop profile."""

from __future__ import annotations

import argparse
import os
import sys
import time
from contextlib import suppress
from pathlib import Path

from dotenv import load_dotenv


def main() -> int:
    load_dotenv(Path(__file__).with_name(".env"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client-id", default=os.getenv("MARSAD_DISCORD_CLIENT_ID", ""),
                        help="Discord Application ID from General Information")
    parser.add_argument("--image", help="Optional image key from the application's Rich Presence assets")
    args = parser.parse_args()

    client_id = args.client_id.strip()
    if not client_id.isascii() or not client_id.isdecimal():
        parser.error("Set MARSAD_DISCORD_CLIENT_ID in .env or pass --client-id with the numeric Application ID.")

    try:
        from pypresence import Presence
        from pypresence.exceptions import DiscordNotFound, PyPresenceException
    except ImportError:
        print('Install the optional dependency with: python -m pip install -e ".[presence]"',
              file=sys.stderr)
        return 1

    activity = {
        "details": "Building Al-Marsad",
        "state": "A fictional society with five characters",
        "start": int(time.time()),
        "buttons": [{"label": "View Al-Marsad on GitHub", "url": "https://github.com/O1Wg/al-marsad"}],
    }
    if args.image:
        activity.update(large_image=args.image, large_text="Al-Marsad — المرصد")

    rpc = Presence(client_id)
    connected = False
    try:
        rpc.connect()
        connected = True
        rpc.update(**activity)
        print("Discord Rich Presence is active. Press Ctrl+C to stop.")
        while True:
            time.sleep(30)
    except KeyboardInterrupt:
        return 0
    except DiscordNotFound:
        print("Open the Discord desktop app and run presence.py again.", file=sys.stderr)
        return 1
    except (PyPresenceException, OSError) as error:
        print(f"Discord Rich Presence could not start: {error}", file=sys.stderr)
        return 1
    finally:
        if connected:
            with suppress(PyPresenceException, OSError):
                rpc.close()


if __name__ == "__main__":
    raise SystemExit(main())
