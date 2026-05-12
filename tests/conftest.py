"""Pytest path setup for the historical (career-cliff) subproject tests.

The test modules under tests/test_historical_*.py import directly from the
career-cliff analysis package (e.g., `import pageviews_api`, `import
history_db`). Add that directory to sys.path so the imports resolve when
running pytest from the repo root.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "analysis" / "career-cliff"))
