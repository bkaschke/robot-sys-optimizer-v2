"""Test-suite setup: a private, temporary workspace.

The app keeps projects in ``workspace/`` (examples opened as working copies, the default
project, new studies, the last-project pointer). Tests open examples, save and start studies,
so they get their own folder: RSO_WORKSPACE must be set before ``ui.session`` is imported,
which is why it happens here, at conftest import time. The user's workspace is never touched.
"""

import atexit
import os
import shutil
import tempfile

_TMP = tempfile.mkdtemp(prefix="rso_test_workspace_")
os.environ["RSO_WORKSPACE"] = _TMP
os.environ.setdefault("RSO_TEXTURE_PX", "128")  # v13 #2: robot textures nobody looks at
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

# per-user app settings (graphics, start page) go to an ini file in the temporary folder, never to
# the user's registry
from PySide6.QtCore import QSettings  # noqa: E402

QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, _TMP)
