"""
demo_advanced.py — повна демонстрація можливостей minidb.

Охоплює:
  1. Створення БД, таблиць і стовпців з обмеженнями
  2. INSERT / SELECT / UPDATE / DELETE
  3. Перевірку всіх типів даних (INTEGER, VARCHAR, FLOAT, BOOLEAN, DATE)
  4. Зовнішні ключі (FK) та NOT NULL / UNIQUE
  5. INNER JOIN через JoinedTable
  6. SimpleQuery: WHERE, ORDER BY, LIMIT/OFFSET, метод-ланцюжок
  7. Умови: SimpleCondition, AndCondition, OrCondition
  8. Агрегація: group_by + COUNT/SUM/AVG/MAX/MIN
  9. Транзакція з успішним commit
 10. Транзакція з rollback (відкат через некоректний FK)
 11. Збереження / відновлення JSON
 12. CASCADE delete
"""

import sys
import os

# Щоб запускати скрипт напряму: python examples/demo_advanced.py
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from minidb import (
    Database, Column,
    IntegerType, StringType, FloatType, BooleanType, DateType,
    SimpleQuery, JoinedTable,
    COUNT, SUM, AVG, MAX, MIN,
    SimpleCondition, AndCondition, OrCondition,
    TransactionError,
)

# Допоміжні функції виводу
def header(title: str) -> None:
    print(f"\n{'═' * 60}")
    print(f"  {title}")
    print('═' * 60)


def show(label: str, value) -> None:
    print(f"  {label}: {value}")

# 1. Ініціалізація БД
header("1. Ініціалізація бази даних 'school_db'")

db = Database("school_db")
show("Створено", db)

# 2. Таблиця departments
header("2. Таблиця 'departments'")

db.create_table("departments", [
    Column("id",   IntegerType(), unique=True, nullable=False),
    Column("name", StringType(),  nullable=False),
    Column("budget", FloatType(), nullable=True),
    Column("active", BooleanType(), nullable=False),
])

deps = db.get_table("departments")
deps.insert({"id": 1, "name": "IT",       "budget": 150_000.0, "active": True})
deps.insert({"id": 2, "name": "HR",       "budget":  80_000.0, "active": True})
deps.insert({"id": 3, "name": "Finance",  "budget": 200_000.0, "active": False})

show("Рядків у departments", len(deps))
for row in deps:
    print(f"    {dict(row.items())}")

# 3. Таблиця employees (з FK на departments)
header("3. Таблиця 'employees' (з FK dept_id -> departments.id)")

db.create_table("employees", [
    Column("id",      IntegerType(), unique=True, nullable=False),
    Column("name",    StringType(),  nullable=False),
    Column("dept_id", IntegerType(), references=("departments", "id")),
    Column("salary",  FloatType(),   nullable=True),
    Column("hired",   DateType(),    nullable=True),
])

emps = db.get_table("employees")
emps.insert({"id": 101, "name": "Alice",   "dept_id": 1, "salary": 5_000.0, "hired": "2022-03-15"})
emps.insert({"id": 102, "name": "Bob",     "dept_id": 1, "salary": 4_500.0, "hired": "2021-07-01"})
emps.insert({"id": 103, "name": "Carol",   "dept_id": 2, "salary": 3_800.0, "hired": "2023-01-10"})
emps.insert({"id": 104, "name": "Dave",    "dept_id": 2, "salary": 4_100.0, "hired": "2020-11-20"})
emps.insert({"id": 105, "name": "Eve",     "dept_id": 3, "salary": 6_200.0, "hired": "2019-05-30"})

show("Рядків у employees", len(emps))


# 4. Перевірка обмежень
header("4. Перевірка обмежень")

# 4a. UNIQUE violation
try:
    emps.insert({"id": 101, "name": "Duplicate", "dept_id": 1, "salary": 0})
except ValueError as e:
    show("UNIQUE error (очікується)", e)

# 4b. FK violation
try:
    emps.insert({"id": 999, "name": "Ghost", "dept_id": 99, "salary": 0})
except ValueError as e:
    show("FK error (очікується)", e)

# 4c. NOT NULL violation
try:
    emps.insert({"id": 200, "name": None, "dept_id": 1, "salary": 0})
except ValueError as e:
    show("NOT NULL error (очікується)", e)

# 4d. Type error
try:
    emps.insert({"id": "abc", "name": "X", "dept_id": 1, "salary": 0})
except TypeError as e:
    show("TYPE error (очікується)", e)

# 5. Запит SimpleQuery — базовий select + WHERE

header("5. SimpleQuery — WHERE salary >= 4500, ORDER BY salary DESC")

results = (
    SimpleQuery(emps)
    .select(["id", "name", "salary"])
    .where("salary", ">=", 4_500.0)
    .order_by("salary", ascending=False)
    .execute()
)
for r in results:
    print(f"    {r.to_dict()}")

# 6. LIKE оператор

header("6. LIKE — name LIKE 'A%'")

results = (
    SimpleQuery(emps)
    .select(["id", "name", "salary"])
    .where("name", "LIKE", "A%")
    .execute()
)
for r in results:
    print(f"    {r.to_dict()}")

# 7. AndCondition / OrCondition (складні умови)
header("7. Складні умови: (dept_id=1 AND salary>4000) OR dept_id=3")

cond = (
    SimpleCondition("dept_id", "=", 1) & SimpleCondition("salary", ">", 4_000.0)
) | SimpleCondition("dept_id", "=", 3)

results = SimpleQuery(emps).where_condition(cond).select(["name", "dept_id", "salary"]).execute()
for r in results:
    print(f"    {r.to_dict()}")

