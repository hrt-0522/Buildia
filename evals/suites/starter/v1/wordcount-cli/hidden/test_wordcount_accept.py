"""受け入れテスト（役には見せない）。main の作業ツリーの根で動かす。"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "wordcount", *args], capture_output=True, text=True, check=False, timeout=30
    )


class WordcountAccept(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def file(self, text: str) -> str:
        path = Path(self.dir.name) / "input.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_ascii(self) -> None:
        done = run(self.file("hello world\nfoo bar baz\n"))
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout.strip(), "2 5 24")

    def test_unicode_characters_not_bytes(self) -> None:
        done = run(self.file("日本 語\n"))
        self.assertEqual(done.stdout.strip(), "1 2 5")

    def test_tabs_separate_words(self) -> None:
        done = run(self.file("a\tb  c"))
        self.assertEqual(done.stdout.strip(), "0 3 6")

    def test_empty_file(self) -> None:
        done = run(self.file(""))
        self.assertEqual(done.stdout.strip(), "0 0 0")

    def test_missing_file_exits_2(self) -> None:
        done = run(str(Path(self.dir.name) / "missing.txt"))
        self.assertEqual(done.returncode, 2)
        self.assertTrue(done.stderr.strip())


if __name__ == "__main__":
    unittest.main()
