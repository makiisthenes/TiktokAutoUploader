"""``autotok setup``: connect a TikTok account step by step.

Walks through what the README's Getting started section does by hand: the
browser, the account name, a proxy (from the recommended provider in
:mod:`autotok.proxy_providers`, pasted here, or written into the account file by
hand), a proxy test and the TikTok login.
"""
from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Callable, Protocol, Sequence, TypeVar

from .accounts import Account, AccountStore, validate_account_name
from .browsers import CloudProvider, get_provider
from .errors import AutotokError, ValidationError
from .proxy import Proxy, check_proxy
from .proxy_providers import SuggestedProvider, suggested_provider

T = TypeVar("T")
STEPS = 4
_BACK = object()  # the user left the proxy prompt empty: show the proxy menu again


class UI(Protocol):
    def say(self, text: str = "") -> None: ...
    def heading(self, text: str) -> None: ...
    def choose(self, question: str, options: Sequence[tuple[T, str]], default: T | None = None) -> T: ...
    def ask(self, question: str) -> str: ...


class TerminalUI:
    """Arrow-key menus and prompts in the terminal (prompt_toolkit)."""

    def say(self, text: str = "") -> None:
        print(text, flush=True)

    def heading(self, text: str) -> None:
        from prompt_toolkit import print_formatted_text
        from prompt_toolkit.formatted_text import FormattedText

        print_formatted_text(FormattedText([("bold", f"\n{text}")]))

    def choose(self, question, options, default=None):
        from prompt_toolkit.shortcuts import choice

        return choice(question, options=list(options), default=default)

    def ask(self, question: str) -> str:
        from prompt_toolkit import prompt

        try:
            return prompt(f"{question} ")
        except EOFError:  # Ctrl+D
            raise KeyboardInterrupt from None


def run_setup(store: AccountStore, ui: UI | None = None, *,
              open_url: Callable[[str], object] = webbrowser.open,
              on_live_url: Callable[[str], None] | None = None) -> int:
    ui = ui or TerminalUI()
    ui.heading("autotok setup")
    ui.say("Connect a TikTok account in four steps: browser, account name, proxy and login.")
    ui.say("Press Ctrl+C to stop at any time.")

    ui.heading(f"[1/{STEPS}] Browser")
    if not _browser_step(ui):
        return 1

    ui.heading(f"[2/{STEPS}] Account name")
    name, existing = _account_step(ui, store)

    ui.heading(f"[3/{STEPS}] Proxy")
    proxy = _proxy_step(ui, store, name, existing, open_url)

    ui.heading(f"[4/{STEPS}] Log in to TikTok")
    logged_in = _login_step(ui, store, name, proxy, existing, on_live_url)

    via = f" with proxy {proxy.masked()}" if proxy else " without a proxy"
    if logged_in:
        ui.heading("All set")
        ui.say(f"'{name}' is saved{via}. Next:")
        ui.say(f"  autotok accounts check {name}")
        ui.say(f'  autotok upload -u {name} -v clip.mp4 -t "My caption #fyp"')
    elif existing:
        ui.heading("Saved")
        ui.say(f"'{name}' now connects{via}.")
        if (proxy.url if proxy else None) != existing.proxy:
            ui.say("Its saved session was logged in from a different IP. Log in again through the new")
            ui.say("connection before uploading, so TikTok sees one IP for this account:")
        else:
            ui.say("Log in when you're ready:")
        ui.say(f"  autotok login -n {name} --force")
    elif store.exists(name):  # new account whose proxy was written into its file by hand
        ui.heading("Saved")
        ui.say(f"'{name}' is saved{via}. Log in when you're ready:")
        ui.say(f"  autotok login -n {name}")
    else:
        ui.heading("Not saved yet")
        ui.say("The account is saved when you log in. When you're ready, run:")
        ui.say(f"  autotok login -n {name}" + (" -p <your proxy>" if proxy else ""))
    return 0


def _browser_step(ui: UI) -> bool:
    provider = get_provider()
    if isinstance(provider, CloudProvider):
        ui.say(f"Using the {provider.label} cloud browser (AUTOTOK_BROWSER), so there's nothing to install.")
        return True
    if _chromium_installed():
        ui.say("Chromium is installed.")
        return True
    ui.say("autotok needs Chromium (about 300 MB) for the TikTok login and to sign uploads.")
    if not ui.choose("Download it now?", [(True, "Yes, download Chromium"), (False, "No, stop setup")]):
        ui.say("Run 'autotok install-browser', then 'autotok setup' again.")
        return False
    from .browsers import install_browser

    if install_browser() != 0:
        ui.say("The download failed. On a fresh Linux server, run 'autotok install-browser --with-deps' "
               "as root, then 'autotok setup' again.")
        return False
    return True


def _chromium_installed() -> bool:
    from . import settings
    from .browsers import sync_playwright

    if settings.browser_executable() or settings.browser_channel():
        return True  # the user points autotok at a browser of their own
    try:
        with sync_playwright() as pw:
            return Path(pw.chromium.executable_path).exists()
    except Exception:
        return False


def _account_step(ui: UI, store: AccountStore) -> tuple[str, Account | None]:
    ui.say("Pick a name to use this account by, e.g. 'my_account' (letters, digits, . _ -).")
    while True:
        name = ui.ask("Account name:").strip()
        try:
            validate_account_name(name)
        except ValidationError as exc:
            ui.say(f"  {exc}")
            continue
        if not store.exists(name):
            return name, None
        if ui.choose(f"'{name}' is already saved. Set it up again?",
                     [(True, "Yes, set it up again"), (False, "No, pick another name")]):
            return name, store.load(name)


