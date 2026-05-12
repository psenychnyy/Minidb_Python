"""
Table class — the core data store for minidb.
Manages columns, rows, indexes, CRUD operations, and referential integrity.
"""

from __future__ import annotations
import copy
from typing import TYPE_CHECKING, Any, Iterator

from minidb.core.column import Column
from minidb.core.row import Row

if TYPE_CHECKING:
    from minidb.database import Database


class Table:
    """
    An in-memory relational table.

    Supports:
    - CRUD operations with full constraint validation (types, NOT NULL, UNIQUE, FK).
    - Cascade or restrict delete policies for dependent rows.
    - A simple dict-based index on every UNIQUE column for O(1) lookups.
    - Iteration and length protocols.

    Args:
        name:     Table name.
        columns:  List of Column definitions.
        database: The parent Database; used to resolve foreign-key checks.
    """

    def __init__(
        self,
        name: str,
        columns: list[Column],
        database: "Database",
    ) -> None:
        self.name = name
        self._columns: dict[str, Column] = {col.name: col for col in columns}
        self._database = database

        self._rows: list[Row] = []
        self._next_id: int = 1

        # index[column_name][value] -> row_id
        self._indexes: dict[str, dict[Any, int]] = {
            col.name: {} for col in columns if col.unique
        }

    # Public column access
    @property
    def columns(self) -> list[Column]:
        return list(self._columns.values())

    def get_column(self, name: str) -> Column:
        try:
            return self._columns[name]
        except KeyError:
            raise KeyError(f"Column '{name}' does not exist in table '{self.name}'")


    # INSERT
    def insert(self, data: dict[str, Any]) -> Row:
        """
        Insert a new row.

        Args:
            data: dict mapping column names to values.

        Returns:
            The newly created Row.

        Raises:
            ValueError: On constraint violation.
            TypeError:  On type mismatch.
        """
        validated = self._validate_row(data, existing_id=None)
        row = Row(validated, self._next_id)
        self._next_id += 1
        self._rows.append(row)
        self._update_indexes_add(row)
        return row

    # READ
    def get_row(self, column: str, value: Any) -> Row | None:
        """
        Return the first row where *column* == *value*.
        Uses the index when the column is UNIQUE.
        """
        col = self._columns.get(column)
        if col and col.unique and column in self._indexes:
            row_id = self._indexes[column].get(value)
            if row_id is None:
                return None
            return self.get_by_id(row_id)

        for row in self._rows:
            if row[column] == value:
                return row
        return None

    def get_by_id(self, row_id: int) -> Row | None:
        """Return a row by its auto-generated id."""
        for row in self._rows:
            if row.id == row_id:
                return row
        return None

    def all_rows(self) -> list[Row]:
        """Return a shallow copy of all rows."""
        return list(self._rows)

    # UPDATE
    def update(self, row_id: int, data: dict[str, Any]) -> Row:
        """
        Update columns of an existing row.

        Args:
            row_id: The id of the row to update.
            data:   dict with the columns to change and their new values.

        Returns:
            The updated Row.

        Raises:
            KeyError:   If no row with *row_id* exists.
            ValueError: On constraint violation.
        """
        row = self.get_by_id(row_id)
        if row is None:
            raise KeyError(f"No row with id={row_id} in table '{self.name}'")

        # Merge existing data with updates, then re-validate everything
        merged = {**row.to_dict(), **data}
        validated = self._validate_row(merged, existing_id=row_id)

        # Remove old index entries
        self._update_indexes_remove(row)

        # Apply updates in place
        for key, val in validated.items():
            row[key] = val

        # Add new index entries
        self._update_indexes_add(row)
        return row

    # DELETE
    def delete(
        self,
        row_id: int,
        policy: str = "RESTRICT",
    ) -> None:
        """
        Delete a row by id.

        Args:
            row_id: The id of the row to delete.
            policy: 'RESTRICT' (default) raises an error if dependents exist.
                    'CASCADE' deletes dependent rows recursively.

        Raises:
            KeyError:   Row not found.
            ValueError: RESTRICT policy violated (dependents exist).
        """
        row = self.get_by_id(row_id)
        if row is None:
            raise KeyError(f"No row with id={row_id} in table '{self.name}'")

        # Check / handle dependent rows in other tables
        self._handle_dependents(row, policy)

        self._update_indexes_remove(row)
        self._rows = [r for r in self._rows if r.id != row_id]

    # Iteration / length
    def __iter__(self) -> Iterator[Row]:
        return iter(list(self._rows))

    def __len__(self) -> int:
        return len(self._rows)

    # Serialization
    def to_dict(self) -> dict[str, Any]:
        """Serialize the entire table to a JSON-safe dict."""
        return {
            "name": self.name,
            "columns": [col.to_dict() for col in self.columns],
            "next_id": self._next_id,
            "rows": [self._serialize_row(row) for row in self._rows],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], database: "Database") -> "Table":
        """Restore a Table from a serialized dict."""
        columns = [Column.from_dict(c) for c in data["columns"]]
        table = cls(data["name"], columns, database)
        table._next_id = data["next_id"]
        for row_data in data["rows"]:
            row_id = row_data.pop("__id__")
            deserialized = table._deserialize_row(row_data)
            row = Row(deserialized, row_id)
            table._rows.append(row)
            table._update_indexes_add(row)
        return table

    # Deep copy (used by Transaction for rollback)
    def snapshot(self) -> "Table":
        """Return a deep copy of this table (used for transaction rollback)."""
        return copy.deepcopy(self)

    # Private helpers
    def _validate_row(
        self, data: dict[str, Any], existing_id: int | None
    ) -> dict[str, Any]:
        """Validate all column constraints for a row dict."""
        validated: dict[str, Any] = {}

        for col_name, col in self._columns.items():
            value = data.get(col_name)
            # 1. Type & nullable validation
            coerced = col.validate(value)

            # 2. Uniqueness (skip current row when updating)
            if col.unique and coerced is not None:
                other_rows = (
                    [r for r in self._rows if r.id != existing_id]
                    if existing_id is not None
                    else self._rows
                )
                col.check_unique(coerced, other_rows)

            # 3. Foreign key
            if col.references:
                col.check_foreign_key(coerced, self._database)

            validated[col_name] = coerced

        return validated

    def _handle_dependents(self, row: Row, policy: str) -> None:
        """Apply CASCADE or RESTRICT on rows in other tables that reference this row."""
        for table in self._database._tables.values():
            if table.name == self.name:
                continue
            for col in table.columns:
                if col.references and col.references[0] == self.name:
                    ref_col_name = col.references[1]
                    ref_value = row[ref_col_name]
                    dependent_ids = [
                        r.id for r in table if r[col.name] == ref_value
                    ]
                    if dependent_ids:
                        if policy == "RESTRICT":
                            raise ValueError(
                                f"RESTRICT: cannot delete row id={row.id} from "
                                f"'{self.name}' — {len(dependent_ids)} dependent "
                                f"row(s) exist in '{table.name}'"
                            )
                        elif policy == "CASCADE":
                            for dep_id in dependent_ids:
                                table.delete(dep_id, policy="CASCADE")

    def _update_indexes_add(self, row: Row) -> None:
        for col_name, index in self._indexes.items():
            value = row[col_name]
            if value is not None:
                index[value] = row.id

    def _update_indexes_remove(self, row: Row) -> None:
        for col_name, index in self._indexes.items():
            value = row[col_name]
            index.pop(value, None)

    def _serialize_row(self, row: Row) -> dict[str, Any]:
        result: dict[str, Any] = {"__id__": row.id}
        for col_name, col in self._columns.items():
            result[col_name] = col.data_type.to_json(row[col_name])
        return result

    def _deserialize_row(self, data: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for col_name, col in self._columns.items():
            result[col_name] = col.data_type.from_json(data.get(col_name))
        return result

    def __repr__(self) -> str:
        return (
            f"Table(name={self.name!r}, "
            f"columns={[c.name for c in self.columns]}, "
            f"rows={len(self._rows)})"
        )
