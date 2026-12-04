"""How far a mode or map was checked against APK 1.610637.617289.

VERIFIED: a client identifier and a working server path both exist.
PARTIAL: some client methods exist, and the match path is still solo.
UNSUPPORTED: the build has no such call.
UNVERIFIED: a name is known, and the map id or reply body is not.
"""

VERIFIED = "verified"
PARTIAL = "partial"
UNSUPPORTED = "unsupported"
UNVERIFIED = "unverified"
