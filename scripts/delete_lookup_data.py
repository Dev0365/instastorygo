from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from app.cache import TTLCache
from app.store import LookupStore

USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Remove one Instagram username's lookup and cache records."
    )
    parser.add_argument("username", help="Instagram username to remove")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="directory containing cache.db and lookups.db (default: data)",
    )
    args = parser.parse_args()

    username = args.username.strip().removeprefix("@")
    if not USERNAME_RE.fullmatch(username):
        parser.error("username must contain 1-30 letters, digits, dots, or underscores")

    cache_path = args.data_dir / "cache.db"
    lookups_path = args.data_dir / "lookups.db"
    missing = [path for path in (cache_path, lookups_path) if not path.is_file()]
    if missing:
        print(
            "Refusing to continue; expected database file(s) not found: "
            + ", ".join(str(path) for path in missing),
            file=sys.stderr,
        )
        return 2

    cache = TTLCache(cache_path)
    store = LookupStore(lookups_path)
    try:
        removed_lookups = store.delete_for_username(username)
        removed_cache = cache.delete_profile(username)
    finally:
        store.close()
        cache.close()

    print(
        f"Removed {removed_lookups} lookup record(s) and "
        f"{removed_cache} cached profile record(s) for @{username}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
