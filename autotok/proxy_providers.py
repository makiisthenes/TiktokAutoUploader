"""Proxy providers that ``autotok setup`` and the web app suggest.

``SUGGESTED_PROXY_PROVIDER`` (below) is the one provider ``autotok setup``
recommends in its proxy step: a name and a link, nothing else. Picking it opens
the link in the user's browser. To change the sponsor, edit the name and the
link; to remove it, set it to ``None``. No other file needs to change.

``PROVIDERS`` is the list the web app's login page shows next to the proxy
field. It starts empty. To feature a provider there, add a :class:`ProxyProvider`::

    PROVIDERS = (
        ProxyProvider(
            key="acme",
            name="Acme Proxies",
            tagline="Residential proxies with sticky sessions, free trial",
            signup_url="https://acme.example/?ref=autotok",
            steps=("Create an account and add residential traffic.",
                   "Create a sticky-session endpoint (same IP for 30+ minutes).",
                   "Copy it in host:port:user:pass format."),
            sponsor=True,
        ),
    )
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class SuggestedProvider:
    name: str  # shown in the setup menu, e.g. "Byteful"
    url: str  # opened when the user picks it; must start with https://


SUGGESTED_PROXY_PROVIDER: SuggestedProvider | None = SuggestedProvider(
    name="Byteful",
    url="https://byteful.com/?utm_source=autotok-cli&utm_medium=cli-sponsor"
        "&utm_campaign=tiktokautouploader_github_sponsorship",
)


def suggested_provider() -> SuggestedProvider | None:
    """The recommended provider, or None if none is set or the entry is unusable.

    Never raises: a typo here must hide the option, not break `autotok setup`.
    """
    p = SUGGESTED_PROXY_PROVIDER
    if not isinstance(p, SuggestedProvider):
        return None
    if not (isinstance(p.name, str) and p.name.strip() and isinstance(p.url, str)):
        return None
    try:
        parts = urlsplit(p.url.strip())
        if parts.scheme.lower() != "https" or not parts.hostname:
            return None
    except ValueError:
        return None
    return p


@dataclass(frozen=True)
class ProxyProvider:
    key: str  # stable id used by the web API, e.g. "acme"
    name: str  # shown to users
    tagline: str  # one line on what they offer
    signup_url: str  # opened when someone picks this provider; put referral parameters here
    proxy_format: str = "host:port:user:pass"  # what the proxy copied from their dashboard looks like
    steps: tuple[str, ...] = ()  # how to get a proxy in their dashboard, one short line each
    sponsor: bool = False  # listed first and marked as a sponsor

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "tagline": self.tagline,
            "signup_url": self.signup_url,
            "proxy_format": self.proxy_format,
            "steps": list(self.steps),
            "sponsor": self.sponsor,
        }


PROVIDERS: tuple[ProxyProvider, ...] = ()


def proxy_providers() -> list[ProxyProvider]:
    """The providers to suggest, sponsors first."""
    return sorted(PROVIDERS, key=lambda p: not p.sponsor)

