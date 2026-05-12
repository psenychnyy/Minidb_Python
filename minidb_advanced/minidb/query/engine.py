"""
Query engine for minidb.
Provides SimpleQuery (method chaining), aggregate functions, and JoinedTable.
"""

from __future__ import annotations
from typing import Any, Callable, Iterable, Iterator

from minidb.core.row import Row
from minidb.core.table import Table
from minidb.query.conditions import Condition, SimpleCondition


# Aggregate function wrappers
class AggregateFunc:
    """Base class for aggregate functions used in select()."""

    def __init__(self, column: str) -> None:
        self.column = column

    def compute(self, rows: list[Row]) -> Any:
        raise NotImplementedError

    def label(self) -> str:
        raise NotImplementedError


class COUNT(AggregateFunc):
    """COUNT(column) — counts non-NULL values."""

    def compute(self, rows: list[Row]) -> int:
        return sum(1 for r in rows if r[self.column] is not None)

    def label(self) -> str:
        return f"COUNT({self.column})"


class SUM(AggregateFunc):
    """SUM(column) — sum of numeric values."""

    def compute(self, rows: list[Row]) -> float | int | None:
        values = [r[self.column] for r in rows if r[self.column] is not None]
        return sum(values) if values else None

    def label(self) -> str:
        return f"SUM({self.column})"


class AVG(AggregateFunc):
    """AVG(column) — arithmetic mean of numeric values."""

    def compute(self, rows: list[Row]) -> float | None:
        values = [r[self.column] for r in rows if r[self.column] is not None]
        return sum(values) / len(values) if values else None

    def label(self) -> str:
        return f"AVG({self.column})"


class MAX(AggregateFunc):
    """MAX(column)."""

    def compute(self, rows: list[Row]) -> Any:
        values = [r[self.column] for r in rows if r[self.column] is not None]
        return max(values) if values else None

    def label(self) -> str:
        return f"MAX({self.column})"


class MIN(AggregateFunc):
    """MIN(column)."""

    def compute(self, rows: list[Row]) -> Any:
        values = [r[self.column] for r in rows if r[self.column] is not None]
        return min(values) if values else None

    def label(self) -> str:
        return f"MIN({self.column})"


