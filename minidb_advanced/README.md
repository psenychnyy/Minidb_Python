# minidb — Mini In-Memory Relational Database Engine

Повністю функціональний міні-рушій реляційної бази даних у пам'яті, реалізований засобами Python OOP.

## Можливості

- **Типи даних**: `INTEGER`, `FLOAT`, `VARCHAR`, `BOOLEAN`, `DATE` з повною валідацією
- **Обмеження**: `NOT NULL`, `UNIQUE`, зовнішні ключі (`FOREIGN KEY`)
- **CRUD**: `insert`, `get_row`, `get_by_id`, `update`, `delete`
- **Delete-policies**: `CASCADE` та `RESTRICT`
- **Query Engine**: метод-ланцюжок, `WHERE`, `ORDER BY`, `LIMIT/OFFSET`, `INNER JOIN`
- **Умови**: `SimpleCondition`, `AndCondition`, `OrCondition`, `NotCondition`, оператор `LIKE`
- **Агрегація**: `COUNT`, `SUM`, `AVG`, `MAX`, `MIN` + `GROUP BY`
- **Транзакції**: атомарні операції з автоматичним rollback через `with db.transaction()`
- **Серіалізація**: збереження / відновлення всього стану БД через JSON

---

## Структура проєкту

```
minidb_advanced/
├── README.md
├── requirements.txt
├── minidb/
│   ├── __init__.py
│   ├── core/
│   │   ├── datatypes.py   # Ієрархія DataType
│   │   ├── column.py      # Column з обмеженнями та FK
│   │   ├── row.py         # Row — dict-like запис
│   │   └── table.py       # Table — CRUD, індекси, CASCADE/RESTRICT
│   ├── query/
│   │   ├── engine.py      # SimpleQuery, JoinedTable, агрегати
│   │   └── conditions.py  # Condition-дерево
│   ├── transaction.py     # Transaction (context manager)
│   └── database.py        # Database — центральна точка доступу
└── examples/
    └── demo_advanced.py   # Повна демонстрація
```

---

## Швидкий старт

```python
from minidb import Database, Column, IntegerType, StringType, FloatType
from minidb import SimpleQuery, COUNT, AVG
from minidb.transaction import TransactionError

# Ініціалізація
db = Database("school_db")

# Створення таблиць
db.create_table("departments", [
    Column("id",   IntegerType(), unique=True, nullable=False),
    Column("name", StringType(),  nullable=False),
])
db.create_table("employees", [
    Column("id",      IntegerType(), unique=True, nullable=False),
    Column("name",    StringType(),  nullable=False),
    Column("dept_id", IntegerType(), references=("departments", "id")),
    Column("salary",  FloatType()),
])

deps = db.get_table("departments")
emps = db.get_table("employees")

deps.insert({"id": 1, "name": "IT"})
emps.insert({"id": 101, "name": "Alice", "dept_id": 1, "salary": 5000.0})

# Запит
results = (
    SimpleQuery(emps)
    .select(["name", "salary"])
    .where("salary", ">=", 4000)
    .order_by("salary", ascending=False)
    .execute()
)

# Агрегація
results = (
    SimpleQuery(emps)
    .select(["dept_id", COUNT("id"), AVG("salary")])
    .group_by("dept_id")
    .execute()
)

# Транзакція з відкатом
try:
    with db.transaction():
        deps.insert({"id": 2, "name": "HR"})
        emps.insert({"id": 200, "name": "Ghost", "dept_id": 99})  # FK error → rollback
except TransactionError:
    print("Відкат виконано")

# Збереження
db.save_to_json("backup.json")
db2 = Database.load_from_json("backup.json")
```

---

## Class Design Decisions

### Ієрархія DataType

`DataType` — абстрактний базовий клас з фабричним методом `from_string()`. Кожен підклас реєструє себе у словнику `DataType._registry` через `__init_subclass__`, передаючи ключове слово `type_name`. Це дозволяє легко додавати нові типи без зміни фабричного методу — достатньо визначити новий підклас.

Кожен тип реалізує:
- `validate(value)` — приводить значення до потрібного типу або кидає `TypeError/ValueError`
- `to_json/from_json` — для коректної серіалізації (особливо `DateType`, де `datetime.date` треба перетворити у рядок ISO)

`StringType` підтримує параметр `max_length` і парсить `VARCHAR(50)` прямо у фабриці.

### Column як центр валідації

Вся логіка перевірки зосереджена у `Column`, а не розкидана по `Table`. `Table` викликає `col.validate()`, `col.check_unique()`, `col.check_foreign_key()` — це принцип єдиної відповідальності (SRP). `Column` також містить метадані для серіалізації (`to_dict` / `from_dict`).

### Row як dict-обгортка

`Row` не успадковує `dict` навмисно — щоб уникнути небажаного успадкування методів (`pop`, `update` тощо), які могли б обійти валідацію. Натомість реалізовані лише ті магічні методи, які потрібні: `__getitem__`, `__setitem__`, `__iter__`, `__eq__`. Атрибут `id` зберігається окремо від `_data`.

### Table — координатор з індексами

`Table` підтримує словниковий індекс для кожного `UNIQUE`-стовпця. Це дає O(1) пошук через `get_row()` замість O(n). При `insert/update/delete` індекси оновлюються синхронно. Метод `snapshot()` повертає `copy.deepcopy(self)` — саме це використовує транзакція для rollback.

Метод `_handle_dependents()` реалізує обидві політики: `RESTRICT` (кидає помилку, якщо є залежні рядки) та `CASCADE` (рекурсивно видаляє залежні рядки в інших таблицях через `table.delete(dep_id, policy='CASCADE')`).

### Transaction — rollback через deepcopy

`Transaction.__enter__` робить `deepcopy` усіх таблиць і зберігає знімок у `self._snapshot`. Якщо у блоці `with` виникає будь-який виняток, `__exit__` підмінює `db._tables` знімком і перепідключає `_database`-посилання у відновлених таблицях. Після цього кидається `TransactionError`, що загортає оригінальний виняток.

Перевага `deepcopy` перед журналюванням операцій (WAL) — простота реалізації; недолік — вища вартість пам'яті для великих таблиць. Для навчального проєкту цей підхід оптимальний.

### SimpleQuery та method chaining

`SimpleQuery` зберігає всі параметри у внутрішньому стані та виконує їх лише у `execute()`. Порядок виконання: фільтрація → групування/агрегація → сортування → пагінація → проєкція. Агрегатні функції (`COUNT`, `SUM` тощо) — окремі класи-нащадки `AggregateFunc`, що дозволяє передавати їх у `select()` як звичайні об'єкти.

`Condition` — дерево об'єктів. `SimpleCondition` — листок, `AndCondition`/`OrCondition` — вузли. Оператори `&` і `|` перевизначені так, що умови можна комбінувати природно: `cond1 & cond2 | cond3`.

### JoinedTable через композицію

`JoinedTable` містить посилання на два об'єкти `Table` та будує результат під час конструювання. Колізії імен стовпців вирішуються префіксом `table_name.column_name` лише для тих стовпців, що присутні в обох таблицях. Результат — список `Row`-об'єктів, тому `SimpleQuery` може працювати з `JoinedTable` так само, як з `Table`.
