"""Процесс «ночь» в processes и раздел night говорят одно и то же: runner и queue совпадают."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_factory_night import FactoryRepo, factory  # noqa: E402


class NightAgreesWithProcess(FactoryRepo):
    def notes(self, **changes):
        self.data["processes"][0].update(changes)
        return factory.check(self.data, self.repo)

    def test_same_paths_no_notes(self):
        self.assertEqual(self.notes(), [])

    def test_other_queue_in_process(self):
        self.write("route/factory/other.md", "")
        self.assertEqual(self.notes(queue="route/factory/other.md"), ["night и processes:ночь — разные queue"])

    def test_other_runner_in_process(self):
        self.assertEqual(self.notes(runner="scripts/check_post.py"), ["night и processes:ночь — разные runner"])

    def test_queue_missing_on_disk(self):
        self.assertEqual(self.notes(queue="нет/такой.md"),
                         ["processes:ночь: queue нет/такой.md — файла нет", "night и processes:ночь — разные queue"])

    def test_runner_missing_on_disk(self):
        self.assertEqual(self.notes(runner="нет/такого.py"),
                         ["processes:ночь: runner нет/такого.py — файла нет",
                          "night и processes:ночь — разные runner"])


if __name__ == "__main__":
    unittest.main()
