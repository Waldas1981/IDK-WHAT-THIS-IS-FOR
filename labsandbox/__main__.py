"""Allow `python -m labsandbox`."""

import sys

from labsandbox.cli import main

if __name__ == "__main__":
    sys.exit(main())
