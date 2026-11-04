"""Quality summary rendering (REQ-FR-007, E-2) — minimal stub for now.

The real renderer arrives in a later step; this stub exists only so the render
safety invariant (REQ-INV-004) holds: it returns a string and never raises.
"""


def render_quality_summary(state=None) -> str:
    """Render the quality summary block; empty until the renderer is implemented (REQ-INV-004)."""
    return ""
