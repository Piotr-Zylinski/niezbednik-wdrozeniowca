"""Punkt startowy programu Niezbędnik wdrożeniowca."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from niezbednik.ui.main_window import run  # noqa: E402

if __name__ == "__main__":
    run()
