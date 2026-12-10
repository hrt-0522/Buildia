import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ai_sample.app import classify


class ClassifyTest(unittest.TestCase):
    def test_a_positive_sentence(self) -> None:
        assert classify("最高の一日") == "positive"

    def test_an_unknown_answer_is_neutral(self) -> None:
        assert classify("天気") == "neutral"
