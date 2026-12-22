"""The supported entry point is the desktop, not the retired web service."""
import os
from pathlib import Path
import subprocess
import sys


def test_desktop_entry_point(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", MPLBACKEND="Agg",
               MPLCONFIGDIR=str(tmp_path / "mpl"))
    subprocess.run([sys.executable, "-m", "desktop.app", "--smoke-test"],
                   cwd=Path(__file__).resolve().parents[1], env=env, check=True, timeout=120)
