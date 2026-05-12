"""
Data type classes for the minidb engine.
Provides type validation and string conversion for all supported column types.
"""

from __future__ import annotations
from datetime import date, datetime
from typing import Any


class DataType:
    """
    Abstract base class for all data types.
    Subclasses must implement validate() and __str__().
    """

    _registry: dict[str, type[DataType]] = {}

    def __init_subclass__(cls, type_name: str = "", **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if type_name:
            DataType._registry[type_name.upper()] = cls

    def validate(self, value: Any) -> Any:
        """Validate and coerce a value to this type. Raises TypeError/ValueError on failure."""
        raise NotImplementedError

    @classmethod
    def from_string(cls, type_str: str) -> "DataType":
        """
        Factory method: create a DataType instance from a string name.
        E.g. 'INTEGER' -> IntegerType(), 'VARCHAR(50)' -> StringType(50).
        """
        key = type_str.strip().upper()
        # Handle parameterized types like VARCHAR(50)
        base = key.split("(")[0]
        if base in cls._registry:
            if "(" in key:
                param = int(key.split("(")[1].rstrip(")"))
                return cls._registry[base](param)  # type: ignore[call-arg]
            return cls._registry[base]()
        raise ValueError(f"Unknown type: '{type_str}'")

    def to_json(self, value: Any) -> Any:
        """Convert value to a JSON-serializable form."""
        return value

    def from_json(self, value: Any) -> Any:
        """Restore value from a JSON-deserialized form."""
        return value

    def __str__(self) -> str:
        return self.__class__.__name__


class IntegerType(DataType, type_name="INTEGER"):
    """Represents an integer column."""

    def validate(self, value: Any) -> int:
        if value is None:
            return None  # type: ignore[return-value]
        try:
            result = int(value)
            if result != float(value):
                raise ValueError
            return result
        except (TypeError, ValueError):
            raise TypeError(f"Expected integer, got {type(value).__name__}: {value!r}")

    def __str__(self) -> str:
        return "INTEGER"


class FloatType(DataType, type_name="FLOAT"):
    """Represents a floating-point column."""

    def validate(self, value: Any) -> float:
        if value is None:
            return None  # type: ignore[return-value]
        try:
            return float(value)
        except (TypeError, ValueError):
            raise TypeError(f"Expected float, got {type(value).__name__}: {value!r}")

    def __str__(self) -> str:
        return "FLOAT"


class StringType(DataType, type_name="VARCHAR"):
    """Represents a variable-length string column."""

    def __init__(self, max_length: int | None = None) -> None:
        self.max_length = max_length

    def validate(self, value: Any) -> str:
        if value is None:
            return None  # type: ignore[return-value]
        result = str(value)
        if self.max_length is not None and len(result) > self.max_length:
            raise ValueError(
                f"String length {len(result)} exceeds max_length {self.max_length}"
            )
        return result

    def __str__(self) -> str:
        if self.max_length is not None:
            return f"VARCHAR({self.max_length})"
        return "VARCHAR"


# Also register STRING as an alias
DataType._registry["STRING"] = StringType
DataType._registry["TEXT"] = StringType


class BooleanType(DataType, type_name="BOOLEAN"):
    """Represents a boolean column."""

    _TRUE_VALUES = {"true", "1", "yes", "on"}
    _FALSE_VALUES = {"false", "0", "no", "off"}

    def validate(self, value: Any) -> bool:
        if value is None:
            return None  # type: ignore[return-value]
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            return bool(value)
        if isinstance(value, str):
            low = value.lower()
            if low in self._TRUE_VALUES:
                return True
            if low in self._FALSE_VALUES:
                return False
        raise TypeError(f"Cannot convert {value!r} to boolean")

    def __str__(self) -> str:
        return "BOOLEAN"


class DateType(DataType, type_name="DATE"):
    """Represents a date column (stores datetime.date objects)."""

    _FORMAT = "%Y-%m-%d"

    def validate(self, value: Any) -> date:
        if value is None:
            return None  # type: ignore[return-value]
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return datetime.strptime(value, self._FORMAT).date()
            except ValueError:
                raise ValueError(f"Date must be in YYYY-MM-DD format, got {value!r}")
        raise TypeError(f"Cannot convert {type(value).__name__} to date")

    def to_json(self, value: Any) -> str | None:
        if value is None:
            return None
        return value.isoformat()

    def from_json(self, value: Any) -> date | None:
        if value is None:
            return None
        return datetime.strptime(value, self._FORMAT).date()

    def __str__(self) -> str:
        return "DATE"
