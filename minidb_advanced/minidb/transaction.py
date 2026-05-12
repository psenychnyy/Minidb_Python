"""
Transaction support for minidb.
Provides atomic, all-or-nothing operations via a context manager.
"""

from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from minidb.database import Database


class TransactionError(Exception):
    """
    Raised when a transaction is rolled back due to an exception.
    Wraps the original exception as the cause.
    """


class Transaction:
    """
    Context manager that wraps Database mutations in an atomic transaction.

    On entry (__enter__):
        - Saves a deep snapshot of every table in the database.

    On successful exit (__exit__ with no exception):
        - Commits: the changes are already applied in-place, so no action needed.

    On failed exit (__exit__ with an exception):
        - Rolls back: restores every table from the snapshot taken on entry.
        - Re-raises TransactionError(original_exception).

    Usage::

        try:
            with db.transaction():
                db.get_table("accounts").update(1, {"balance": 0})
                db.get_table("accounts").insert({"id": 99, ...})
        except TransactionError as e:
            print("Rolled back:", e.__cause__)
    """

    def __init__(self, database: "Database") -> None:
        self._database = database
        self._snapshot: dict = {}

    def __enter__(self) -> "Transaction":
        """Save a deep copy of all tables for potential rollback."""
        self._snapshot = {
            name: table.snapshot()
            for name, table in self._database._tables.items()
        }
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        if exc_type is None:
            # Success — commit (changes already live in the database)
            self._snapshot.clear()
            return False

        # Failure — roll back to the snapshot
        self._database._tables = self._snapshot
        # Reconnect each restored table's database reference
        for table in self._database._tables.values():
            table._database = self._database

        # Re-raise as TransactionError so callers can catch it cleanly
        raise TransactionError(
            f"Transaction rolled back due to: {exc_val}"
        ) from exc_val
