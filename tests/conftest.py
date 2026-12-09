"""Keep the test suite away from the operator's real settings.

The GUI persists sweep/band choices through QSettings, which on Linux lives
under $XDG_CONFIG_HOME. Qt reads that variable the first time a QSettings is
used, so it must point at a throwaway directory before any test imports Qt —
otherwise tests (one even calls QSettings.clear()) rewrite
~/.config/wiresmith/wiresmith.conf.
"""

import os
import tempfile

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="wiresmith-test-config-")
