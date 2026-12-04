"""Run a test module's `test_*` functions without pytest.

Every test file here is collected by pytest (`uv run --with pytest pytest gdn/tests`)
and also runs as a plain script (`python3 gdn/tests/test_errors.py`), so the offline
suite needs nothing beyond the standard library. A test skips by raising
`unittest.SkipTest`, which pytest reports as a skip too.
"""

from __future__ import annotations

import inspect
import sys
import unittest
from typing import Any, Dict


def run(namespace: Dict[str, Any]) -> int:
    """Run every `test_*` function in `namespace`, in the order they were defined."""
    tests = [fn for name, fn in namespace.items()
             if name.startswith("test_") and inspect.isfunction(fn)]
    tests.sort(key=lambda fn: fn.__code__.co_firstlineno)
    failed = skipped = 0
    for fn in tests:
        doc = (fn.__doc__ or "").strip().splitlines()
        label = fn.__name__ + (f": {doc[0]}" if doc else "")
        try:
            fn()
        except unittest.SkipTest as exc:
            skipped += 1
            print(f"  skip  {label} ({exc})")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {label}: {type(exc).__name__}: {exc}")
        else:
            print(f"  ok    {label}")
    passed = len(tests) - failed - skipped
    print(f"\n{passed}/{len(tests)} passed" + (f", {skipped} skipped" if skipped else ""))
    sys.stdout.flush()
    return 1 if failed else 0
