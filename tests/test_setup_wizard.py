import json

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from autotok import AccountStore, proxy_providers
from autotok.errors import AutotokError
from autotok.proxy_providers import SuggestedProvider
from autotok.setup_wizard import TerminalUI, run_setup

ACME = SuggestedProvider(name="Acme", url="https://acme.example/?ref=autotok")
QUESTION = "Would you like to use a proxy for this account?"
MENU = [
    "Yes, set up my own proxy here",
    "Yes, I'll add it to the account file myself",
    "No proxy, connect directly",
]


class ScriptedUI:
    """Answers the wizard's questions in order. A menu answer picks the option whose label starts with it.

    An answer can also be a function: it is called first (to act while the wizard waits, like
    editing a file) and its return value is the answer.
    """

    def __init__(self, *answers):
        self.answers = list(answers)
        self.lines = []
        self.menus = []
        self.defaults = []

    def _next(self):
        answer = self.answers.pop(0)
        return answer() if callable(answer) else answer

    def say(self, text=""):
        self.lines.append(text)

    heading = say

    def choose(self, question, options, default=None):
        self.menus.append((question, [label for _, label in options]))
        self.defaults.append(default)
        answer = self._next()
        for value, label in options:
            if label.startswith(answer):
                return value
        raise AssertionError(f"no option starting with {answer!r} in {[label for _, label in options]}")

    def ask(self, question):
        return self._next()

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
def recommended(monkeypatch):
    monkeypatch.setattr(proxy_providers, "SUGGESTED_PROXY_PROVIDER", ACME)
    return ACME


def write_proxy(name, proxy):
    """Edit the account file by hand, as the user would in a text editor."""
    def edit():
        path = AccountStore().path_for(name)
        data = json.loads(path.read_text())
        data["proxy"] = proxy
        path.write_text(json.dumps(data))
        return "Yes, read the proxy"
    return edit


def test_own_proxy_then_login(wizard):
    ui = ScriptedUI("bob", "Yes, set up my own", "h.example:8000:u:p", "Yes")
    assert run_setup(AccountStore(), ui) == 0
    name, kw = wizard[0]
    assert name == "bob" and kw["proxy"].masked() == "http://u:****@h.example:8000"
    assert ui.menus[0] == (QUESTION, MENU)
    assert ui.defaults[0] == "own"
    assert "TikTok will see IP 203.0.113.7" in ui.text
    assert "autotok upload -u bob" in ui.text


def test_recommended_provider_is_offered_first_and_opens_its_link(wizard, recommended):
    opened = []
    ui = ScriptedUI("bob", "Yes, use our recommended", "h.example:8000:u:p", "Later")
    assert run_setup(AccountStore(), ui, open_url=opened.append) == 0
    assert ui.menus[0][1] == ["Yes, use our recommended provider: Acme (sponsor)"] + MENU
    assert opened == ["https://acme.example/?ref=autotok"]
    assert "Opening Acme in your browser: https://acme.example/?ref=autotok" in ui.text
    assert not wizard  # "Later": no login, and nothing saved for a new account
    assert not AccountStore().exists("bob")
    assert "autotok login -n bob -p <your proxy>" in ui.text


