"""Domain layer: scientific and project concepts.

Rule: standard library only. No imports of PySide6, R bridges, Matplotlib,
SQLite adapters or any ``infrastructure``/``presentation`` module. Enforced by
``tests/unit/test_architecture_boundaries.py``. Modules are added by the
milestone that first needs them (P1 onwards), not speculatively.
"""
