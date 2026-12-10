import unittest

from slugify import slugify


class SlugifyRuns(unittest.TestCase):
    def test_two_spaces(self) -> None:
        self.assertEqual(slugify("Hello  World"), "hello-world")


if __name__ == "__main__":
    unittest.main()
