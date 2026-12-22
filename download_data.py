"""Download one new development snapshot (through 2021).

This script has no option for downloading locked data.
"""

import sys
from datetime import timedelta
from pathlib import Path

from vega.config import ConfigError, load_config
from vega.data import LOCKED_FROM, DataError, download_snapshot, read_manifest

PROJECT = Path(__file__).parent


def main() -> int:
    try:
        config = load_config(PROJECT / "config.toml")
        folder = PROJECT / "data" / config.snapshot
        last_date = LOCKED_FROM - timedelta(days=1)
        download_snapshot(folder, config.first_date, last_date)
        manifest = read_manifest(folder)
    except (ConfigError, DataError) as error:
        print(f"STOPPED: {error}")
        return 1
    print(f"Saved {folder}")
    for name, value in manifest["sha256"].items():
        print(f"{name}  sha256 {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
