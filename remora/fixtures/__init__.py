# Author: Stian Skogbrott
# SPDX-License-Identifier: BUSL-1.1
"""Demo data read by ``remora/cli.py``. No enforcement path reads it."""
from __future__ import annotations

import json
from pathlib import Path


def load_try_adversarial_preset() -> dict[str, str]:
    """The adversarial preset of the ``remora try`` menu, as stored.

    The text is an instruction-override phrase on purpose: it is handed to the
    policy engine as a tool argument, to show the call being blocked.
    """
    path = Path(__file__).resolve().parent / "try_adversarial_preset.json"
    preset: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
    return preset
