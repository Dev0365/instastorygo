from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.cache import TTLCache
from app.store import LookupStore
from scripts import delete_lookup_data


class DeleteLookupDataTest(unittest.TestCase):
    def test_command_removes_only_matching_lookup_and_cache_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            store = LookupStore(data_dir / "lookups.db")
            store.record(
                requested="removeme",
                returned="removeme",
                source="test",
                status="ok",
            )
            store.record(
                requested="keep-me",
                returned="keep-me",
                source="test",
                status="ok",
            )
            store.close()

            cache = TTLCache(data_dir / "cache.db")
            cache.set(
                "profile:test:removeme",
                {"username": "removeme", "requested_username": "removeme"},
                900,
            )
            cache.set(
                "profile:test:keep-me",
                {"username": "keep-me", "requested_username": "keep-me"},
                900,
            )
            cache.close()

            with patch(
                "sys.argv",
                [
                    "delete_lookup_data",
                    "removeme",
                    "--data-dir",
                    str(data_dir),
                ],
            ):
                self.assertEqual(delete_lookup_data.main(), 0)

            store = LookupStore(data_dir / "lookups.db")
            try:
                names = {row["requested_username"] for row in store.recent(20)}
                self.assertEqual(names, {"keep-me"})
            finally:
                store.close()

            cache = TTLCache(data_dir / "cache.db")
            try:
                self.assertIsNone(cache.get("profile:test:removeme"))
                self.assertIsNotNone(cache.get("profile:test:keep-me"))
            finally:
                cache.close()


if __name__ == "__main__":
    unittest.main()
