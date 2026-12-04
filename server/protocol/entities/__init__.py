"""Entity defs for operators live under extract/ (see ENTITY_DEFS).

Parsing those defs is slow, so this module does not load them on import.
Call load_defs() to use the bwdefs.shared loader.
"""

ENTITY_DEFS = "extract"


def load_defs():
    """Return the process-wide Defs from bwdefs.shared()."""
    import protocol.codecs.bwdefs as bwdefs

    return bwdefs.shared()
