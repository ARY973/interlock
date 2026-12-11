"""
Shared test posture.

Django forces DEBUG off during tests, which means the operator-key rule in
governance/permissions.py would refuse every write in every test — correct
behaviour for a misconfigured deployment, and noise for tests that are about
something else.

So the default posture here is "local development": no key configured, DEBUG
on, writes open. The key's actual behaviour is tested deliberately in
test_permissions.py, which overrides these settings per test.
"""

import pytest


@pytest.fixture(autouse=True)
def writes_open_by_default(settings):
    settings.DEBUG = True
    settings.INTERLOCK_API_KEY = ""
