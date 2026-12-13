"""The project's version: one number for the bot, the web app and the Android app.

It lives in brain/VERSION so it travels with the brain folder (that is what gets copied to a
NAS); android/build.* read the same file. Bump it, add a CHANGELOG entry and tag vX.Y.Z.
"""

import os

try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION"), encoding="utf-8") as _f:
        VERSION = _f.read().strip() or "unknown"
except OSError:
    VERSION = "unknown"
