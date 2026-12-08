"""Allow running mattertune with `python3 -m mattertune`."""

import sys

from mattertune.cli import main

if __name__ == "__main__":
    sys.exit(main())