# 8. LIMIT / OFFSET
header("8. LIMIT 2, OFFSET 1 (сортування за salary ASC)")

results = (
    SimpleQuery(emps)
    .order_by("salary", ascending=True)
    .limit(2)
    .offset(1)
    .execute()
)
for r in results:
    print(f"    {r.to_dict()}")

# 9. Агрегація — GROUP BY + COUNT / SUM / AVG
header("9. Агрегація: GROUP BY dept_id — COUNT(id), SUM(salary), AVG(salary)")

results = (
    SimpleQuery(emps)
    .select(["dept_id", COUNT("id"), SUM("salary"), AVG("salary"), MAX("salary"), MIN("salary")])
    .group_by("dept_id")
    .order_by("dept_id")
    .execute()
)
for r in results:
    data = r.to_dict()
    print(f"    dept_id={data['dept_id']}  count={data['COUNT(id)']}  "
          f"sum={data['SUM(salary)']:.1f}  avg={data['AVG(salary)']:.1f}  "
          f"max={data['MAX(salary)']:.1f}  min={data['MIN(salary)']:.1f}")

# 10. Зручні агрегатні методи (shortcut)

header("10. Shortcut-агрегати: count / sum / avg")

q = SimpleQuery(emps).where("dept_id", "=", 1)
show("count(dept_id=1)", q.count())
show("sum(salary, dept_id=1)", q.sum("salary"))
show("avg(salary, dept_id=1)", q.avg("salary"))

# 11. UPDATE
header("11. UPDATE: підвищення зарплати Alice (id=1) на 1000")

alice_before = emps.get_by_id(1)
show("Alice до", dict(alice_before.items()))
emps.update(1, {"salary": alice_before["salary"] + 1_000})
alice_after = emps.get_by_id(1)
show("Alice після", dict(alice_after.items()))

# 12. INNER JOIN
header("12. INNER JOIN employees ⋈ departments (on dept_id = id)")

joined = JoinedTable(emps, deps, on=("dept_id", "id"))
show("Рядків у joined", len(joined))

results = (
    SimpleQuery(joined)
    .select(["employees.name", "departments.name", "salary"])
    .order_by("salary", ascending=False)
    .execute()
)
for r in results:
    print(f"    {r.to_dict()}")

# 13. Транзакція — успішний commit
header("13. Транзакція: успішний commit")

count_before = len(deps)
with db.transaction():
    deps.insert({"id": 4, "name": "Legal", "budget": 50_000.0, "active": True})
    emps.insert({"id": 106, "name": "Frank", "dept_id": 4, "salary": 4_000.0, "hired": None})

show("departments після commit", len(deps))
show("employees після commit", len(emps))

# 14. Транзакція — rollback (некоректний FK)
header("14. Транзакція: rollback через FK-помилку")

count_deps_before = len(deps)
count_emps_before = len(emps)

try:
    with db.transaction():
        deps.insert({"id": 5, "name": "Marketing", "budget": 70_000.0, "active": True})
        # dept_id=99 не існує → FK error → відкат
        emps.insert({"id": 200, "name": "Hacker", "dept_id": 99, "salary": 1.0, "hired": None})
except TransactionError as e:
    show("TransactionError (очікується)", e)

# Після rollback посилання на таблиці відновлені всередині db,
# тому отримуємо їх заново
deps = db.get_table("departments")
emps = db.get_table("employees")

show("departments після rollback", len(deps))
show("employees після rollback",  len(emps))
assert len(deps) == count_deps_before, "Rollback не спрацював для departments!"
assert len(emps) == count_emps_before, "Rollback не спрацював для employees!"
print("  ✓ Rollback успішний — стан відновлено")


# 15. DELETE RESTRICT
header("15. DELETE RESTRICT: неможливо видалити dept, на який є FK")

try:
    deps.delete(1, policy="RESTRICT")
except ValueError as e:
    show("RESTRICT error (очікується)", e)

# 16. DELETE CASCADE
header("16. DELETE CASCADE: видалення dept=4 разом із підлеглими")

emps_before = len(emps)
show("employees до CASCADE", emps_before)

deps.delete(4, policy="CASCADE")

show("departments після CASCADE", len(deps))
show("employees після CASCADE (мало зменшитись)", len(emps))
assert len(emps) < emps_before, "CASCADE не видалив залежні рядки!"
print("  ✓ CASCADE видалив dept=4 та Frank")

# 17. Серіалізація JSON
header("17. Збереження / завантаження JSON")

import tempfile, os

with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
    tmp_path = f.name

try:
    db.save_to_json(tmp_path)
    show("Збережено до", tmp_path)

    db2 = Database.load_from_json(tmp_path)
    show("Завантажено DB", db2)
    show("Таблиці", db2.table_names)
    show("Рядків у employees", len(db2.get_table("employees")))
    show("Рядків у departments", len(db2.get_table("departments")))

    # Перевірка типів після відновлення
    alice = db2.get_table("employees").get_row("name", "Alice")
    show("Alice.hired (date)", type(alice["hired"]).__name__ + " → " + str(alice["hired"]))
    print("  ✓ JSON збереження/відновлення успішне")
finally:
    os.unlink(tmp_path)

# 18. DataType.from_string factory
header("18. DataType.from_string — фабричний метод")

from minidb.core.datatypes import DataType

for type_str in ["INTEGER", "FLOAT", "BOOLEAN", "DATE", "VARCHAR", "VARCHAR(100)", "TEXT"]:
    t = DataType.from_string(type_str)
    show(f"  from_string({type_str!r})", t)

# Завершення
header("Демонстрацію завершено")
