"""Seeded clean tables plus controlled defect injection, so detection can be scored."""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

FIRST = ["Asha", "Ravi", "Maria", "Liam", "Noor", "Chen", "Yuki", "Omar", "Sofia", "Arjun",
         "Emma", "Lucas", "Hannah", "Priya", "Tariq", "Elena", "Mateo", "Zara", "Ivan", "Mei"]
LAST = ["Nair", "Kumar", "Garcia", "Smith", "Khan", "Wang", "Sato", "Ali", "Rossi", "Menon",
        "Brown", "Silva", "Meyer", "Shah", "Haddad", "Petrova", "Lopez", "Ahmed", "Ivanov", "Lin"]
COUNTRIES = ["IN", "GB", "US", "AE", "DE"]
STATUSES = ["placed", "shipped", "delivered", "cancelled"]
AS_OF = date(2026, 1, 1)


def _d(rng: random.Random, start: date, end: date) -> str:
    return (start + timedelta(days=rng.randrange((end - start).days))).isoformat()


def clean_tables(n_customers: int = 500, n_orders: int = 2000, seed: int = 11) -> dict[str, list[dict]]:
    rng = random.Random(seed)
    customers = []
    for i in range(n_customers):
        f, l = rng.choice(FIRST), rng.choice(LAST)
        customers.append({"customer_id": f"C{i + 1:05d}", "name": f"{f} {l}",
                          "email": f"{f.lower()}.{l.lower()}{i}@example.com",
                          "country": rng.choice(COUNTRIES),
                          "signup_date": _d(rng, date(2022, 1, 1), date(2025, 12, 1))})
    orders = []
    for i in range(n_orders):
        orders.append({"order_id": f"O{i + 1:06d}",
                       "customer_id": rng.choice(customers)["customer_id"],
                       "amount": f"{rng.uniform(5, 500):.2f}", "status": rng.choice(STATUSES),
                       "order_date": _d(rng, date(2024, 1, 1), date(2025, 12, 31))})
    return {"customers": customers, "orders": orders}


def inject_defects(tables: dict[str, list[dict]], rate: float = 0.02, seed: int = 5):
    """Return (dirty_tables, truth) where truth maps defect name -> (table, set of row indexes).

    Defects hit disjoint rows. Duplicates are appended copies of untouched rows, so the
    'later occurrence' is always the injected one.
    """
    rng = random.Random(seed)
    t = {name: [dict(r) for r in rows] for name, rows in tables.items()}
    truth: dict[str, tuple[str, set[int]]] = {}
    taken = {name: set() for name in t}

    def pick(table: str, k: int) -> list[int]:
        pool = [i for i in range(len(t[table])) if i not in taken[table]]
        chosen = rng.sample(pool, k)
        taken[table].update(chosen)
        return chosen

    def k_for(table: str) -> int:
        return max(3, round(rate * len(t[table])))

    def mutate(name, table, fn):
        idx = pick(table, k_for(table))
        for i in idx:
            fn(t[table][i])
        truth[name] = (table, set(idx))

    mutate("email_blank", "customers", lambda r: r.update(email=""))
    mutate("email_malformed", "customers",
           lambda r: r.update(email=rng.choice(["no-at-sign.example.com", "user@", "@example.com", "user@nodot"])))
    mutate("country_invalid", "customers", lambda r: r.update(country=rng.choice(["XX", "Narnia", "india"])))
    mutate("signup_in_future", "customers", lambda r: r.update(signup_date=_d(rng, date(2027, 1, 1), date(2030, 1, 1))))
    mutate("name_blank", "customers", lambda r: r.update(name=""))  # no hand-written rule covers this
    mutate("amount_out_of_range", "orders", lambda r: r.update(amount=rng.choice(["-5", "0", "9999999", "abc"])))
    mutate("orphan_customer", "orders", lambda r: r.update(customer_id=f"C9{rng.randint(1000, 9999)}"))
    mutate("status_invalid", "orders", lambda r: r.update(status=rng.choice(["unknown", "lost", "refunded?"])))
    for name, table in (("duplicate_customer", "customers"), ("duplicate_order", "orders")):
        src = pick(table, k_for(table))
        start = len(t[table])
        for i in src:
            t[table].append(dict(t[table][i]))
        truth[name] = (table, set(range(start, len(t[table]))))
    return t, truth


def write_tables(tables: dict[str, list[dict]], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
