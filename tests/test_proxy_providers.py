from autotok import proxy_providers
from conftest import SHIPPED_SUGGESTED_PROVIDER


def test_the_shipped_recommended_provider_is_usable(monkeypatch):
    """Whatever SUGGESTED_PROXY_PROVIDER is set to in the code must show up in `autotok setup`."""
    monkeypatch.setattr(proxy_providers, "SUGGESTED_PROXY_PROVIDER", SHIPPED_SUGGESTED_PROVIDER)
    if SHIPPED_SUGGESTED_PROVIDER is None:
        assert proxy_providers.suggested_provider() is None
    else:
        assert proxy_providers.suggested_provider() == SHIPPED_SUGGESTED_PROVIDER
