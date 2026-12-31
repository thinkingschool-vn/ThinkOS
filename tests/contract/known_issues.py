"""Marks for behaviour of today's Python server that looks unsafe or wrong.

The test asserts the SAFE behaviour and is expected to fail on the Python server (reported as xfailed). A server that
does the safe thing passes (reported as xpassed). So these tests describe what the Rust server should do, and never
turn today's flaw into a requirement.
"""
import pytest


def known_issue(reason: str):
    def mark(test):
        expected_failure = pytest.mark.xfail(reason="KNOWN ISSUE: " + reason, raises=AssertionError, strict=False)
        return pytest.mark.known_issue(expected_failure(test))
    return mark
