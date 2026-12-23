"""``python -m sherlock_desktop`` / ``python -m desktop.sherlock_desktop``."""
import sys

from .app import main

if __name__ == "__main__":
    sys.exit(main())
