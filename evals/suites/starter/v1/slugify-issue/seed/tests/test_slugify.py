import unittest

from slugify import slugify


class Slugify(unittest.TestCase):
    def test_lowercase_and_dash(self) -> None:
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_strip_edges(self) -> None:
        self.assertEqual(slugify("!Hello"), "hello")


if __name__ == "__main__":
    unittest.main()