# Query result row (plain dict-like object for query output)
class ResultRow:
    """A lightweight dict-like row returned by SimpleQuery.execute()."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def items(self):  # type: ignore[override]
        return self._data.items()

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data)

    def __repr__(self) -> str:
        return f"ResultRow({self._data!r})"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, ResultRow):
            return self._data == other._data
        return NotImplemented


# SimpleQuery
class SimpleQuery:
    """
    Fluent query builder for a single Table (or JoinedTable).

    Supports method chaining:
        query = SimpleQuery(table)
            .select(['name', COUNT('id')])
            .where('salary', '>=', 3000)
            .group_by('department')
            .order_by('department', ascending=True)
            .limit(10)
            .offset(0)

    Call .execute() to obtain a list[ResultRow].
    """

    def __init__(self, source: "Table | JoinedTable") -> None:
        self._source = source
        self._select_cols: list[str | AggregateFunc] | None = None
        self._conditions: list[Condition] = []
        self._group_col: str | None = None
        self._order_col: str | None = None
        self._order_asc: bool = True
        self._limit_val: int | None = None
        self._offset_val: int = 0


    # Builder methods
    def select(self, columns: list[str | AggregateFunc]) -> "SimpleQuery":
        """Choose which columns (or aggregates) to return."""
        self._select_cols = columns
        return self

    def where(self, column: str, operator: str, value: Any) -> "SimpleQuery":
        """Add a filter condition (AND-chained with previous conditions)."""
        self._conditions.append(SimpleCondition(column, operator, value))
        return self

    def where_condition(self, condition: Condition) -> "SimpleQuery":
        """Add a pre-built Condition object (supports AND/OR trees)."""
        self._conditions.append(condition)
        return self

    def group_by(self, column: str) -> "SimpleQuery":
        """Group rows by *column* before applying aggregate functions."""
        self._group_col = column
        return self

    def order_by(self, column: str, ascending: bool = True) -> "SimpleQuery":
        """Sort the result by *column*."""
        self._order_col = column
        self._order_asc = ascending
        return self

    def limit(self, count: int) -> "SimpleQuery":
        """Return at most *count* rows."""
        self._limit_val = count
        return self

    def offset(self, count: int) -> "SimpleQuery":
        """Skip the first *count* rows."""
        self._offset_val = count
        return self

    # Convenience aggregate shortcuts
    def count(self, column: str = "*") -> int:
        """
        Execute the query and return the count of matching rows.
        If *column* != '*', counts non-NULL values in that column.
        """
        rows = self._filtered_rows()
        if column == "*":
            return len(rows)
        return sum(1 for r in rows if r[column] is not None)

    def sum(self, column: str) -> float | int | None:
        """Execute and return the sum of *column* values."""
        rows = self._filtered_rows()
        return SUM(column).compute(rows)

    def avg(self, column: str) -> float | None:
        """Execute and return the average of *column* values."""
        rows = self._filtered_rows()
        return AVG(column).compute(rows)

    # Execution
    def execute(self) -> list[ResultRow]:
        """
        Run the query and return a list of ResultRow objects.

        Order of operations:
        1. Filter (WHERE)
        2. Group (GROUP BY) + aggregate
        3. Sort (ORDER BY)
        4. Paginate (OFFSET / LIMIT)
        5. Project (SELECT columns)
        """
        rows = self._filtered_rows()

        if self._group_col is not None:
            result = self._apply_group(rows)
        else:
            result = self._apply_select(rows)

        # Sort
        if self._order_col:
            result.sort(
                key=lambda r: (r[self._order_col] is None, r[self._order_col]),
                reverse=not self._order_asc,
            )

        # Paginate
        result = result[self._offset_val:]
        if self._limit_val is not None:
            result = result[: self._limit_val]

        return result

    # Private helpers
    def _filtered_rows(self) -> list[Row]:
        """Apply WHERE conditions to all source rows."""
        rows = list(self._source)
        if not self._conditions:
            return rows
        return [r for r in rows if all(c.matches(r) for c in self._conditions)]

    def _apply_select(self, rows: list[Row]) -> list[ResultRow]:
        """Project rows onto selected columns (no grouping)."""
        if self._select_cols is None:
            # SELECT * — return all columns
            return [ResultRow(r.to_dict()) for r in rows]

        result = []
        for row in rows:
            data: dict[str, Any] = {}
            for col in self._select_cols:
                if isinstance(col, AggregateFunc):
                    # Aggregate over the full (filtered) set for each row
                    data[col.label()] = col.compute(rows)
                else:
                    data[col] = row[col]
            result.append(ResultRow(data))
        return result

    def _apply_group(self, rows: list[Row]) -> list[ResultRow]:
        """Group rows by self._group_col and apply aggregate functions."""
        groups: dict[Any, list[Row]] = {}
        for row in rows:
            key = row[self._group_col]  # type: ignore[index]
            groups.setdefault(key, []).append(row)

        result = []
        cols = self._select_cols or []
        for group_value, group_rows in groups.items():
            data: dict[str, Any] = {self._group_col: group_value}  # type: ignore[index]
            for col in cols:
                if isinstance(col, AggregateFunc):
                    data[col.label()] = col.compute(group_rows)
                elif col != self._group_col:
                    # Non-aggregate, non-group column: take first value
                    data[col] = group_rows[0][col] if group_rows else None
            result.append(ResultRow(data))
        return result

# JoinedTable  (INNER JOIN)
class JoinedTable:
    """
    An INNER JOIN between two Table objects.

    Column name conflicts are resolved by prefixing with the table name,
    e.g. 'employees.id' and 'departments.id'.

    Usage:
        joined = JoinedTable(employees, departments, on=('dept_id', 'id'))
        query = SimpleQuery(joined).select([...]).execute()
    """

    def __init__(
        self,
        left: Table,
        right: Table,
        on: tuple[str, str],
    ) -> None:
        """
        Args:
            left:  The left Table.
            right: The right Table.
            on:    (left_column, right_column) join condition.
        """
        self._left = left
        self._right = right
        self._on = on
        self._joined_rows: list[Row] = self._build()

    def _build(self) -> list[Row]:
        """Perform the INNER JOIN and return merged rows."""
        left_col, right_col = self._on
        left_names = {c.name for c in self._left.columns}
        right_names = {c.name for c in self._right.columns}
        # Columns that exist in both tables need a prefix
        ambiguous = left_names & right_names

        rows: list[Row] = []
        row_id = 1
        for lrow in self._left:
            for rrow in self._right:
                if lrow[left_col] != rrow[right_col]:
                    continue
                merged: dict[str, Any] = {}
                for col in left_names:
                    key = f"{self._left.name}.{col}" if col in ambiguous else col
                    merged[key] = lrow[col]
                for col in right_names:
                    key = f"{self._right.name}.{col}" if col in ambiguous else col
                    merged[key] = rrow[col]
                rows.append(Row(merged, row_id))
                row_id += 1
        return rows

    def __iter__(self) -> Iterator[Row]:
        return iter(self._joined_rows)

    def __len__(self) -> int:
        return len(self._joined_rows)
