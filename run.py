#!/usr/bin/env python3
"""Unified entry point for event-engine-a90-live."""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from engine import Engine  # noqa: E402


if __name__ == "__main__":
    Engine().run()
