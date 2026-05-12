"""
Condition classes for the minidb query engine.
Supports simple comparisons and compound AND/OR trees.
"""

from __future__ import annotations
import re
from typing import Any

from minidb.core.row import Row


class Condition:
    """
    Base class for query conditions.
    All subclasses must implement matches(row) -> bool.
    """

    def matches(self, row: Row) -> bool:
        raise NotImplementedError

    def __and__(self, other: "Condition") -> "AndCondition":
        return AndCondition(self, other)

    def __or__(self, other: "Condition") -> "OrCondition":
        return OrCondition(self, other)


class SimpleCondition(Condition):
    """
    A single comparison: column operator value.

    Supported operators: =, !=, >, >=, <, <=, LIKE
    """

    _OPERATORS = {"=", "!=", ">", ">=", "<", "<=", "LIKE"}

    def __init__(self, column: str, operator: str, value: Any) -> None:
        op = operator.upper() if operator.upper() == "LIKE" else operator
        if op not in self._OPERATORS:
            raise ValueError(
                f"Unsupported operator '{operator}'. "
                f"Supported: {', '.join(sorted(self._OPERATORS))}"
            )
        self.column = column
        self.operator = op
        self.value = value

    def matches(self, row: Row) -> bool:
        """Return True if the row satisfies this condition."""
        try:
            cell = row[self.column]
        except KeyError:
            return False

        if self.operator == "=":
            return cell == self.value
        if self.operator == "!=":
            return cell != self.value
        if self.operator == ">":
            return cell is not None and cell > self.value
        if self.operator == ">=":
            return cell is not None and cell >= self.value
        if self.operator == "<":
            return cell is not None and cell < self.value
        if self.operator == "<=":
            return cell is not None and cell <= self.value
        if self.operator == "LIKE":
            if cell is None:
                return False
            # Build regex from SQL LIKE pattern.
            # Split on % and _ before escaping so re.escape doesn't touch them.
            raw = str(self.value)
            parts = []
            i = 0
            while i < len(raw):
                if raw[i] == "%":
                    parts.append(".*")
                    i += 1
                elif raw[i] == "_":
                    parts.append(".")
                    i += 1
                else:
                    # Find the next wildcard and escape the literal portion
                    j = i
                    while j < len(raw) and raw[j] not in ("%", "_"):
                        j += 1
                    parts.append(re.escape(raw[i:j]))
                    i = j
            pattern = "".join(parts)
            return bool(re.fullmatch(pattern, str(cell), re.IGNORECASE))
        return False

    def __repr__(self) -> str:
        return f"SimpleCondition({self.column!r} {self.operator} {self.value!r})"


class AndCondition(Condition):
    """Logical AND of two or more conditions."""

    def __init__(self, *conditions: Condition) -> None:
        self._conditions = list(conditions)

    def matches(self, row: Row) -> bool:
        return all(c.matches(row) for c in self._conditions)

    def __and__(self, other: Condition) -> "AndCondition":
        return AndCondition(*self._conditions, other)

    def __repr__(self) -> str:
        return f"AND({', '.join(repr(c) for c in self._conditions)})"


class OrCondition(Condition):
    """Logical OR of two or more conditions."""

    def __init__(self, *conditions: Condition) -> None:
        self._conditions = list(conditions)

    def matches(self, row: Row) -> bool:
        return any(c.matches(row) for c in self._conditions)

    def __or__(self, other: Condition) -> "OrCondition":
        return OrCondition(*self._conditions, other)

    def __repr__(self) -> str:
        return f"OR({', '.join(repr(c) for c in self._conditions)})"


class NotCondition(Condition):
    """Logical NOT of a condition."""

    def __init__(self, condition: Condition) -> None:
        self._condition = condition

    def matches(self, row: Row) -> bool:
        return not self._condition.matches(row)

    def __repr__(self) -> str:
        return f"NOT({self._condition!r})"
