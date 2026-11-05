"""Lets a browser fixture see whether its test failed, so it can keep a screenshot and trace."""
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when == "call":
        item.call_failed = rep.failed
        # The failure, and anything the server logged while it happened: a traceback can be the actual cause.
        item.call_error = (f"{rep.longreprtext}\n\n--- captured log ---\n{rep.caplog}\n--- stderr ---\n{rep.capstderr}"
                           if rep.failed else "")
