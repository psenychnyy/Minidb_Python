"""
tests/test_integrity.py

Юніт-тести цілісності даних:
  - Типи даних (validate / from_string)
  - Column-обмеження (NOT NULL, UNIQUE, FK)
  - CRUD-операції таблиці
  - DELETE CASCADE / RESTRICT
  - Транзакції (commit та rollback)
  - JSON-серіалізація
"""

import unittest
import tempfile
import os
from datetime import date

from minidb import (
    Database, Column,
    IntegerType, StringType, FloatType, BooleanType, DateType,
    DataType, TransactionError,
)

# Допоміжна фабрика — створює просту БД з двома таблицями
def make_db() -> Database:
    """Повертає Database з таблицями departments та employees."""
    db = Database("test_db")
    db.create_table("departments", [
        Column("id",   IntegerType(), unique=True, nullable=False),
        Column("name", StringType(),  nullable=False),
    ])
    db.create_table("employees", [
        Column("id",      IntegerType(), unique=True, nullable=False),
        Column("name",    StringType(),  nullable=False),
        Column("dept_id", IntegerType(), references=("departments", "id")),
        Column("salary",  FloatType(),   nullable=True),
    ])
    return db


# 1. Типи даних
class TestDataTypes(unittest.TestCase):
    """Перевірка валідації та фабричного методу кожного типу."""

    # IntegerType
    def test_integer_valid(self):
        self.assertEqual(IntegerType().validate(42), 42)

    def test_integer_coerce_from_string(self):
        self.assertEqual(IntegerType().validate("7"), 7)

    def test_integer_rejects_float_string(self):
        with self.assertRaises(TypeError):
            IntegerType().validate("3.14")

    def test_integer_none_returns_none(self):
        self.assertIsNone(IntegerType().validate(None))

    # FloatType
    def test_float_valid(self):
        self.assertAlmostEqual(FloatType().validate("3.14"), 3.14)

    def test_float_rejects_text(self):
        with self.assertRaises(TypeError):
            FloatType().validate("abc")

    # StringType
    def test_string_valid(self):
        self.assertEqual(StringType().validate(123), "123")

    def test_string_max_length_ok(self):
        self.assertEqual(StringType(5).validate("hello"), "hello")

    def test_string_max_length_exceeded(self):
        with self.assertRaises(ValueError):
            StringType(3).validate("toolong")

    # BooleanType
    def test_boolean_true_values(self):
        for v in [True, 1, "true", "yes", "1", "on"]:
            self.assertTrue(BooleanType().validate(v), msg=f"Failed for {v!r}")

    def test_boolean_false_values(self):
        for v in [False, 0, "false", "no", "0", "off"]:
            self.assertFalse(BooleanType().validate(v), msg=f"Failed for {v!r}")

    def test_boolean_rejects_invalid(self):
        with self.assertRaises(TypeError):
            BooleanType().validate("maybe")

    # DateType
    def test_date_from_string(self):
        self.assertEqual(DateType().validate("2024-01-15"), date(2024, 1, 15))

    def test_date_from_date_object(self):
        d = date(2023, 6, 1)
        self.assertEqual(DateType().validate(d), d)

    def test_date_wrong_format(self):
        with self.assertRaises(ValueError):
            DateType().validate("15-01-2024")

    def test_date_to_json_and_back(self):
        dt = DateType()
        d = date(2024, 3, 10)
        json_val = dt.to_json(d)
        self.assertEqual(json_val, "2024-03-10")
        self.assertEqual(dt.from_json(json_val), d)

    # DataType.from_string factory
    def test_from_string_integer(self):
        self.assertIsInstance(DataType.from_string("INTEGER"), IntegerType)

    def test_from_string_varchar_with_param(self):
        t = DataType.from_string("VARCHAR(50)")
        self.assertIsInstance(t, StringType)
        self.assertEqual(t.max_length, 50)

    def test_from_string_unknown_raises(self):
        with self.assertRaises(ValueError):
            DataType.from_string("JSONB")

