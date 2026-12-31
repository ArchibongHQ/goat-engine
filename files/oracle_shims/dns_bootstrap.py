"""Named plumbing shim for the absent Oracle dns_bootstrap import.

Deviation table entry, 31 December 2026: imported Oracle files
tools/scrape_fixtures.py and tools/fetch_sportybet_api.py import a
top level dns_bootstrap module, with ensure and chromium_args,
that was never imported into files/oracle_imported/tools and is
absent from the synced run folder, so google_ai_mode --offline
died on ModuleNotFoundError before any query ran. The verbatim
Oracle copy of that same module already lives in this repository
at files/oracle_xg/dns_bootstrap.py and rides the gate manifest.
This shim lives outside the frozen tree and only loads that
verbatim copy by explicit path and re-exports its public names,
so Oracle behaviour runs exactly as written and no GOAT
reimplementation takes its place. It carries no selection logic
and no data logic. The permanent fix is a verbatim import of
tools/dns_bootstrap.py into oracle_imported under a new manifest
entry, at which point this shim must be removed from the import
path.

Failure behaviour: if the verbatim copy is absent, import raises
ImportError naming the missing path, never a silent no-op heal.
"""
import importlib.util
import os
import sys

_VERBATIM = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "oracle_xg", "dns_bootstrap.py")


def _load_verbatim():
    """Load the verbatim Oracle dns_bootstrap by explicit path."""
    path = os.path.normpath(_VERBATIM)
    if not os.path.isfile(path):
        raise ImportError(
            "dns_bootstrap shim: verbatim Oracle copy absent at "
            "%s; sync the gate manifest set before importing "
            "Oracle tools" % path)
    spec = importlib.util.spec_from_file_location(
        "_oracle_dns_bootstrap_verbatim", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_verbatim = _load_verbatim()
for _name in dir(_verbatim):
    if not _name.startswith("__"):
        globals()[_name] = getattr(_verbatim, _name)
__all__ = [name for name in dir(_verbatim)
           if not name.startswith("_")]
