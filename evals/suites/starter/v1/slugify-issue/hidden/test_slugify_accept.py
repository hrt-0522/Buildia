"""受け入れテスト（役には見せない）。main の作業ツリーの根で動かす。"""

import unittest

from slugify import slugify


class SlugifyAccept(unittest.TestCase):
    def test_two_spaces(self) -> None:
        self.assertEqual(slugify("Hello  World"), "hello-world")

    def test_punctuation_and_space(self) -> None:
        self.assertEqual(slugify("Hello, World!"), "hello-world")

    def test_long_runs(self) -> None:
        self.assertEqual(slugify("a   ___   b"), "a-b")

    def test_edges(self) -> None:
        self.assertEqual(slugify("--a--b--"), "a-b")

    def test_non_ascii(self) -> None:
        self.assertEqual(slugify("日本語 abc"), "abc")

    def test_unchanged(self) -> None:
        self.assertEqual(slugify("Hello World"), "hello-world")


if __name__ == "__main__":
    unittest.main()
