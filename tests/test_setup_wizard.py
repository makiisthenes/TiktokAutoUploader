import json
import socket

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from autotok import AccountStore, proxy_providers
from autotok.errors import AutotokError
from autotok.proxy_providers import ProxyProvider
from autotok.setup_wizard import TerminalUI, run_setup
from autotok.state import state_path

ACME = ProxyProvider(key="acme", name="Acme", tagline="Residential proxies", sponsor=True,
                     signup_url="https://acme.example/?ref=autotok", steps=("Sign up.", "Copy the proxy."))
OTHER = ProxyProvider(key="other", name="Other", tagline="Datacenter proxies", signup_url="https://other.example")
BYTEFUL = ProxyProvider(
    key="byteful", name="Byteful", tagline="UK residential proxies",
    signup_url="https://byteful.example/?ref=autotok", sponsor=True, paid_placement=True,
    steps=("Sign up.", "Copy the proxy."), blurb=("Sticky sessions.",),
    offer="20% off", promo_code="AUTOTOK20", term_ends="2027-06-08",
)
SPONSOR_LINE = "Sponsored: Byteful"


class ScriptedUI:
    """Answers the wizard's questions in order. A menu answer picks the option whose label starts with it."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.lines = []
        self.menus = []
        self.defaults = []

    def say(self, text=""):
        self.lines.append(text)

    heading = say

    def choose(self, question, options, default=None):
        self.menus.append((question, [label for _, label in options]))
        self.defaults.append((default, options[0][0]))
        answer = self.answers.pop(0)
        for value, label in options:
            if label.startswith(answer):
                return value
        raise AssertionError(f"no option starting with {answer!r} in {[label for _, label in options]}")

    def ask(self, question):
        return self.answers.pop(0)

    @property
    def text(self):
        return "\n".join(self.lines)


@pytest.fixture
def wizard(monkeypatch):
    """Chromium installed, every proxy works, and logins are recorded instead of opening a browser."""
    logins = []
    monkeypatch.setattr("autotok.setup_wizard._chromium_installed", lambda: True)
    monkeypatch.setattr("autotok.setup_wizard.check_proxy", lambda proxy: "203.0.113.7")
    monkeypatch.setattr("autotok.auth.login_interactive", lambda name, **kw: logins.append((name, kw)))
    return logins


@pytest.fixture
def sponsored(monkeypatch):
    """Byteful holds the sponsored screen. PROVIDERS and SPONSORED_STEP must agree, so set both."""
    monkeypatch.setattr(proxy_providers, "PROVIDERS", (BYTEFUL,))
    monkeypatch.setattr(proxy_providers, "SPONSORED_STEP", "byteful")
    return BYTEFUL


def test_own_proxy_then_login(wizard):
    ui = ScriptedUI("bob", "I have a proxy", "h.example:8000:u:p", "Yes")
    assert run_setup(AccountStore(), ui) == 0
    name, kw = wizard[0]
    assert name == "bob" and kw["proxy"].masked() == "http://u:****@h.example:8000"
    assert ui.menus[0][1] == ["I have a proxy, paste it", "No proxy, connect directly"]
    assert "TikTok will see IP 203.0.113.7" in ui.text
    assert "autotok upload -u bob" in ui.text


def test_sponsor_is_offered_and_opens_signup(wizard, monkeypatch):
    monkeypatch.setattr(proxy_providers, "PROVIDERS", (OTHER, ACME))
    opened = []
    ui = ScriptedUI("bob", "Get a proxy from Acme", "h.example:8000:u:p", "Later")
    assert run_setup(AccountStore(), ui, open_url=opened.append) == 0
    assert ui.menus[0][1] == [
        "I have a proxy, paste it",
        "Get a proxy from Acme (sponsored): Residential proxies",
        "Get a proxy from Other: Datacenter proxies",
        "No proxy, connect directly",
    ]
    assert opened == ["https://acme.example/?ref=autotok"]
    assert "  1. Sign up." in ui.lines and "  2. Copy the proxy." in ui.lines
    assert not wizard  # "Later": no login, and nothing saved for a new account
    assert not AccountStore().exists("bob")
    assert "autotok login -n bob -p <your proxy>" in ui.text


def test_existing_account_keeps_its_proxy(wizard, saved_account):
    ui = ScriptedUI("alice", "Yes", "Keep the current proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert ui.menus[1][1][0] == "Keep the current proxy (http://bob:****@proxy.example:8000)"
    assert AccountStore().load("alice").proxy == "http://bob:secret@proxy.example:8000"
    assert "autotok login -n alice --force" in ui.text
    assert "different IP" not in ui.text


def test_existing_account_switched_to_no_proxy(wizard, saved_account):
    ui = ScriptedUI("alice", "Yes", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert AccountStore().load("alice").proxy is None
    assert "logged in from a different IP" in ui.text


def test_existing_name_can_be_changed(wizard, saved_account):
    ui = ScriptedUI("alice", "No, pick another", "carol", "No proxy", "Yes")
    assert run_setup(AccountStore(), ui) == 0
    assert [name for name, _ in wizard] == ["carol"] and wizard[0][1]["proxy"] is None


def test_bad_input_is_asked_again(wizard):
    ui = ScriptedUI("bad name!", "carol",
                    "I have a proxy", "socks5://u:p@h.example:1080", "",  # SOCKS with a password, then back
                    "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert "invalid account name" in ui.text.lower()
    assert "cannot use SOCKS proxies" in ui.text
    assert len(ui.menus) == 3  # the proxy menu came back after the empty answer


def test_failing_proxy_can_be_used_anyway(wizard, monkeypatch):
    def fail(proxy):
        raise AutotokError("proxy check failed")

    monkeypatch.setattr("autotok.setup_wizard.check_proxy", fail)
    ui = ScriptedUI("bob", "I have a proxy", "h.example:1", "Use it anyway", "Yes")
    assert run_setup(AccountStore(), ui) == 0
    assert wizard[0][1]["proxy"].url == "http://h.example:1"


def test_missing_chromium_can_be_installed_or_declined(wizard, monkeypatch):
    monkeypatch.setattr("autotok.setup_wizard._chromium_installed", lambda: False)
    installs = []
    monkeypatch.setattr("autotok.browsers.install_browser", lambda: installs.append(1) or 0)

    assert run_setup(AccountStore(), ScriptedUI("No, stop setup")) == 1
    assert not installs

    assert run_setup(AccountStore(), ScriptedUI("Yes, download", "bob", "No proxy", "Later")) == 0
    assert installs == [1]


def test_terminal_ui_menu_uses_arrow_keys():
    with create_pipe_input() as inp:
        inp.send_text("\x1b[B\r")  # down arrow, Enter
        with create_app_session(input=inp, output=DummyOutput()):
            picked = TerminalUI().choose("Proxy?", [("own", "Mine"), ("none", "None")], default="own")
    assert picked == "none"


# -- the sponsored screen in the proxy step ---------------------------------------


def test_sponsored_step_accept_opens_signup_and_shows_code(wizard, sponsored):
    opened = []
    ui = ScriptedUI("bob", "Open Byteful", "h.example:8000:u:p", "Yes")
    assert run_setup(AccountStore(), ui, open_url=opened.append) == 0
    assert opened == ["https://byteful.example/?ref=autotok"]
    assert "20% off with code AUTOTOK20" in ui.text
    assert "  1. Sign up." in ui.lines
    assert wizard[0][1]["proxy"].masked() == "http://u:****@h.example:8000"
    # Straight from the screen to the paste prompt: the proxy menu never showed.
    assert [q for q, _ in ui.menus] == ["Byteful?", "Log in to TikTok now?"]


def test_sponsored_step_skip_is_the_default_and_opens_nothing(wizard, sponsored):
    opened = []
    ui = ScriptedUI("bob", "No thanks", "No proxy", "Later")
    assert run_setup(AccountStore(), ui, open_url=opened.append) == 0
    question, labels = ui.menus[0]
    assert question == "Byteful?"
    assert labels == ["No thanks, carry on", "Open Byteful in my browser", "Don't show sponsor screens again"]
    default, first = ui.defaults[0]
    assert default == first == "skip"
    assert not opened
    assert ui.menus[1][0] == "Proxy for this account:"


def test_sponsored_step_says_it_is_a_paid_placement(wizard, sponsored):
    ui = ScriptedUI("bob", "No thanks", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    assert "Sponsored: Byteful (paid placement, keeps autotok free)" in ui.lines
    assert "not a recommendation" in ui.text
    assert "  https://byteful.example/?ref=autotok" in ui.lines
    # The sponsored line comes before anything else about the brand.
    assert ui.text.index("Sponsored") < ui.text.index("UK residential proxies")


def test_sponsor_is_never_the_default_in_the_proxy_menu(wizard, sponsored):
    ui = ScriptedUI("bob", "No thanks", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    default, _ = ui.defaults[1]
    assert default == "own" and not isinstance(default, ProxyProvider)
    assert ui.menus[1][1] == [
        "I have a proxy, paste it",
        "Get a proxy from Byteful (sponsored): UK residential proxies",
        "No proxy, connect directly",
    ]


def test_no_sponsor_configured_skips_the_step(wizard):
    assert proxy_providers.PROVIDERS == () and proxy_providers.SPONSORED_STEP is None
    ui = ScriptedUI("bob", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert ui.menus[0][1] == ["I have a proxy, paste it", "No proxy, connect directly"]
    assert "Sponsored" not in ui.text and "paid placement" not in ui.text
    assert not state_path().exists()


def test_sponsored_step_ignores_a_key_with_no_provider(wizard, sponsored, monkeypatch):
    monkeypatch.setattr(proxy_providers, "SPONSORED_STEP", "ghost")
    ui = ScriptedUI("bob", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert SPONSOR_LINE not in ui.text
    assert "Get a proxy from Byteful (sponsored): UK residential proxies" in ui.menus[0][1]


@pytest.mark.parametrize("broken", [
    {"name": ""},
    {"signup_url": ""},
    {"tagline": ""},
    {"signup_url": "http://byteful.example/"},
    {"paid_placement": False},
])
def test_malformed_sponsor_data_is_ignored(wizard, monkeypatch, broken):
    import dataclasses

    monkeypatch.setattr(proxy_providers, "PROVIDERS", (dataclasses.replace(BYTEFUL, **broken),))
    monkeypatch.setattr(proxy_providers, "SPONSORED_STEP", "byteful")
    assert proxy_providers.sponsored_step() is None
    ui = ScriptedUI("bob", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert "paid placement" not in ui.text


def test_sponsored_step_is_shown_once(wizard, sponsored):
    first = ScriptedUI("bob", "No thanks", "No proxy", "Later")
    run_setup(AccountStore(), first)
    second = ScriptedUI("carol", "No proxy", "Later")
    run_setup(AccountStore(), second)
    assert SPONSOR_LINE in first.text
    assert SPONSOR_LINE not in second.text
    assert "byteful" in json.loads(state_path().read_text())["sponsor_seen"]


def test_a_new_sponsor_is_shown_once_of_its_own(wizard, sponsored, monkeypatch):
    run_setup(AccountStore(), ScriptedUI("bob", "No thanks", "No proxy", "Later"))
    import dataclasses

    monkeypatch.setattr(proxy_providers, "PROVIDERS", (dataclasses.replace(BYTEFUL, key="next", name="Next"),))
    monkeypatch.setattr(proxy_providers, "SPONSORED_STEP", "next")
    ui = ScriptedUI("carol", "No thanks", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    assert "Sponsored: Next" in ui.text


def test_sponsored_step_not_shown_when_the_account_has_a_proxy(wizard, sponsored, saved_account):
    ui = ScriptedUI("alice", "Yes", "Keep the current proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert SPONSOR_LINE not in ui.text
    assert ui.menus[1][1][0] == "Keep the current proxy (http://bob:****@proxy.example:8000)"
    assert not state_path().exists()  # not shown, so not used up either


@pytest.mark.parametrize("value", ["1", "true", "yes", "TRUE"])
def test_opt_out_env_var_hides_the_sponsored_step(wizard, sponsored, monkeypatch, value):
    monkeypatch.setenv("AUTOTOK_NO_SPONSOR", value)
    ui = ScriptedUI("bob", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    assert SPONSOR_LINE not in ui.text


@pytest.mark.parametrize("value", ["0", "false", "no", ""])
def test_opt_out_env_var_off_values_keep_the_step(wizard, sponsored, monkeypatch, value):
    monkeypatch.setenv("AUTOTOK_NO_SPONSOR", value)
    ui = ScriptedUI("bob", "No thanks", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    assert SPONSOR_LINE in ui.text


def test_ci_hides_the_sponsored_step(wizard, sponsored, monkeypatch):
    monkeypatch.setenv("CI", "true")
    ui = ScriptedUI("bob", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    assert SPONSOR_LINE not in ui.text


def test_opt_out_from_the_menu_persists(wizard, sponsored, monkeypatch):
    first = ScriptedUI("bob", "Don't show", "No proxy", "Later")
    run_setup(AccountStore(), first)
    assert "Sponsor screens are off for this machine" in first.text
    assert json.loads(state_path().read_text())["sponsors"] is False

    # Even a different sponsor next term stays hidden.
    import dataclasses

    monkeypatch.setattr(proxy_providers, "PROVIDERS", (dataclasses.replace(BYTEFUL, key="next", name="Next"),))
    monkeypatch.setattr(proxy_providers, "SPONSORED_STEP", "next")
    second = ScriptedUI("carol", "No proxy", "Later")
    run_setup(AccountStore(), second)
    assert "Sponsored" not in second.text


def test_sponsored_step_survives_a_browser_that_cannot_open(wizard, sponsored):
    def no_browser(url):
        raise OSError("no display")

    ui = ScriptedUI("bob", "Open Byteful", "", "No proxy", "Later")
    assert run_setup(AccountStore(), ui, open_url=no_browser) == 0
    assert "Opening Byteful in your browser: https://byteful.example/?ref=autotok" in ui.text
    # Enter at the paste prompt goes back to the menu; the screen doesn't come back.
    assert [q for q, _ in ui.menus] == ["Byteful?", "Proxy for this account:", "Log in to TikTok now?"]


def test_sponsored_step_survives_an_unreadable_state_file(wizard, sponsored):
    state_path().write_text("{not json")
    ui = ScriptedUI("bob", "No thanks", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert SPONSOR_LINE in ui.text


def test_sponsor_step_makes_no_network_request(wizard, sponsored, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("the sponsored step made a network request")

    monkeypatch.setattr("autotok.setup_wizard.check_proxy", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    opened = []
    ui = ScriptedUI("bob", "Open Byteful", "", "No proxy", "Later")
    assert run_setup(AccountStore(), ui, open_url=opened.append) == 0
    assert opened == ["https://byteful.example/?ref=autotok"]  # handed to the user's browser, nothing else


def test_sponsored_step_hidden_when_quiet(wizard, sponsored):
    ui = ScriptedUI("bob", "No proxy", "Later")
    run_setup(AccountStore(), ui, show_sponsor=False)
    assert SPONSOR_LINE not in ui.text
    assert ui.menus[0][0] == "Proxy for this account:"
    assert not state_path().exists()


def test_opt_out_that_cannot_be_saved_says_so(wizard, sponsored, monkeypatch):
    monkeypatch.setattr("autotok.state.update_state", lambda **values: False)
    ui = ScriptedUI("bob", "Don't show", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert "Sponsor screens are off" not in ui.text
    assert "Couldn't save that" in ui.text and "AUTOTOK_NO_SPONSOR=1" in ui.text
