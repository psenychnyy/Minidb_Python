"""
tests/test_query.py

Юніт-тести Query Engine:
  - SimpleQuery: select, where, order_by, limit, offset
  - Умови: SimpleCondition, AndCondition, OrCondition, NotCondition, LIKE
  - Агрегація: COUNT, SUM, AVG, MAX, MIN
  - group_by + агрегація
  - Shortcut-методи: count(), sum(), avg()
  - JoinedTable (INNER JOIN)
"""

import unittest

from minidb import (
    Database, Column,
    IntegerType, StringType, FloatType,
    SimpleQuery, JoinedTable,
    COUNT, SUM, AVG, MAX, MIN,
    SimpleCondition, AndCondition, OrCondition, NotCondition,
)

# Загальна setUp-фабрика
def make_db() -> Database:
    db = Database("query_db")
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
    deps = db.get_table("departments")
    emps = db.get_table("employees")

    deps.insert({"id": 1, "name": "IT"})
    deps.insert({"id": 2, "name": "HR"})
    deps.insert({"id": 3, "name": "Finance"})

    emps.insert({"id": 101, "name": "Alice",   "dept_id": 1, "salary": 5000.0})
    emps.insert({"id": 102, "name": "Bob",     "dept_id": 1, "salary": 4500.0})
    emps.insert({"id": 103, "name": "Carol",   "dept_id": 2, "salary": 3800.0})
    emps.insert({"id": 104, "name": "Dave",    "dept_id": 2, "salary": 4100.0})
    emps.insert({"id": 105, "name": "Eve",     "dept_id": 3, "salary": 6200.0})
    emps.insert({"id": 106, "name": "Annette", "dept_id": 3, "salary": None})

    return db

