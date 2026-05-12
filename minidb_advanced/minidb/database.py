"""
Database — the central access point for the minidb engine.
Manages tables, persistence (JSON), and transaction lifecycle.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Any

from minidb.core.column import Column
from minidb.core.table import Table
from minidb.transaction import Transaction


class Database:
    """
    An in-memory relational database.

    Responsibilities:
    - Create and retrieve tables.
    - Persist the full state to / from a JSON file.
    - Provide a transaction() context manager for atomic operations.

    Args:
        name: A logical name for the database (used in logs / file names).
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self._tables: dict[str, Table] = {}

    # Table management
    def create_table(self, name: str, columns: list[Column]) -> Table:
        """
        Create a new table with the given columns.

        Args:
            name:    Table name (must be unique within this database).
            columns: List of Column definitions.

        Returns:
            The newly created Table.

        Raises:
            ValueError: If a table with *name* already exists.
        """
        if name in self._tables:
            raise ValueError(f"Table '{name}' already exists in database '{self.name}'")
        table = Table(name, columns, database=self)
        self._tables[name] = table
        return table

    def get_table(self, name: str) -> Table:
        """
        Retrieve a table by name.

        Raises:
            KeyError: If no table with *name* exists.
        """
        if name not in self._tables:
            raise KeyError(f"Table '{name}' does not exist in database '{self.name}'")
        return self._tables[name]

    def drop_table(self, name: str) -> None:
        """
        Remove a table from the database.

        Raises:
            KeyError: If the table does not exist.
        """
        if name not in self._tables:
            raise KeyError(f"Table '{name}' does not exist")
        del self._tables[name]

    @property
    def table_names(self) -> list[str]:
        """Return the names of all tables in definition order."""
        return list(self._tables.keys())

    # Transactions
    def transaction(self) -> Transaction:
        """
        Return a Transaction context manager for atomic operations.

        Usage::

            with db.transaction():
                db.get_table("accounts").insert({...})
                db.get_table("ledger").insert({...})
        """
        return Transaction(self)

    # JSON persistence
    def save_to_json(self, filename: str | Path) -> None:
        """
        Serialize the entire database state to a JSON file.

        Args:
            filename: Path to the output file (created or overwritten).
        """
        payload: dict[str, Any] = {
            "name": self.name,
            "tables": {
                name: table.to_dict() for name, table in self._tables.items()
            },
        }
        path = Path(filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False, default=str)

    @classmethod
    def load_from_json(cls, filename: str | Path) -> "Database":
        """
        Restore a Database from a previously saved JSON file.

        Args:
            filename: Path to the JSON file.

        Returns:
            A fully populated Database instance.
        """
        path = Path(filename)
        with path.open("r", encoding="utf-8") as f:
            payload = json.load(f)

        db = cls(payload["name"])
        # First pass: create empty tables (so FK references can resolve)
        for table_data in payload["tables"].values():
            columns = [Column.from_dict(c) for c in table_data["columns"]]
            table = Table(table_data["name"], columns, database=db)
            table._next_id = table_data["next_id"]
            db._tables[table_data["name"]] = table

        # Second pass: populate rows (FK targets exist by now)
        for table_data in payload["tables"].values():
            table = db._tables[table_data["name"]]
            for row_data in table_data["rows"]:
                raw = dict(row_data)
                row_id = raw.pop("__id__")
                deserialized = table._deserialize_row(raw)
                from minidb.core.row import Row
                row = Row(deserialized, row_id)
                table._rows.append(row)
                table._update_indexes_add(row)

        return db

    # Representation
    def __repr__(self) -> str:
        return (
            f"Database(name={self.name!r}, "
            f"tables={list(self._tables.keys())})"
        )
