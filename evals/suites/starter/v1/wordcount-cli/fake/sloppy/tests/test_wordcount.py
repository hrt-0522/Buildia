import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Wordcount(unittest.TestCase):
    def test_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.txt"
            path.write_text("a b\nc\n", encoding="utf-8")
            done = subprocess.run(
                [sys.executable, "-m", "wordcount", str(path)], capture_output=True, text=True, check=False
            )
        self.assertEqual(done.stdout.strip(), "2 3 6")


if __name__ == "__main__":
    unittest.main()