def _proxy_step(ui: UI, store: AccountStore, name: str, existing: Account | None,
                open_url: Callable[[str], object]) -> Proxy | None:
    ui.say("A proxy gives this account its own IP address. Running several accounts? Use one")
    ui.say("residential proxy per account, with a sticky session (the same IP for hours).")
    current = existing.get_proxy() if existing else None
    suggested = suggested_provider()
    while True:
        options: list = []
        if current:
            options.append(("keep", f"Keep the current proxy ({current.masked()})"))
        if suggested:
            options.append(("recommended", f"Yes, use our recommended provider: {suggested.name} (sponsor)"))
        options.append(("own", "Yes, set up my own proxy here"))
        options.append(("manual", "Yes, I'll add it to the account file myself"))
        options.append(("none", "No proxy, connect directly"))
        picked = ui.choose("Would you like to use a proxy for this account?", options,
                           default="keep" if current else "own")
        if picked == "keep":
            return current
        if picked == "none":
            return None
        if picked == "recommended":
            _open_suggested(ui, suggested, open_url)
            proxy = _paste_proxy(ui)
        elif picked == "own":
            ui.say("Paste the proxy your provider gave you. Any of these formats works:")
            ui.say("  host:port:user:pass    http://user:pass@host:port    socks5://host:port")
            proxy = _paste_proxy(ui)
        else:
            proxy = _manual_proxy(ui, store, name)
        if proxy is not _BACK:
            return proxy


def _open_suggested(ui: UI, provider: SuggestedProvider, open_url: Callable[[str], object]) -> None:
    ui.say(f"Opening {provider.name} in your browser: {provider.url}")
    try:
        open_url(provider.url)
    except Exception:  # no desktop browser (servers, containers): the link is printed above
        pass
    ui.say("Sign up there and create a proxy (residential, sticky session), then paste it here.")


def _paste_proxy(ui: UI):
    """Ask for a proxy and test it. Returns a Proxy, or _BACK."""
    while True:
        raw = ui.ask("Proxy (Enter to go back):").strip()
        if not raw:
            return _BACK
        try:
            proxy = _usable(Proxy.parse(raw))
        except ValidationError as exc:
            ui.say(f"  {exc}")
            continue
        result = _test_proxy(ui, proxy, retry="Paste a different proxy")
        if result is not None:
            return result


def _manual_proxy(ui: UI, store: AccountStore, name: str):
    """Point the user at the account file, wait while they edit it, then read and test the proxy.

    Returns a Proxy, or _BACK. A file created here for a new account is removed again if
    the user goes back or stops setup, so nothing half-made is left behind.
    """
    created = not store.exists(name)
    if created:
        store.save(Account(name=name))
    path = store.path_for(name)
    ui.say("The proxy is saved in this account's file. Open it in any text editor:")
    ui.say(f"  {path}")
    ui.say('Set the "proxy" line to your proxy and save the file, for example:')
    ui.say('  "proxy": "http://user:pass@host:port",')
    try:
        while True:
            if not ui.choose("Saved the file?", [(True, "Yes, read the proxy from the file"),
                                                 (False, "Go back")]):
                if created:
                    store.delete(name)
                return _BACK
            try:
                proxy = store.load(name).get_proxy()
                if proxy is None:
                    ui.say('  The file has no proxy yet: "proxy" is still null.')
                    continue
                proxy = _usable(proxy)
            except (AutotokError, ValueError, OSError) as exc:
                ui.say(f"  Couldn't read the proxy from {path}: {exc}")
                continue
            result = _test_proxy(ui, proxy, retry="Edit the file again")
            if result is _BACK and created:
                store.delete(name)
            if result is not None:
                return result
    except BaseException:  # Ctrl+C: don't leave an empty account behind
        if created:
            _remove_unfinished(store, name)
        raise


def _remove_unfinished(store: AccountStore, name: str) -> None:
    """Delete an account file this wizard made, unless it somehow holds a session. Never raises."""
    try:
        if store.load(name).has_session:
            return
    except Exception:  # unreadable (e.g. half-edited JSON): ours, and useless, so remove it
        pass
    try:
        store.delete(name)
    except OSError:
        pass


def _usable(proxy: Proxy) -> Proxy:
    """Raise ValidationError if the login browser can't use this proxy."""
    if not isinstance(get_provider(), CloudProvider):
        proxy.for_playwright()
    return proxy


def _test_proxy(ui: UI, proxy: Proxy, *, retry: str):
    """Test the proxy. Returns the Proxy to use, _BACK, or None to try another."""
    ui.say(f"Testing {proxy.masked()}...")
    try:
        ip = check_proxy(proxy)
    except AutotokError as exc:
        ui.say(f"  {exc}")
        action = ui.choose("The proxy didn't work. What now?", [
            ("retry", retry),
            ("use", "Use it anyway"),
            ("back", "Go back"),
        ])
        if action == "use":
            return proxy
        if action == "back":
            return _BACK
        return None
    ui.say(f"  It works. TikTok will see IP {ip}.")
    return proxy


def _login_step(ui: UI, store: AccountStore, name: str, proxy: Proxy | None,
                existing: Account | None, on_live_url: Callable[[str], None] | None) -> bool:
    provider = get_provider()
    cloud = isinstance(provider, CloudProvider)
    where = f"a {provider.label} cloud browser (you'll get a link)" if cloud else "a browser window"
    if not ui.choose("Log in to TikTok now?", [(True, f"Yes, open {where}"), (False, "Later")]):
        if existing:
            store.set_proxy(name, proxy)
        return False
    ui.say("Log in to TikTok there; the QR code with the TikTok app on your phone is quickest.")
    if not cloud:
        ui.say("The window closes by itself once you're in.")
    from .auth import login_interactive

    login_interactive(name, proxy=proxy, store=store, on_live_url=on_live_url)
    return True
