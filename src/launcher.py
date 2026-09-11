"""PyInstaller entry point.

PyInstaller treats the analyzed script as a top-level module named __main__,
which destroys the package context and breaks the relative imports inside
cnl_desktop. This thin launcher keeps cnl_desktop importable as a package.
"""

import sys

from cnl_desktop.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
