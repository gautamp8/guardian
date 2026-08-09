"""Entry point for `python -m gdn`.

Deliberately not `python -m gdn.cli`. Running a module that way executes it as
`__main__`, and anything that later does `from .cli import ...` imports the same
file a second time under its real name. The two copies have different class
objects, so an `isinstance` check across them fails — which silently turned a
failing `gdn selftest` into exit 0.
"""

from .cli import main

raise SystemExit(main())