# 1. SimpleQuery — базовий select / where
class TestSimpleQueryBasic(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.emps = self.db.get_table("employees")

    def test_select_all_returns_all_rows(self):
        results = SimpleQuery(self.emps).execute()
        self.assertEqual(len(results), 6)

    def test_select_specific_columns(self):
        results = SimpleQuery(self.emps).select(["name", "salary"]).execute()
        for r in results:
            self.assertIn("name", r)
            self.assertIn("salary", r)
            self.assertNotIn("dept_id", r)

    def test_where_equal(self):
        results = SimpleQuery(self.emps).where("dept_id", "=", 1).execute()
        self.assertEqual(len(results), 2)
        for r in results:
            self.assertEqual(r["dept_id"], 1)

    def test_where_not_equal(self):
        results = SimpleQuery(self.emps).where("dept_id", "!=", 1).execute()
        self.assertEqual(len(results), 4)

    def test_where_greater_than(self):
        results = SimpleQuery(self.emps).where("salary", ">", 5000.0).execute()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Eve")

    def test_where_greater_equal(self):
        results = SimpleQuery(self.emps).where("salary", ">=", 5000.0).execute()
        self.assertEqual(len(results), 2)

    def test_where_less_than(self):
        results = SimpleQuery(self.emps).where("salary", "<", 4000.0).execute()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Carol")

    def test_where_less_equal(self):
        results = SimpleQuery(self.emps).where("salary", "<=", 4100.0).execute()
        self.assertEqual(len(results), 2)

    def test_where_no_results(self):
        results = SimpleQuery(self.emps).where("salary", ">", 999999).execute()
        self.assertEqual(len(results), 0)

    def test_invalid_operator_raises(self):
        with self.assertRaises(ValueError):
            SimpleQuery(self.emps).where("salary", "BETWEEN", 1000).execute()

# 2. ORDER BY / LIMIT / OFFSET
class TestQueryPagination(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.emps = self.db.get_table("employees")

    def test_order_by_ascending(self):
        results = (
            SimpleQuery(self.emps)
            .where("salary", ">", 0)          # виключаємо NULL
            .select(["name", "salary"])
            .order_by("salary", ascending=True)
            .execute()
        )
        salaries = [r["salary"] for r in results]
        self.assertEqual(salaries, sorted(salaries))

    def test_order_by_descending(self):
        results = (
            SimpleQuery(self.emps)
            .where("salary", ">", 0)
            .select(["name", "salary"])
            .order_by("salary", ascending=False)
            .execute()
        )
        salaries = [r["salary"] for r in results]
        self.assertEqual(salaries, sorted(salaries, reverse=True))

    def test_limit(self):
        results = SimpleQuery(self.emps).limit(2).execute()
        self.assertEqual(len(results), 2)

    def test_offset(self):
        all_results   = SimpleQuery(self.emps).order_by("id").execute()
        offset_results = SimpleQuery(self.emps).order_by("id").offset(2).execute()
        self.assertEqual(len(offset_results), len(all_results) - 2)

    def test_limit_and_offset(self):
        results = (
            SimpleQuery(self.emps)
            .order_by("id")
            .offset(1)
            .limit(2)
            .execute()
        )
        self.assertEqual(len(results), 2)

    def test_limit_larger_than_rows(self):
        results = SimpleQuery(self.emps).limit(1000).execute()
        self.assertEqual(len(results), 6)

    def test_offset_beyond_rows(self):
        results = SimpleQuery(self.emps).offset(1000).execute()
        self.assertEqual(len(results), 0)

# 3. Умови (Condition-дерево)
class TestConditions(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.emps = self.db.get_table("employees")

    def test_simple_condition_matches(self):
        cond = SimpleCondition("dept_id", "=", 1)
        results = SimpleQuery(self.emps).where_condition(cond).execute()
        self.assertEqual(len(results), 2)

    def test_and_condition(self):
        cond = (
            SimpleCondition("dept_id", "=", 1) &
            SimpleCondition("salary", ">", 4600)
        )
        results = SimpleQuery(self.emps).where_condition(cond).execute()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Alice")

    def test_or_condition(self):
        cond = (
            SimpleCondition("dept_id", "=", 1) |
            SimpleCondition("dept_id", "=", 3)
        )
        results = SimpleQuery(self.emps).where_condition(cond).execute()
        dept_ids = {r["dept_id"] for r in results}
        self.assertEqual(dept_ids, {1, 3})

    def test_not_condition(self):
        cond = NotCondition(SimpleCondition("dept_id", "=", 1))
        results = SimpleQuery(self.emps).where_condition(cond).execute()
        for r in results:
            self.assertNotEqual(r["dept_id"], 1)

    def test_combined_and_or(self):
        # (dept=1 AND salary>4000) OR dept=3
        cond = (
            SimpleCondition("dept_id", "=", 1) &
            SimpleCondition("salary", ">", 4000)
        ) | SimpleCondition("dept_id", "=", 3)
        results = SimpleQuery(self.emps).where_condition(cond).execute()
        names = {r["name"] for r in results}
        self.assertIn("Alice", names)
        self.assertIn("Bob",   names)
        self.assertIn("Eve",   names)
        self.assertNotIn("Carol", names)

    def test_like_prefix(self):
        results = (
            SimpleQuery(self.emps)
            .select(["name"])
            .where("name", "LIKE", "A%")
            .execute()
        )
        names = {r["name"] for r in results}
        self.assertIn("Alice",   names)
        self.assertIn("Annette", names)
        self.assertNotIn("Bob",  names)

    def test_like_suffix(self):
        results = (
            SimpleQuery(self.emps)
            .select(["name"])
            .where("name", "LIKE", "%e")
            .execute()
        )
        names = {r["name"] for r in results}
        self.assertIn("Alice", names)
        self.assertIn("Eve",   names)

    def test_like_contains(self):
        results = (
            SimpleQuery(self.emps)
            .select(["name"])
            .where("name", "LIKE", "%ar%")
            .execute()
        )
        names = {r["name"] for r in results}
        self.assertIn("Carol", names)

    def test_like_single_char_wildcard(self):
        results = (
            SimpleQuery(self.emps)
            .select(["name"])
            .where("name", "LIKE", "Bo_")
            .execute()
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Bob")

    def test_and_condition_chaining(self):
        c1 = SimpleCondition("dept_id", "=", 2)
        c2 = SimpleCondition("salary", ">=", 4000)
        combined = AndCondition(c1, c2)
        results = SimpleQuery(self.emps).where_condition(combined).execute()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Dave")

# 4. Агрегація
class TestAggregation(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.emps = self.db.get_table("employees")

    def test_count_all(self):
        result = SimpleQuery(self.emps).count()
        self.assertEqual(result, 6)

    def test_count_non_null(self):
        # salary має один NULL (Annette)
        result = SimpleQuery(self.emps).count("salary")
        self.assertEqual(result, 5)

    def test_sum(self):
        result = SimpleQuery(self.emps).sum("salary")
        self.assertAlmostEqual(result, 5000 + 4500 + 3800 + 4100 + 6200)

    def test_avg(self):
        result = SimpleQuery(self.emps).avg("salary")
        expected = (5000 + 4500 + 3800 + 4100 + 6200) / 5
        self.assertAlmostEqual(result, expected)

    def test_max_aggregate_func(self):
        results = SimpleQuery(self.emps).select([MAX("salary")]).execute()
        self.assertAlmostEqual(results[0]["MAX(salary)"], 6200.0)

    def test_min_aggregate_func(self):
        results = SimpleQuery(self.emps).select([MIN("salary")]).execute()
        self.assertAlmostEqual(results[0]["MIN(salary)"], 3800.0)

    def test_count_aggregate_func(self):
        results = SimpleQuery(self.emps).select([COUNT("id")]).execute()
        self.assertEqual(results[0]["COUNT(id)"], 6)

    def test_sum_aggregate_func(self):
        results = SimpleQuery(self.emps).select([SUM("salary")]).execute()
        self.assertAlmostEqual(results[0]["SUM(salary)"], 23600.0)

    def test_avg_aggregate_func(self):
        results = SimpleQuery(self.emps).select([AVG("salary")]).execute()
        self.assertAlmostEqual(results[0]["AVG(salary)"], 23600.0 / 5)

    def test_sum_empty_result(self):
        result = SimpleQuery(self.emps).where("salary", ">", 999999).sum("salary")
        self.assertIsNone(result)

    def test_avg_empty_result(self):
        result = SimpleQuery(self.emps).where("salary", ">", 999999).avg("salary")
        self.assertIsNone(result)

# 5. GROUP BY + агрегація
class TestGroupBy(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.emps = self.db.get_table("employees")

    def test_group_by_count(self):
        results = (
            SimpleQuery(self.emps)
            .select(["dept_id", COUNT("id")])
            .group_by("dept_id")
            .order_by("dept_id")
            .execute()
        )
        self.assertEqual(len(results), 3)
        counts = {r["dept_id"]: r["COUNT(id)"] for r in results}
        self.assertEqual(counts[1], 2)
        self.assertEqual(counts[2], 2)
        self.assertEqual(counts[3], 2)

    def test_group_by_sum(self):
        results = (
            SimpleQuery(self.emps)
            .select(["dept_id", SUM("salary")])
            .group_by("dept_id")
            .order_by("dept_id")
            .execute()
        )
        sums = {r["dept_id"]: r["SUM(salary)"] for r in results}
        self.assertAlmostEqual(sums[1], 9500.0)
        self.assertAlmostEqual(sums[2], 7900.0)

    def test_group_by_avg(self):
        results = (
            SimpleQuery(self.emps)
            .select(["dept_id", AVG("salary")])
            .group_by("dept_id")
            .execute()
        )
        avgs = {r["dept_id"]: r["AVG(salary)"] for r in results}
        self.assertAlmostEqual(avgs[1], 4750.0)

    def test_group_by_max_min(self):
        results = (
            SimpleQuery(self.emps)
            .select(["dept_id", MAX("salary"), MIN("salary")])
            .group_by("dept_id")
            .execute()
        )
        data = {r["dept_id"]: r for r in results}
        self.assertAlmostEqual(data[1]["MAX(salary)"], 5000.0)
        self.assertAlmostEqual(data[1]["MIN(salary)"], 4500.0)

    def test_group_by_with_where(self):
        # Тільки dept_id = 1 та 2
        results = (
            SimpleQuery(self.emps)
            .where("dept_id", "!=", 3)
            .select(["dept_id", COUNT("id")])
            .group_by("dept_id")
            .execute()
        )
        self.assertEqual(len(results), 2)
        dept_ids = {r["dept_id"] for r in results}
        self.assertNotIn(3, dept_ids)

# 6. JoinedTable (INNER JOIN)
class TestJoinedTable(unittest.TestCase):

    def setUp(self):
        self.db = make_db()
        self.emps = self.db.get_table("employees")
        self.deps = self.db.get_table("departments")

    def test_inner_join_row_count(self):
        joined = JoinedTable(self.emps, self.deps, on=("dept_id", "id"))
        self.assertEqual(len(joined), 6)  # всі 6 employees мають valid dept_id

    def test_inner_join_excludes_unmatched(self):
        """Якщо employee без dept_id — не потрапляє у join."""
        # Додаємо dept=4 без employees
        self.deps.insert({"id": 4, "name": "Legal"})
        joined = JoinedTable(self.emps, self.deps, on=("dept_id", "id"))
        # Legal не має employees → join не збільшується
        self.assertEqual(len(joined), 6)

    def test_join_prefixes_ambiguous_columns(self):
        """Стовпці 'name' та 'id' є в обох таблицях → мають бути з префіксом."""
        joined = JoinedTable(self.emps, self.deps, on=("dept_id", "id"))
        first = list(joined)[0]
        self.assertIn("employees.name", first)
        self.assertIn("departments.name", first)

    def test_join_query_filter(self):
        joined = JoinedTable(self.emps, self.deps, on=("dept_id", "id"))
        results = (
            SimpleQuery(joined)
            .where("departments.name", "=", "IT")
            .execute()
        )
        self.assertEqual(len(results), 2)

    def test_join_query_select(self):
        joined = JoinedTable(self.emps, self.deps, on=("dept_id", "id"))
        results = (
            SimpleQuery(joined)
            .select(["employees.name", "departments.name"])
            .order_by("employees.name")
            .execute()
        )
        self.assertEqual(len(results), 6)
        for r in results:
            self.assertIn("employees.name", r)
            self.assertIn("departments.name", r)

    def test_join_order_by(self):
        joined = JoinedTable(self.emps, self.deps, on=("dept_id", "id"))
        results = (
            SimpleQuery(joined)
            .select(["employees.name", "salary"])
            .where("salary", ">", 0)
            .order_by("salary", ascending=False)
            .execute()
        )
        salaries = [r["salary"] for r in results]
        self.assertEqual(salaries, sorted(salaries, reverse=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
