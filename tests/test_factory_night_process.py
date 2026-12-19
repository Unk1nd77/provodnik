"""`factory.py check`: night и processes:ночь пишут runner и queue дважды — расхождение должно быть замечено."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_factory_night import FactoryRepo, shell, factory  # noqa: E402


class NightProcessAgreeTest(FactoryRepo):
    def test_whole_charter_has_no_problems(self):
        self.assertEqual(factory.check(self.data, self.repo), [])

    def test_different_queue_is_reported(self):
        data = self.recharter(lambda d: d["processes"][0].update(queue="route/factory/night.jsonl"))
        self.assertEqual(factory.check(data, self.repo), ["night и processes:ночь — разные queue"])

    def test_different_runner_is_reported(self):
        data = self.recharter(lambda d: d["processes"][0].update(runner=shell("tools/v1.py")))
        self.assertEqual(factory.check(data, self.repo), ["night и processes:ночь — разные runner"])


if __name__ == "__main__":
    unittest.main()
