"""Entry point: python -m openport ..."""
import sys

from openport.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
