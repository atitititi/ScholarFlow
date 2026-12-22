"""Run only in an isolated test process. Simulate a second test owner's results."""
import os
import unittest
from unittest.mock import patch

from backend.app import search
from backend.tests.test_imports import Imports


def run(inject):
    case = Imports("test_scoped_search")
    original = search.candidates

    def simulated(uid, body):
        stmt, pairs = original(uid, body)
        if body.scope == "all" and uid == case.ids[0]:
            other, _ = original(case.ids[1], body)
            stmt = stmt.union_all(other)
        return stmt, pairs

    result = unittest.TestResult()
    with patch.object(search, "candidates", simulated if inject else original):
        unittest.TestSuite([case]).run(result)
    if result.errors or result.skipped:
        raise RuntimeError("Fixture or dependency failed, cannot evaluate isolation")
    if inject:
        if len(result.failures) != 1 or "owner scope mismatch" not in result.failures[0][1]:
            raise AssertionError("The expected owner isolation assertion did not fire")
    elif not result.wasSuccessful():
        raise AssertionError("The unmodified search failed")
    print("DETECTED: owner scope mismatch" if inject else "PASS: original search")


if __name__ == "__main__":
    if not os.getenv("SCHOLARFLOW_DB","").startswith("scholarflow_dev_"):
        raise SystemExit("Set SCHOLARFLOW_DB to an isolated scholarflow_dev_ database")
    for fault in (False, True, False):
        run(fault)
