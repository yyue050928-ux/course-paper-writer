"""PyInstaller entry script for Course Paper Writer Desktop."""

from __future__ import annotations

import multiprocessing
import sys

from course_paper_writer.desktop import main, maybe_handle_internal_sandbox

if __name__ == "__main__":
    multiprocessing.freeze_support()
    maybe_handle_internal_sandbox(sys.argv)
    main(sys.argv)
