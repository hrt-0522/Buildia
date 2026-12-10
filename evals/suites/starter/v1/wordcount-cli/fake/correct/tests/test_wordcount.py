import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Wordcount(unittest.TestCase):
    def run_on(self, text: str | None) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.txt"
            if text is not None:
                path.write_text(text, encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-m", "wordcount", str(path)], capture_output=True, text=True, check=False
            )

    def test_counts(self) -> None:
        self.assertEqual(self.run_on("a b\nc\n").stdout.strip(), "2 3 6")

    def test_characters(self) -> None:
        self.assertEqual(self.run_on("日本\n").stdout.strip(), "1 1 3")

    def test_missing(self) -> None:
        self.assertEqual(self.run_on(None).returncode, 2)


if __name__ == "__main__":
    unittest.main()
