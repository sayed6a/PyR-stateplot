"""Infrastructure layer: concrete adapters (SQLite, file storage, R process, rendering).

Rule: must not import ``presentation``. Adapters are added by the milestone
that needs them (SQLite in P1, storage in P2, R in P4, rendering in P5).
"""
