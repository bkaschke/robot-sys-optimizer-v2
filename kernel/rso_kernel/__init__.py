"""C++ kernel of robot-sys-optimizer v2 (design 6.6). The extension links Pinocchio / Coal DLLs from
the conda env's ``Library/bin``; Python 3.8+ does not search PATH for DLLs, so add it here."""

import os
import sys

_bin = os.path.join(sys.prefix, "Library", "bin")
if os.name == "nt" and os.path.isdir(_bin):
    os.add_dll_directory(_bin)

from rso_kernel._core import box_distance, frame_position, version  # noqa: E402

__all__ = ["box_distance", "frame_position", "version"]
