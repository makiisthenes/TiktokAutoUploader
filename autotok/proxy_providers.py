"""Proxy providers that ``autotok setup`` and the web app suggest.

The list starts empty, so setup only asks for the user's own proxy. To feature a
provider, add a :class:`ProxyProvider` to ``PROVIDERS``. ``autotok setup`` then
offers it to anyone without a proxy (opening its sign-up page), and the web
app's login page shows it next to the proxy field. Nothing else needs to change::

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

Sponsored setup screen
----------------------
One paid placement at a time can also get a short screen of its own inside the
proxy step of ``autotok setup``. Set ``paid_placement=True`` on that provider
(any bought placement must, so users are told), fill in ``blurb``, ``offer`` and
``promo_code``, and set ``SPONSORED_STEP`` to its ``key``. Exclusivity lives in
that one variable, so only one provider can ever hold the screen.

The screen is labelled as a paid placement, defaults to "No thanks", is shown at
most once per machine per sponsor key, never to an account that already has a
proxy, and makes no network request. Users turn it off with
``AUTOTOK_NO_SPONSOR=1``, ``autotok -q setup``, or the screen's own "Don't show"
option; ``CI`` being set also turns it off. Packagers can ship with
``SPONSORED_STEP = None``.

At end of term, remove or comment out the provider and set ``SPONSORED_STEP`` to
``None`` (or the next sponsor's key). No other file needs to change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ProxyProvider:
    key: str  # stable id used by the web API, e.g. "acme"
    name: str  # shown to users
    tagline: str  # one line on what they offer
    signup_url: str  # opened when someone picks this provider; put referral parameters here
    proxy_format: str = "host:port:user:pass"  # what the proxy copied from their dashboard looks like
    steps: tuple[str, ...] = ()  # how to get a proxy in their dashboard, one short line each
    sponsor: bool = False  # listed first and marked as a sponsor
    # Only used by the sponsored setup screen and the web app's badge:
    blurb: tuple[str, ...] = ()  # 1-3 short lines, each 76 characters or fewer
    offer: str = ""  # e.g. "10% off residential proxies"
    promo_code: str = ""  # e.g. "AUTOTOK10"
    paid_placement: bool = False  # money changed hands: the user is told so
    term_ends: str = ""  # ISO date the placement ends; a reminder for us, never shown

    def to_dict(self) -> dict:
        # term_ends is internal and deliberately left out.
        return {
            "key": self.key,
            "name": self.name,
            "tagline": self.tagline,
            "signup_url": signup_link(self),
            "proxy_format": self.proxy_format,
            "steps": list(self.steps),
            "sponsor": self.sponsor,
            "blurb": list(self.blurb),
            "offer": self.offer,
            "promo_code": self.promo_code,
            "paid_placement": self.paid_placement,
        }


# Byteful: six-month paid placement, 8 December 2026 to 8 June 2027, including the
# sponsored screen in `autotok setup` (SPONSORED_STEP below). At end of term, comment
# this entry out and set SPONSORED_STEP = None; no other file needs to change.
PROVIDERS: tuple[ProxyProvider, ...] = (
    ProxyProvider(
        key="byteful",
        name="Byteful",
        tagline="Ethical residential, mobile, ISP and datacenter proxies",
        signup_url=("https://byteful.com/?utm_source=autotok-cli&utm_medium=cli-sponsor"
                    "&utm_campaign=tiktokautouploader_github_sponsorship"),
        proxy_format="host:port:user:pass",
        steps=(
            "Create an account and add residential traffic.",
            "Create a sticky-session endpoint, same IP for 30 minutes or more.",
            "Copy it in host:port:user:pass format.",
        ),
        sponsor=True,
        paid_placement=True,
        blurb=(
            "Ethically sourced proxies, built in the UK.",
            "Also offers scraping and AI automation tools.",
        ),
        offer="10% off residential proxies",
        promo_code="TIKTOKUPLOAD10",
        term_ends="2027-06-08",
    ),
)

# Key of the one provider that gets the sponsored screen in `autotok setup`, or None.
SPONSORED_STEP: str | None = "byteful"


def proxy_providers() -> list[ProxyProvider]:
    """The providers to suggest, sponsors first."""
    return sorted(PROVIDERS, key=lambda p: not p.sponsor)


def signup_link(provider: ProxyProvider) -> str:
    """The URL shown and opened for a provider.

    Today this is the provider's own URL, verbatim. If a click-tracking redirect
    is ever added, change only this function; callers and the data stay as they are.
    """
    return provider.signup_url


def sponsors_enabled() -> bool:
    """False when the user, a packager or a CI run has turned sponsor screens off."""
    if (os.environ.get("CI") or "").strip():
        return False
    value = (os.environ.get("AUTOTOK_NO_SPONSOR") or "").strip().lower()
    return value in ("", "0", "false", "no")


def sponsored_step() -> ProxyProvider | None:
    """The one provider with a bought setup screen, or None.

    None for: no key set, a key that matches no provider, a provider that is not
    a paid placement, one with nothing to show or a non-https link, or sponsors
    turned off. Never raises.
    """
    # The rest of autotok is strict about errors (autotok/errors.py). This is
    # deliberately not: a typo in sponsor data must mean "no sponsor screen",
    # never a traceback in a new user's first command.
    try:
        if not sponsors_enabled() or not SPONSORED_STEP:
            return None
        for p in PROVIDERS:
            if p.key != SPONSORED_STEP:
                continue
            if not (p.paid_placement and p.name and p.signup_url and p.tagline):
                return None
            if not signup_link(p).lower().startswith("https://"):
                return None
            return p
    except Exception:
        return None
    return None
