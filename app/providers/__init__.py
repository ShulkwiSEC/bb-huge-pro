"""Provider/harness helpers for the autonomous worker.

`instructions` assembles the per-hunt system prompt from a program's field +
tech stack + backend + platform, mirroring oh-my-ctf's providers/instructions.py
but bug-bounty-native. Pure functions, no Flask/DB dependency, so they unit-test
standalone. See documentations/system/06-goals-and-prompts.md.
"""

from .instructions import (  # noqa: F401
    hunt_instructions,
    field_role,
    skill_names,
    report_reference,
    methodology_reference,
)
from .runtime import (  # noqa: F401
    build_run_options,
    preflight,
    describe_plan,
    sdk_available,
    api_key_present,
    device_auth_present,
    auth_available,
    make_portal_sink,
)
