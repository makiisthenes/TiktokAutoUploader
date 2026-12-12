"""Small bits of local state that are neither accounts nor settings.

One JSON file at ``$AUTOTOK_HOME/state.json``, 0600, written atomically. Nothing
in here is required: every read falls back to a default and every write is
best-effort, so a read-only or full disk cannot break a command.

Keys:

``sponsor_seen``
    ``{provider key: ISO time}``: sponsored setup screens already shown on this
    machine. Keyed by provider, so a new sponsor is shown once of its own.
``sponsors``
    ``false`` once the user picked "Don't show sponsor screens again".
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import settings


def state_path() -> Path:
    return settings.home() / "state.json"


def read_state() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def update_state(**values) -> bool:
    """Merge ``values`` into the state file. Returns False, without raising, if it can't write."""
    data = read_state()
    data.update(values)
    path = state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError:
        return False  # worst case the sponsor screen shows again next run
    return True


def seen_sponsor(key: str) -> bool:
    seen = read_state().get("sponsor_seen")
    return isinstance(seen, dict) and key in seen


def mark_sponsor_seen(key: str) -> bool:
    seen = read_state().get("sponsor_seen")
    seen = dict(seen) if isinstance(seen, dict) else {}
    seen[key] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return update_state(sponsor_seen=seen)


def sponsors_disabled_locally() -> bool:
    return read_state().get("sponsors") is False


def disable_sponsors_locally() -> bool:
    return update_state(sponsors=False)
