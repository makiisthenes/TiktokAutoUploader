"""Checks on the provider data actually shipped in autotok/proxy_providers.py.

Every other test starts from an empty provider list (see conftest.py); these
read the real module values, so a broken sponsor entry fails here, not in a
new user's `autotok setup`.
"""
import pytest

from autotok import proxy_providers
from conftest import SHIPPED_PROVIDERS


@pytest.fixture
def shipped(monkeypatch):
    providers, step = SHIPPED_PROVIDERS
    monkeypatch.setattr(proxy_providers, "PROVIDERS", providers)
    monkeypatch.setattr(proxy_providers, "SPONSORED_STEP", step)
    return proxy_providers


def test_shipped_providers_are_well_formed(shipped):
    keys = [p.key for p in shipped.PROVIDERS]
    assert len(keys) == len(set(keys))
    for p in shipped.PROVIDERS:
        assert p.key and p.name and p.tagline
        assert shipped.signup_link(p).startswith("https://")
        assert all(len(line) <= 76 for line in p.blurb)
        if p.paid_placement:
            assert p.sponsor  # a bought placement is always badged


def test_shipped_sponsored_step_names_a_valid_provider(shipped):
    if shipped.SPONSORED_STEP is None:
        assert shipped.sponsored_step() is None
        return
    provider = shipped.sponsored_step()
    assert provider is not None, f"SPONSORED_STEP={shipped.SPONSORED_STEP!r} would show nothing"
    assert provider.key == shipped.SPONSORED_STEP and provider.paid_placement


def test_sponsors_enabled_reads_the_environment(monkeypatch):
    from autotok.proxy_providers import sponsors_enabled

    assert sponsors_enabled()
    monkeypatch.setenv("AUTOTOK_NO_SPONSOR", "1")
    assert not sponsors_enabled()
    monkeypatch.setenv("AUTOTOK_NO_SPONSOR", "")
    monkeypatch.setenv("CI", "true")
    assert not sponsors_enabled()
