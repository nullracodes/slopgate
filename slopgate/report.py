"""Back-compat shim: the renderers now live in slopgate.core.report."""
from .core.finding import exit_code            # noqa: F401
from .core.report import render_table, to_json, to_sarif   # noqa: F401
