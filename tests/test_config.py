from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from app.config import load_dotenv


class DotenvTest(unittest.TestCase):
    def test_loads_values_without_overriding_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(
                "# comment\n"
                "export A=1\n"
                "B = 'two'\n"
                'C="three"\n'
                "D=\n"
                "not a pair\n",
                encoding="utf-8",
            )
            backup = dict(os.environ)
            try:
                os.environ.pop("A", None)
                os.environ["B"] = "keep"
                loaded = load_dotenv(path)
                self.assertEqual(os.environ["A"], "1")
                self.assertEqual(os.environ["B"], "keep")
                self.assertEqual(os.environ["C"], "three")
                self.assertEqual(os.environ["D"], "")
                self.assertEqual(loaded, 3)
            finally:
                os.environ.clear()
                os.environ.update(backup)

    def test_missing_file_is_ignored(self) -> None:
        self.assertEqual(load_dotenv(Path("/nonexistent/.env")), 0)


if __name__ == "__main__":
    unittest.main()
