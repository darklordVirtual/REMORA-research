"""The approval policy of the deployment a test stands up.

REMORA's shipped risk profiles reserve approval of high and critical items
for ``domain_expert`` and ``senior_authority``. Most route tests authenticate
one generic reviewer and exercise something else. They used to switch the
role rule off; that left approvals on record whose own requirement excluded
the approver. A test that is not about roles now says instead what its
deployment's policy is: this role approves, at every tier. The rule itself
runs, in the route and in the queue.
"""
from __future__ import annotations

import copy
from typing import Any


def reviewer_approves(monkeypatch: Any, role: str = "reviewer") -> None:
    """Name ``role`` as the approval role of every profile that names one.

    ``role`` is one role or several separated by commas. Each is also listed
    among the tenants' reviewer roles, which the rule checks first.
    """
    import servers.api as api_mod

    config = copy.deepcopy(api_mod._RISK_PROFILE_CONFIG)
    for profile in (config.get("profiles") or {}).values():
        action = profile.get("action") if isinstance(profile, dict) else None
        if isinstance(action, dict) and action.get("approval_role"):
            action["approval_role"] = role
    defaults = (config.get("access_defaults") or {}).get("tenant_defaults")
    if isinstance(defaults, dict) and isinstance(defaults.get("reviewer_roles"), list):
        named = [r.strip() for r in role.split(",") if r.strip()]
        defaults["reviewer_roles"] = sorted({*defaults["reviewer_roles"], *named})
    monkeypatch.setattr(api_mod, "_RISK_PROFILE_CONFIG", config)


def shipped_policy(monkeypatch: Any) -> None:
    """Put back the risk profiles REMORA ships, for a test that is about the role rule."""
    import servers.api as api_mod

    monkeypatch.setattr(api_mod, "_RISK_PROFILE_CONFIG", api_mod._load_risk_profile_config())
