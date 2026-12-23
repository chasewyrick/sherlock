"""Frozen-app entry point (PyInstaller). Also handy for ``python desktop/launcher.py``."""
import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sherlock_desktop.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