# 2. Обмеження Column
class TestColumnConstraints(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.deps = self.db.get_table("departments")
        self.emps = self.db.get_table("employees")
        self.deps.insert({"id": 1, "name": "IT"})

    # NOT NULL
    def test_not_null_violation(self):
        with self.assertRaises(ValueError):
            self.emps.insert({"id": 1, "name": None, "dept_id": 1})

    def test_nullable_column_accepts_none(self):
        row = self.emps.insert({"id": 1, "name": "Alice", "dept_id": 1, "salary": None})
        self.assertIsNone(row["salary"])

    # UNIQUE
    def test_unique_violation_on_insert(self):
        self.deps.insert({"id": 2, "name": "HR"})
        with self.assertRaises(ValueError):
            self.deps.insert({"id": 2, "name": "Duplicate"})

    def test_unique_ok_different_values(self):
        self.deps.insert({"id": 2, "name": "HR"})
        self.assertEqual(len(self.deps), 2)

    # Foreign key
    def test_fk_violation_on_insert(self):
        with self.assertRaises(ValueError):
            self.emps.insert({"id": 1, "name": "Ghost", "dept_id": 99})

    def test_fk_ok_existing_reference(self):
        row = self.emps.insert({"id": 1, "name": "Alice", "dept_id": 1})
        self.assertEqual(row["dept_id"], 1)

    def test_fk_allows_null(self):
        row = self.emps.insert({"id": 2, "name": "Bob", "dept_id": None})
        self.assertIsNone(row["dept_id"])

    # Type error
    def test_type_error_on_insert(self):
        with self.assertRaises(TypeError):
            self.deps.insert({"id": "not_int", "name": "X"})

# 3. CRUD-операції
class TestCRUD(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.deps = self.db.get_table("departments")
        self.deps.insert({"id": 1, "name": "IT"})
        self.deps.insert({"id": 2, "name": "HR"})

    def test_insert_returns_row(self):
        row = self.deps.insert({"id": 3, "name": "Legal"})
        self.assertEqual(row["id"], 3)
        self.assertEqual(row["name"], "Legal")

    def test_get_by_id(self):
        row = self.deps.get_by_id(1)
        self.assertEqual(row["name"], "IT")

    def test_get_by_id_missing(self):
        self.assertIsNone(self.deps.get_by_id(999))

    def test_get_row_by_unique_column(self):
        row = self.deps.get_row("id", 2)
        self.assertEqual(row["name"], "HR")

    def test_get_row_missing(self):
        self.assertIsNone(self.deps.get_row("id", 777))

    def test_update_changes_value(self):
        self.deps.update(1, {"name": "Information Technology"})
        row = self.deps.get_by_id(1)
        self.assertEqual(row["name"], "Information Technology")

    def test_update_missing_row_raises(self):
        with self.assertRaises(KeyError):
            self.deps.update(999, {"name": "X"})

    def test_update_unique_violation(self):
        with self.assertRaises(ValueError):
            self.deps.update(1, {"id": 2})  # id=2 вже існує

    def test_delete_removes_row(self):
        self.deps.insert({"id": 3, "name": "Temp"})
        self.deps.delete(3)
        self.assertIsNone(self.deps.get_by_id(3))

    def test_delete_missing_raises(self):
        with self.assertRaises(KeyError):
            self.deps.delete(999)

    def test_len(self):
        self.assertEqual(len(self.deps), 2)

    def test_iter(self):
        names = [row["name"] for row in self.deps]
        self.assertIn("IT", names)
        self.assertIn("HR", names)

    def test_auto_id_increments(self):
        r1 = self.deps.insert({"id": 10, "name": "A"})
        r2 = self.deps.insert({"id": 11, "name": "B"})
        self.assertNotEqual(r1.id, r2.id)

# 4. DELETE CASCADE / RESTRICT
class TestDeletePolicies(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.deps = self.db.get_table("departments")
        self.emps = self.db.get_table("employees")
        self.deps.insert({"id": 1, "name": "IT"})
        self.emps.insert({"id": 101, "name": "Alice", "dept_id": 1})
        self.emps.insert({"id": 102, "name": "Bob",   "dept_id": 1})

    def test_restrict_blocks_delete_with_dependents(self):
        with self.assertRaises(ValueError):
            self.deps.delete(1, policy="RESTRICT")

    def test_restrict_allows_delete_without_dependents(self):
        self.deps.insert({"id": 2, "name": "Empty"})
        self.deps.delete(2, policy="RESTRICT")
        self.assertIsNone(self.deps.get_by_id(2))

    def test_cascade_deletes_parent_and_children(self):
        self.deps.delete(1, policy="CASCADE")
        self.assertIsNone(self.deps.get_by_id(1))
        self.assertEqual(len(self.emps), 0)

    def test_cascade_only_removes_related_children(self):
        self.deps.insert({"id": 2, "name": "HR"})
        self.emps.insert({"id": 103, "name": "Carol", "dept_id": 2})
        self.deps.delete(1, policy="CASCADE")
        # Carol (dept_id=2) має залишитись
        self.assertEqual(len(self.emps), 1)
        self.assertEqual(self.emps.get_by_id(3)["name"], "Carol")

# 5. Транзакції
class TestTransactions(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.deps = self.db.get_table("departments")
        self.emps = self.db.get_table("employees")
        self.deps.insert({"id": 1, "name": "IT"})

    def _refresh(self):
        """Оновити локальні посилання після rollback."""
        self.deps = self.db.get_table("departments")
        self.emps = self.db.get_table("employees")

    def test_successful_commit(self):
        with self.db.transaction():
            self.deps.insert({"id": 2, "name": "HR"})
        self._refresh()
        self.assertEqual(len(self.deps), 2)

    def test_rollback_on_exception(self):
        count_before = len(self.deps)
        try:
            with self.db.transaction():
                self.deps.insert({"id": 2, "name": "HR"})
                raise RuntimeError("Simulated error")
        except TransactionError:
            pass
        self._refresh()
        self.assertEqual(len(self.deps), count_before)

    def test_rollback_on_fk_violation(self):
        count_before = len(self.emps)
        try:
            with self.db.transaction():
                self.deps.insert({"id": 2, "name": "HR"})
                # dept_id=99 не існує → FK error
                self.emps.insert({"id": 1, "name": "Ghost", "dept_id": 99})
        except TransactionError:
            pass
        self._refresh()
        # Обидві таблиці мають повернутись до стану до транзакції
        self.assertEqual(len(self.deps), 1)
        self.assertEqual(len(self.emps), count_before)

    def test_rollback_raises_transaction_error(self):
        with self.assertRaises(TransactionError):
            with self.db.transaction():
                raise ValueError("Boom")

    def test_transaction_error_wraps_original(self):
        try:
            with self.db.transaction():
                raise ValueError("original")
        except TransactionError as e:
            self.assertIsInstance(e.__cause__, ValueError)
            self.assertIn("original", str(e.__cause__))

    def test_nested_changes_are_atomic(self):
        """Якщо перша вставка OK, але друга — ні, обидві скасовуються."""
        try:
            with self.db.transaction():
                self.deps.insert({"id": 2, "name": "HR"})
                self.deps.insert({"id": 2, "name": "Duplicate"})  # UNIQUE violation
        except TransactionError:
            pass
        self._refresh()
        self.assertEqual(len(self.deps), 1)  # тільки початковий IT

# 6. JSON-серіалізація
class TestJSONSerialization(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        deps = self.db.get_table("departments")
        emps = self.db.get_table("employees")
        deps.insert({"id": 1, "name": "IT"})
        emps.insert({"id": 101, "name": "Alice", "dept_id": 1, "salary": 5000.0})

        # Таблиця з датою
        self.db.create_table("events", [
            Column("id",       IntegerType(), unique=True, nullable=False),
            Column("title",    StringType(),  nullable=False),
            Column("event_dt", DateType(),    nullable=True),
        ])
        self.db.get_table("events").insert(
            {"id": 1, "title": "Kickoff", "event_dt": "2024-05-01"}
        )

    def _roundtrip(self) -> Database:
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name
        try:
            self.db.save_to_json(path)
            return Database.load_from_json(path)
        finally:
            os.unlink(path)

    def test_table_names_preserved(self):
        db2 = self._roundtrip()
        self.assertIn("departments", db2.table_names)
        self.assertIn("employees", db2.table_names)

    def test_row_count_preserved(self):
        db2 = self._roundtrip()
        self.assertEqual(len(db2.get_table("departments")), 1)
        self.assertEqual(len(db2.get_table("employees")), 1)

    def test_values_preserved(self):
        db2 = self._roundtrip()
        alice = db2.get_table("employees").get_row("name", "Alice")
        self.assertEqual(alice["salary"], 5000.0)
        self.assertEqual(alice["dept_id"], 1)

    def test_date_type_preserved(self):
        db2 = self._roundtrip()
        ev = db2.get_table("events").get_by_id(1)
        self.assertIsInstance(ev["event_dt"], date)
        self.assertEqual(ev["event_dt"], date(2024, 5, 1))

    def test_fk_still_works_after_load(self):
        db2 = self._roundtrip()
        emps = db2.get_table("employees")
        with self.assertRaises(ValueError):
            emps.insert({"id": 999, "name": "X", "dept_id": 99})

    def test_next_id_preserved(self):
        """Після завантаження нові рядки не дублюють існуючі id."""
        db2 = self._roundtrip()
        deps2 = db2.get_table("departments")
        new_row = deps2.insert({"id": 2, "name": "HR"})
        # Перевіряємо, що внутрішній _next_id не збігається з id=1
        all_internal_ids = [r.id for r in deps2]
        self.assertEqual(len(set(all_internal_ids)), len(all_internal_ids))


if __name__ == "__main__":
    unittest.main(verbosity=2)
