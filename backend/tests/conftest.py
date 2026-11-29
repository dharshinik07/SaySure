"""Test settings: rate limits high enough for the suite (tests/test_production.py checks them on purpose)."""
import os

os.environ.setdefault("RATE_LIMIT_PER_MIN", "100000")
os.environ.setdefault("RATE_LIMIT_HEAVY_PER_MIN", "100000")
