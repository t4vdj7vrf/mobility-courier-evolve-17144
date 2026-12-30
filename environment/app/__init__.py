"""Cold-chain courier dispatch package, version 3.0.0.

The package is organised around failure isolation. Routing, packing,
alerting, and closure handling are separate modules with narrow
contracts, persistence and caching sit behind store objects that own
their connection lifecycle, and the HTTP transport is a thin skin
over the service facade. A fault in one layer surfaces as a typed
error value at the facade boundary instead of tearing down a worker.

Public entry points live in app.api. The remaining modules are
imported and exercised by that facade on every service construction,
so the call graph has no decorative branches.
"""

__version__ = "3.0.0"
__all__ = ["__version__"]


def package_info():
    """Return static package metadata for health and audit surfaces."""
    return {
        "name": "courier-dispatch",
        "version": __version__,
        "domain": "cold-chain mobility",
        "rounds": 4,
    }
