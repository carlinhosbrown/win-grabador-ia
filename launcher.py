"""Lanzador usado por PyInstaller para crear GrabadorIA.exe."""

import sys

from grabador.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