def test_recommended_provider_is_never_the_default(wizard, recommended):
    ui = ScriptedUI("bob", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    assert ui.defaults[0] == "own"


def test_recommended_provider_then_back_shows_the_menu_again(wizard, recommended):
    opened = []
    ui = ScriptedUI("bob", "Yes, use our recommended", "", "No proxy", "Later")
    assert run_setup(AccountStore(), ui, open_url=opened.append) == 0
    assert [q for q, _ in ui.menus] == [QUESTION, QUESTION, "Log in to TikTok now?"]


def test_recommended_provider_survives_a_browser_that_cannot_open(wizard, recommended):
    def no_browser(url):
        raise OSError("no display")

    ui = ScriptedUI("bob", "Yes, use our recommended", "h.example:8000:u:p", "Later")
    assert run_setup(AccountStore(), ui, open_url=no_browser) == 0
    assert "https://acme.example/?ref=autotok" in ui.text  # the link is printed to copy instead


def test_no_recommended_provider_when_none_is_set(wizard):
    assert proxy_providers.SUGGESTED_PROXY_PROVIDER is None
    ui = ScriptedUI("bob", "No proxy", "Later")
    run_setup(AccountStore(), ui)
    assert ui.menus[0][1] == MENU


@pytest.mark.parametrize("broken", [
    SuggestedProvider(name="", url="https://acme.example"),
    SuggestedProvider(name="Acme", url=""),
    SuggestedProvider(name="Acme", url="http://acme.example"),
    SuggestedProvider(name="Acme", url="https://"),
    SuggestedProvider(name="Acme", url="https://[::1"),
    "Acme",
])
def test_a_broken_recommended_provider_is_hidden(wizard, monkeypatch, broken):
    monkeypatch.setattr(proxy_providers, "SUGGESTED_PROXY_PROVIDER", broken)
    assert proxy_providers.suggested_provider() is None
    ui = ScriptedUI("bob", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert ui.menus[0][1] == MENU


def test_manual_proxy_is_read_from_the_account_file(wizard):
    ui = ScriptedUI("bob", "Yes, I'll add it", write_proxy("bob", "h.example:8000:u:p"), "Yes")
    assert run_setup(AccountStore(), ui) == 0
    path = str(AccountStore().path_for("bob"))
    assert f"  {path}" in ui.lines
    assert "TikTok will see IP 203.0.113.7" in ui.text
    assert wizard[0][1]["proxy"].masked() == "http://u:****@h.example:8000"  # logged in through it


def test_manual_proxy_waits_until_the_file_has_one(wizard):
    ui = ScriptedUI("bob", "Yes, I'll add it", "Yes, read the proxy",  # saved without editing
                    write_proxy("bob", "not a proxy"),  # then a typo
                    write_proxy("bob", "h.example:8000:u:p"), "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert '"proxy" is still null' in ui.text
    assert "Couldn't read the proxy" in ui.text
    # Not logged in, but the account file holds the proxy, so the next step is a plain login.
    assert AccountStore().load("bob").proxy == "http://u:p@h.example:8000"
    assert "'bob' is saved with proxy http://u:****@h.example:8000" in ui.text
    assert "  autotok login -n bob" in ui.lines


def test_manual_proxy_back_removes_the_file_it_made(wizard):
    ui = ScriptedUI("bob", "Yes, I'll add it", "Go back", "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert not AccountStore().exists("bob")
    assert len(ui.menus) == 4  # proxy menu, "Saved the file?", proxy menu again, login


def test_manual_proxy_ctrl_c_removes_the_file_it_made(wizard):
    def stop():
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_setup(AccountStore(), ScriptedUI("bob", "Yes, I'll add it", stop))
    assert not AccountStore().exists("bob")


def test_manual_proxy_ctrl_c_after_a_broken_edit_still_cancels_cleanly(wizard):
    def break_file():
        AccountStore().path_for("bob").write_text("{")
        return "Yes, read the proxy"

    def stop():
        raise KeyboardInterrupt

    ui = ScriptedUI("bob", "Yes, I'll add it", break_file, stop)
    with pytest.raises(KeyboardInterrupt):
        run_setup(AccountStore(), ui)
    assert "Couldn't read the proxy" in ui.text
    assert not AccountStore().path_for("bob").exists()


def test_manual_proxy_on_an_existing_account_edits_its_file(wizard, saved_account):
    ui = ScriptedUI("alice", "Yes", "Yes, I'll add it", write_proxy("alice", "h.example:9:u:p"), "Later")
    assert run_setup(AccountStore(), ui) == 0
    acct = AccountStore().load("alice")
    assert acct.proxy == "http://u:p@h.example:9" and acct.session_id == "sess-123"
    assert "logged in from a different IP" in ui.text


def test_manual_proxy_that_fails_the_test_can_be_edited_again(wizard, monkeypatch):
    results = iter([AutotokError("proxy check failed"), "203.0.113.9"])

    def check(proxy):
        r = next(results)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr("autotok.setup_wizard.check_proxy", check)
    ui = ScriptedUI("bob", "Yes, I'll add it", write_proxy("bob", "h.example:1"),
                    "Edit the file again", write_proxy("bob", "h.example:2"), "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert AccountStore().load("bob").proxy == "http://h.example:2"
    assert "TikTok will see IP 203.0.113.9" in ui.text


def test_existing_account_keeps_its_proxy(wizard, saved_account):
    ui = ScriptedUI("alice", "Yes", "Keep the current proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert ui.menus[1][1][0] == "Keep the current proxy (http://bob:****@proxy.example:8000)"
    assert ui.defaults[1] == "keep"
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
                    "Yes, set up my own", "socks5://u:p@h.example:1080", "",  # SOCKS with a password, then back
                    "No proxy", "Later")
    assert run_setup(AccountStore(), ui) == 0
    assert "invalid account name" in ui.text.lower()
    assert "cannot use SOCKS proxies" in ui.text
    assert len(ui.menus) == 3  # the proxy menu came back after the empty answer


def test_failing_proxy_can_be_used_anyway(wizard, monkeypatch):
    def fail(proxy):
        raise AutotokError("proxy check failed")

    monkeypatch.setattr("autotok.setup_wizard.check_proxy", fail)
    ui = ScriptedUI("bob", "Yes, set up my own", "h.example:1", "Use it anyway", "Yes")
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
