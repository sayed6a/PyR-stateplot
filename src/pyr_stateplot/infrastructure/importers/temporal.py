"""Strict conversion of text to dates and date-times in a declared format (ADR-017).

The day/month order comes from the column's declared format, never from the values.
Each value must match the format's pattern exactly; it is then parsed and every part
(year, month, day, hour, minute, second) is compared with the digits written, because
Arrow's ``strptime`` silently rolls invalid dates forward (30 February becomes 2 March).
Date-times have no time zone; they are stored as written.

Excel stores dates as numbers with a display format; the workbook reader turns date
cells into ISO 8601 text, so the ISO format also accepts a date followed by a midnight
time (``2026-01-05T00:00:00``) for date columns. Any other time of day is refused for a
date column, because dropping it would change the measurement.
"""

from __future__ import annotations

import pyarrow as pa
import pyarrow.compute as pc

from pyr_stateplot.domain.dataset import ISO_DATE_FORMAT, DataType

_DIGIT2 = "[0-9]{1,2}"
_DATE_PARTS = {
    "YYYY-MM-DD": r"(?P<y>[0-9]{4})-(?P<m>[0-9]{2})-(?P<d>[0-9]{2})",
    "YYYY/MM/DD": rf"(?P<y>[0-9]{{4}})/(?P<m>{_DIGIT2})/(?P<d>{_DIGIT2})",
    "DD/MM/YYYY": rf"(?P<d>{_DIGIT2})/(?P<m>{_DIGIT2})/(?P<y>[0-9]{{4}})",
    "DD.MM.YYYY": rf"(?P<d>{_DIGIT2})\.(?P<m>{_DIGIT2})\.(?P<y>[0-9]{{4}})",
    "DD-MM-YYYY": rf"(?P<d>{_DIGIT2})-(?P<m>{_DIGIT2})-(?P<y>[0-9]{{4}})",
    "MM/DD/YYYY": rf"(?P<m>{_DIGIT2})/(?P<d>{_DIGIT2})/(?P<y>[0-9]{{4}})",
}
_TIME = r"(?P<H>[0-9]{2}):(?P<M>[0-9]{2})(?::(?P<S>[0-9]{2})(?:\.(?P<f>[0-9]{1,6}))?)?"
_EXCEL_MIDNIGHT = r"(?:T00:00(?::00(?:\.0{1,6})?)?)?"
ISO_DATE_PATTERN = rf"^{_DATE_PARTS[ISO_DATE_FORMAT]}{_EXCEL_MIDNIGHT}$"
ISO_DATETIME_PATTERN = rf"^{_DATE_PARTS[ISO_DATE_FORMAT]}[T ]{_TIME}$"
# Any slash, dot or dash date that is not ISO, for the advisory message only.
LOOKS_LIKE_DATE_PATTERN = r"^[0-9]{1,4}[/.\-][0-9]{1,2}[/.\-][0-9]{1,4}( [0-9]{2}:[0-9]{2}.*)?$"


def pattern_for(data_type: DataType, date_format: str) -> str:
    date = _DATE_PARTS[date_format]
    if data_type is DataType.DATE:
        suffix = _EXCEL_MIDNIGHT if date_format == ISO_DATE_FORMAT else ""
        return rf"^{date}{suffix}$"
    separator = "[T ]" if date_format == ISO_DATE_FORMAT else " "
    return rf"^{date}{separator}{_TIME}$"


def describe(data_type: DataType, date_format: str) -> str:
    if data_type is DataType.DATE:
        return f"dates written {date_format}"
    return f"date-times written {date_format} HH:MM[:SS]"


def matches(values: pa.Array, data_type: DataType, date_format: str) -> pa.Array:
    """Boolean mask: the value has the declared form (calendar validity checked later)."""
    return pc.fill_null(
        pc.match_substring_regex(values, pattern_for(data_type, date_format)), False
    )


def parse(
    values: pa.Array, valid: pa.Array, data_type: DataType, date_format: str
) -> tuple[pa.Array, pa.Array]:
    """Parse the values marked ``valid``. Returns (typed array, mask of impossible dates).

    Values not marked valid become null in the result; the caller has already reported
    or marked them missing.
    """
    text = pc.if_else(valid, values, pa.scalar(None, pa.string()))
    parts = pc.extract_regex(text, pattern_for(data_type, date_format))
    field = {name: parts.field(i) for i, name in enumerate(parts.type.names)}

    # extract_regex gives "" for groups that did not take part (optional seconds, fraction)
    def number(name: str, default: str) -> pa.Array:
        if name not in field:
            return pc.cast(pa.array([default] * len(text)), pa.int64())
        raw = pc.if_else(pc.equal(field[name], ""), default, field[name])
        return pc.cast(raw, pa.int64())

    year, month, day = number("y", "1"), number("m", "1"), number("d", "1")
    hour, minute, second = number("H", "0"), number("M", "0"), number("S", "0")
    iso = pc.binary_join_element_wise(
        pc.utf8_lpad(pc.cast(year, pa.string()), width=4, padding="0"),
        pc.utf8_lpad(pc.cast(month, pa.string()), width=2, padding="0"),
        pc.utf8_lpad(pc.cast(day, pa.string()), width=2, padding="0"),
        "-",
    )
    clock = pc.binary_join_element_wise(
        pc.utf8_lpad(pc.cast(hour, pa.string()), width=2, padding="0"),
        pc.utf8_lpad(pc.cast(minute, pa.string()), width=2, padding="0"),
        pc.utf8_lpad(pc.cast(second, pa.string()), width=2, padding="0"),
        ":",
    )
    joined = pc.binary_join_element_wise(iso, clock, "T")
    stamp = pc.strptime(joined, format="%Y-%m-%dT%H:%M:%S", unit="us", error_is_null=True)
    same = pc.and_(
        pc.and_(pc.equal(pc.year(stamp), year), pc.equal(pc.month(stamp), month)),
        pc.and_(
            pc.and_(pc.equal(pc.day(stamp), day), pc.equal(pc.hour(stamp), hour)),
            pc.and_(pc.equal(pc.minute(stamp), minute), pc.equal(pc.second(stamp), second)),
        ),
    )
    possible = pc.and_(pc.fill_null(same, False), pc.greater_equal(year, 1))
    impossible = pc.and_(valid, pc.invert(possible))
    if data_type is DataType.DATE:
        result = pc.cast(stamp, pa.date32())
    else:
        if "f" in field:
            fraction = pc.utf8_rpad(
                pc.if_else(pc.equal(field["f"], ""), "0", field["f"]), width=6, padding="0"
            )
            micro = pc.cast(pc.cast(fraction, pa.int64()), pa.duration("us"))
            stamp = pc.add(stamp, micro)
        result = stamp
    keep = pc.and_(valid, possible)
    return pc.if_else(keep, result, pa.scalar(None, result.type)), impossible
