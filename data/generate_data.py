"""Generate reproducible synthetic relational CSV datasets for Phase 1."""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent

SEGMENTS = ["Enterprise", "SMB", "Consumer"]
REGIONS = ["North", "South", "West", "East"]
CATEGORIES = ["Electronics", "Software", "Accessories", "Office"]
ORDER_STATUSES = ["Completed", "Returned", "Cancelled", "Pending"]
REFUND_REASONS = [
    "Defective",
    "Wrong Item",
    "Customer Changed Mind",
    "Late Delivery",
]

FIRST_NAMES = [
    "Aarav", "Priya", "Liam", "Emma", "Noah", "Olivia", "Maya", "Ethan",
    "Sophia", "Lucas", "Ananya", "Mason", "Isabella", "Logan", "Zara",
    "Benjamin", "Chloe", "Elijah", "Aria", "James", "Neha", "Daniel",
    "Hannah", "Matthew", "Riya",
]
LAST_NAMES = [
    "Sharma", "Patel", "Smith", "Johnson", "Williams", "Brown", "Jones",
    "Garcia", "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez",
    "Lopez", "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore",
    "Jackson", "Martin", "Lee", "Perez", "Thompson",
]

PRODUCT_CATALOG: list[tuple[str, str, float]] = [
    ("ProBook Laptop 15", "Electronics", 1299.99),
    ("UltraWide Monitor 34", "Electronics", 549.50),
    ("Wireless Noise-Canceling Headphones", "Electronics", 299.00),
    ("4K Webcam Studio", "Electronics", 179.99),
    ("USB-C Docking Station", "Electronics", 219.00),
    ("Smart Conference Speaker", "Electronics", 149.50),
    ("Portable SSD 2TB", "Electronics", 189.00),
    ("Cloud Analytics Suite", "Software", 499.00),
    ("Team Collaboration Pro", "Software", 249.00),
    ("Endpoint Security Shield", "Software", 129.00),
    ("Automated Backup Vault", "Software", 89.00),
    ("Project Tracker Enterprise", "Software", 349.00),
    ("AI SQL Assistant License", "Software", 199.00),
    ("Mechanical Keyboard", "Accessories", 139.99),
    ("Ergonomic Wireless Mouse", "Accessories", 79.99),
    ("Aluminum Laptop Stand", "Accessories", 59.50),
    ("Braided USB-C Cable Pack", "Accessories", 24.99),
    ("Privacy Screen Filter 15", "Accessories", 44.00),
    ("Neoprene Laptop Sleeve", "Accessories", 34.50),
    ("Ergonomic Mesh Chair", "Office", 399.00),
    ("Standing Desk Converter", "Office", 279.00),
    ("LED Desk Lamp", "Office", 64.99),
    ("Acoustic Desk Divider", "Office", 119.00),
    ("Whiteboard Starter Kit", "Office", 49.50),
    ("Modular Cable Organizer", "Office", 29.99),
]


def _write_csv(filename: str, fieldnames: list[str], rows: list[dict]) -> None:
    path = DATA_DIR / filename
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_all(seed: int = 42) -> None:
    """Create customers.csv, products.csv, orders.csv, and refunds.csv."""
    rng = random.Random(seed)

    # 1. customers.csv (50 rows)
    customers: list[dict] = []
    signup_start = date(2023, 1, 1)
    for idx in range(1, 51):
        first = FIRST_NAMES[(idx - 1) % len(FIRST_NAMES)]
        last = LAST_NAMES[((idx - 1) * 3) % len(LAST_NAMES)]
        full_name = f"{first} {last}"
        email = f"{first.lower()}.{last.lower()}{idx}@example.com"
        signup_date = signup_start + timedelta(days=rng.randint(0, 720))
        customers.append(
            {
                "customer_id": f"CUST-{idx:03d}",
                "name": full_name,
                "email": email,
                "segment": rng.choice(SEGMENTS),
                "region": rng.choice(REGIONS),
                "signup_date": signup_date.isoformat(),
            }
        )

    # 2. products.csv (25 rows)
    products: list[dict] = []
    for idx, (name, category, price) in enumerate(PRODUCT_CATALOG, start=1):
        products.append(
            {
                "product_id": f"PROD-{idx:03d}",
                "product_name": name,
                "category": category,
                "unit_price": f"{price:.2f}",
            }
        )

    # 3. orders.csv (200 rows across 2025; leave last 3 customers with 0 orders)
    active_customers = customers[:-3]
    orders: list[dict] = []
    order_start = date(2025, 1, 1)
    status_weights = [0.65, 0.15, 0.10, 0.10]  # Completed, Returned, Cancelled, Pending
    for idx in range(1, 201):
        cust = rng.choice(active_customers)
        prod = rng.choice(products)
        order_date = order_start + timedelta(days=rng.randint(0, 364))
        status = rng.choices(ORDER_STATUSES, weights=status_weights, k=1)[0]
        orders.append(
            {
                "order_id": f"ORD-{idx:04d}",
                "customer_id": cust["customer_id"],
                "product_id": prod["product_id"],
                "quantity": rng.randint(1, 10),
                "order_date": order_date.isoformat(),
                "status": status,
            }
        )

    # 4. refunds.csv (30 rows linked to Returned or Completed orders)
    eligible_orders = [o for o in orders if o["status"] == "Returned"]
    if len(eligible_orders) < 30:
        completed_orders = [o for o in orders if o["status"] == "Completed"]
        eligible_orders.extend(
            rng.sample(completed_orders, k=30 - len(eligible_orders))
        )
    selected_orders = rng.sample(eligible_orders, k=30)

    product_prices = {p["product_id"]: float(p["unit_price"]) for p in products}
    refunds: list[dict] = []
    for idx, order in enumerate(selected_orders, start=1):
        order_total = product_prices[order["product_id"]] * int(order["quantity"])
        # Partial or full refund between 50% and 100% of order total
        refund_ratio = rng.uniform(0.5, 1.0)
        refund_amount = round(order_total * refund_ratio, 2)
        order_dt = date.fromisoformat(order["order_date"])
        refund_dt = min(order_dt + timedelta(days=rng.randint(1, 21)), date(2025, 12, 31))
        refunds.append(
            {
                "refund_id": f"REF-{idx:03d}",
                "order_id": order["order_id"],
                "refund_amount": f"{refund_amount:.2f}",
                "refund_date": refund_dt.isoformat(),
                "reason": rng.choice(REFUND_REASONS),
            }
        )

    _write_csv(
        "customers.csv",
        ["customer_id", "name", "email", "segment", "region", "signup_date"],
        customers,
    )
    _write_csv(
        "products.csv",
        ["product_id", "product_name", "category", "unit_price"],
        products,
    )
    _write_csv(
        "orders.csv",
        ["order_id", "customer_id", "product_id", "quantity", "order_date", "status"],
        orders,
    )
    _write_csv(
        "refunds.csv",
        ["refund_id", "order_id", "refund_amount", "refund_date", "reason"],
        refunds,
    )


if __name__ == "__main__":
    generate_all(seed=42)
    print("Generated customers.csv, products.csv, orders.csv, and refunds.csv in data/")
