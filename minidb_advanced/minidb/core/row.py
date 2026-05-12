"""
Row class for minidb — a dict-like container for a single table record.
"""

from __future__ import annotations
from typing import Any, Iterator


class Row:
    """
    A single record in a table.

    Provides dict-like access to column values via __getitem__ / __setitem__,
    equality comparison, and iteration over (column, value) pairs.

    Attributes:
        id:   Auto-generated integer primary identifier assigned by the Table.
        data: Internal dictionary mapping column names to values.
    """

    def __init__(self, data: dict[str, Any], row_id: int) -> None:
        self.id: int = row_id
        self._data: dict[str, Any] = dict(data)


    # Dict-like access
    def __getitem__(self, key: str) -> Any:
        """Access a column value by name: row['salary']."""
        return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        """Set a column value by name: row['salary'] = 5000."""
        self._data[key] = value

    def __contains__(self, key: str) -> bool:
        return key in self._data

    # Iteration
    def __iter__(self) -> Iterator[str]:
        """Iterate over column names."""
        return iter(self._data)

    def items(self) -> Iterator[tuple[str, Any]]:
        """Iterate over (column_name, value) pairs."""
        return self._data.items()  # type: ignore[return-value]

    def keys(self) -> list[str]:
        return list(self._data.keys())

    def values(self) -> list[Any]:
        return list(self._data.values())

    # Equality
    def __eq__(self, other: object) -> bool:
        if isinstance(other, Row):
            return self.id == other.id and self._data == other._data
        return NotImplemented

    # Serialization helpers
    def to_dict(self) -> dict[str, Any]:
        """Return a plain dict copy of the row data (without the id)."""
        return dict(self._data)

    def to_dict_with_id(self) -> dict[str, Any]:
        """Return a plain dict that includes the row id."""
        return {"__id__": self.id, **self._data}

    # Representation
    def __repr__(self) -> str:
        return f"Row(id={self.id}, data={self._data!r})"
