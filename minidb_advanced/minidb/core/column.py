"""
Column definition for minidb tables.
Encapsulates name, data type, constraints, and foreign key references.
"""

from __future__ import annotations
from typing import TYPE_CHECKING, Any

from minidb.core.datatypes import DataType

if TYPE_CHECKING:
    from minidb.core.row import Row
    from minidb.database import Database


class Column:
    """
    Describes a single column in a table.

    Attributes:
        name:        Column name.
        data_type:   DataType instance that validates values.
        nullable:    Whether NULL values are allowed (default True).
        unique:      Whether all values must be unique (default False).
        references:  Optional (table_name, column_name) for foreign key constraint.
    """

    def __init__(
        self,
        name: str,
        data_type: DataType,
        *,
        nullable: bool = True,
        unique: bool = False,
        references: tuple[str, str] | None = None,
    ) -> None:
        self.name = name
        self.data_type = data_type
        self.nullable = nullable
        self.unique = unique
        self.references = references  # (table_name, column_name)

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def validate(self, value: Any) -> Any:
        """
        Validate and coerce *value* against this column's type and constraints.

        Returns the coerced value on success; raises ValueError / TypeError on failure.
        """
        # NULL check
        if value is None:
            if not self.nullable:
                raise ValueError(f"Column '{self.name}' does not allow NULL values")
            return None

        # Type coercion / validation
        return self.data_type.validate(value)

    def check_unique(self, value: Any, table_rows: list["Row"]) -> None:
        """
        Verify that *value* does not already exist in *table_rows*.

        Args:
            value:      The candidate value.
            table_rows: All existing rows in the table.

        Raises:
            ValueError: If *value* is not unique.
        """
        if value is None:
            return  # NULL values are never considered duplicates
        for row in table_rows:
            if row[self.name] == value:
                raise ValueError(
                    f"Unique constraint violated on column '{self.name}': "
                    f"value {value!r} already exists"
                )

    def check_foreign_key(self, value: Any, database: "Database") -> None:
        """
        Verify that *value* exists in the referenced parent table.

        Args:
            value:    The candidate foreign key value.
            database: The Database object used to look up the parent table.

        Raises:
            ValueError: If *value* is not found in the parent table.
            RuntimeError: If the referenced table or column does not exist.
        """
        if value is None or self.references is None:
            return

        ref_table_name, ref_column_name = self.references
        try:
            ref_table = database.get_table(ref_table_name)
        except KeyError:
            raise RuntimeError(
                f"Referenced table '{ref_table_name}' does not exist"
            )

        for row in ref_table:
            if row[ref_column_name] == value:
                return

        raise ValueError(
            f"Foreign key constraint violated on column '{self.name}': "
            f"value {value!r} not found in '{ref_table_name}'.'{ref_column_name}'"
        )

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Serialize column definition to a plain dict (for JSON storage)."""
        return {
            "name": self.name,
            "data_type": str(self.data_type),
            "nullable": self.nullable,
            "unique": self.unique,
            "references": list(self.references) if self.references else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Column":
        """Restore a Column from a serialized dict."""
        ref = data.get("references")
        return cls(
            name=data["name"],
            data_type=DataType.from_string(data["data_type"]),
            nullable=data.get("nullable", True),
            unique=data.get("unique", False),
            references=tuple(ref) if ref else None,  # type: ignore[arg-type]
        )

    # ------------------------------------------------------------------
    # Magic methods
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        parts = [f"Column(name={self.name!r}, type={self.data_type}"]
        if not self.nullable:
            parts.append("NOT NULL")
        if self.unique:
            parts.append("UNIQUE")
        if self.references:
            parts.append(f"REFERENCES {self.references[0]}({self.references[1]})")
        return ", ".join(parts) + ")"
