from __future__ import annotations

import os

OPT_IN = "ISG_RUN_LIVE_TESTS"


def live_skip_reason(*required_env: str) -> str:
    """Live network tests must be opted into explicitly, not triggered by a stray token."""
    if os.getenv(OPT_IN) != "1":
        return f"live network tests are opt-in; set {OPT_IN}=1 to run them"
    missing = [name for name in required_env if not os.getenv(name)]
    if missing:
        return f"missing credentials: {', '.join(missing)}"
    return ""
