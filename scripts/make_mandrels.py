"""Regenerate the aerospace layup mandrels (core.mandrels) into assets/parts/mandrels."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.mandrels import export_all  # noqa: E402

if __name__ == "__main__":
    for p in export_all(ROOT / "assets" / "parts" / "mandrels"):
        print(p.relative_to(ROOT), f"{p.stat().st_size / 1e6:.1f} MB")
