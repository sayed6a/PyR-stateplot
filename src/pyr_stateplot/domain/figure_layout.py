"""Arranging the objects of a figure: align, distribute, order, group and lock (ADR-026).

Every function takes all objects of the figure and the identifiers of the chosen ones, and
returns all objects. A group always acts as one block. A locked object never moves.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection, Iterable, Sequence
from enum import StrEnum

from pyr_stateplot.domain.figure import FigureObject, PageSpec

Objects = tuple[FigureObject, ...]


class Edge(StrEnum):
    LEFT = "left"
    CENTRE = "centre"
    RIGHT = "right"
    TOP = "top"
    MIDDLE = "middle"
    BOTTOM = "bottom"


class Direction(StrEnum):
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"


class Order(StrEnum):
    FRONT = "front"
    FORWARD = "forward"
    BACKWARD = "backward"
    BACK = "back"


@dataclasses.dataclass(frozen=True)
class Box:
    x: float
    y: float
    right: float
    bottom: float

    @classmethod
    def around(cls, objects: Iterable[FigureObject]) -> Box:
        found = list(objects)
        return cls(
            min(o.x_mm for o in found),
            min(o.y_mm for o in found),
            max(o.right_mm for o in found),
            max(o.bottom_mm for o in found),
        )


def with_groups(objects: Sequence[FigureObject], ids: Collection[str]) -> set[str]:
    """The chosen objects and every other member of their groups."""
    groups = {o.group_id for o in objects if o.object_id in ids and o.group_id}
    return {o.object_id for o in objects if o.object_id in ids or o.group_id in groups}


def blocks(objects: Sequence[FigureObject], ids: Collection[str]) -> list[Objects]:
    """The chosen objects, with each group as one block."""
    found: dict[str, list[FigureObject]] = {}
    for o in objects:
        if o.object_id in with_groups(objects, ids):
            found.setdefault(o.group_id or o.object_id, []).append(o)
    return [tuple(block) for block in found.values()]


def _changed(objects: Sequence[FigureObject], new: Iterable[FigureObject]) -> Objects:
    by_id = {o.object_id: o for o in new}
    return tuple(by_id.get(o.object_id, o) for o in objects)


def _shifted(block: Objects, dx: float, dy: float) -> Objects:
    return tuple(o.moved_to(o.x_mm + dx, o.y_mm + dy) for o in block)


def align(
    objects: Sequence[FigureObject], ids: Collection[str], edge: Edge, page: PageSpec
) -> Objects:
    """Line the chosen blocks up with each other; a single block is aligned to the page.

    If some of them are locked, the others line up with those.
    """
    chosen = blocks(objects, ids)
    if not chosen:
        return tuple(objects)
    fixed = [o for block in chosen for o in block if o.locked]
    if len(chosen) == 1:
        target = Box(0.0, 0.0, page.width_mm, page.height_mm)
    else:
        target = Box.around(fixed or [o for block in chosen for o in block])
    moved: list[FigureObject] = []
    for block in chosen:
        if block[0].locked:
            continue
        box = Box.around(block)
        dx = {
            Edge.LEFT: target.x - box.x,
            Edge.CENTRE: (target.x + target.right - box.x - box.right) / 2,
            Edge.RIGHT: target.right - box.right,
        }.get(edge, 0.0)
        dy = {
            Edge.TOP: target.y - box.y,
            Edge.MIDDLE: (target.y + target.bottom - box.y - box.bottom) / 2,
            Edge.BOTTOM: target.bottom - box.bottom,
        }.get(edge, 0.0)
        moved += _shifted(block, dx, dy)
    return _changed(objects, moved)


def can_distribute(objects: Sequence[FigureObject], ids: Collection[str]) -> bool:
    chosen = blocks(objects, ids)
    return len(chosen) >= 3 and not any(block[0].locked for block in chosen)


def distribute(
    objects: Sequence[FigureObject], ids: Collection[str], direction: Direction
) -> Objects:
    """Equal gaps between neighbours; the first and the last block stay where they are."""
    if not can_distribute(objects, ids):
        return tuple(objects)
    across = direction is Direction.HORIZONTAL

    def span(block: Objects) -> tuple[float, float]:
        box = Box.around(block)
        return (box.x, box.right) if across else (box.y, box.bottom)

    chosen = sorted(blocks(objects, ids), key=lambda b: (sum(span(b)), span(b)))
    sizes = [high - low for low, high in map(span, chosen)]
    start, end = span(chosen[0])[0], span(chosen[-1])[1]
    gap = (end - start - sum(sizes)) / (len(chosen) - 1)
    position = start
    moved: list[FigureObject] = []
    for block, size in zip(chosen[:-1], sizes[:-1], strict=True):
        shift = position - span(block)[0]
        moved += _shifted(block, shift if across else 0.0, 0.0 if across else shift)
        position += size + gap
    return _changed(objects, moved)


def reorder(objects: Sequence[FigureObject], ids: Collection[str], order: Order) -> Objects:
    """Move the chosen objects to the front or back, or past their next neighbour.

    The objects keep their order among themselves. Afterwards the order is numbered 0, 1, 2 …
    """
    chosen = with_groups(objects, ids)
    chosen -= {o.object_id for o in objects if o.locked}
    stack = sorted(objects, key=lambda o: (o.z_index, o.object_id))
    if not chosen:
        return tuple(objects)
    if order in (Order.FRONT, Order.BACK):
        rest = [o for o in stack if o.object_id not in chosen]
        picked = [o for o in stack if o.object_id in chosen]
        stack = rest + picked if order is Order.FRONT else picked + rest
    else:
        step = 1 if order is Order.FORWARD else -1
        places = range(len(stack)) if step < 0 else range(len(stack) - 1, -1, -1)
        for i in places:
            j = i + step
            if not 0 <= j < len(stack) or stack[i].object_id not in chosen:
                continue
            if stack[j].object_id not in chosen:
                stack[i], stack[j] = stack[j], stack[i]
    return _changed(objects, (dataclasses.replace(o, z_index=i) for i, o in enumerate(stack)))


def can_group(objects: Sequence[FigureObject], ids: Collection[str]) -> bool:
    chosen = blocks(objects, ids)
    return len(chosen) >= 2 and not any(block[0].locked for block in chosen)


def group(objects: Sequence[FigureObject], ids: Collection[str], group_id: str) -> Objects:
    """One group of all chosen objects. Groups do not nest: chosen groups are merged."""
    if not can_group(objects, ids):
        return tuple(objects)
    chosen = with_groups(objects, ids)
    return tuple(
        dataclasses.replace(o, group_id=group_id) if o.object_id in chosen else o for o in objects
    )


def ungroup(objects: Sequence[FigureObject], ids: Collection[str]) -> Objects:
    chosen = with_groups(objects, ids)
    return tuple(
        dataclasses.replace(o, group_id=None) if o.object_id in chosen and not o.locked else o
        for o in objects
    )


def set_locked(objects: Sequence[FigureObject], ids: Collection[str], locked: bool) -> Objects:
    """A group is locked or unlocked as a whole."""
    chosen = with_groups(objects, ids)
    return tuple(
        dataclasses.replace(o, locked=locked) if o.object_id in chosen else o for o in objects
    )


def remove(objects: Sequence[FigureObject], ids: Collection[str]) -> Objects:
    chosen = with_groups(objects, ids)
    return tuple(o for o in objects if o.object_id not in chosen or o.locked)
