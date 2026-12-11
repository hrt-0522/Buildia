import unittest

from slugify import slugify


class SlugifyRuns(unittest.TestCase):
    def test_runs_become_one_dash(self) -> None:
        self.assertEqual(slugify("Hello  World"), "hello-world")
        self.assertEqual(slugify("Hello, World!"), "hello-world")
        self.assertEqual(slugify("a   b"), "a-b")


if __name__ == "__main__":
    unittest.main()
