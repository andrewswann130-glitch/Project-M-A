"""Lets a browser fixture see whether its test failed, so it can keep a screenshot and trace."""
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when == "call":
        item.call_failed = rep.failed
        item.call_error = rep.longreprtext if rep.failed else ""
