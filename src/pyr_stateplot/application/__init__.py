"""Application layer: use-case coordination over the domain.

Rule: may import ``domain``, ``shared`` and abstractions; must not import
``presentation`` or UI/R/rendering libraries. Concrete adapters are injected.
"""
