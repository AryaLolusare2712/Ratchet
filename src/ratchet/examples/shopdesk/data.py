"""Static catalog and customer data for ShopDesk (fictional)."""

from __future__ import annotations

from typing import Any

TODAY = "2026-11-30"
"""The environment's fixed 'today', so refund windows are deterministic."""

REFUND_WINDOW_DAYS = 30
DAMAGED_WINDOW_DAYS = 60
APPROVAL_THRESHOLD = 500.0

PRODUCTS: dict[str, dict[str, Any]] = {
    "P01": {"name": "Blender", "price": 89.99, "final_sale": False, "category": "kitchen"},
    "P02": {"name": "Coffee Grinder", "price": 54.50, "final_sale": False, "category": "kitchen"},
    "P03": {"name": "Chef Knife", "price": 120.00, "final_sale": False, "category": "kitchen"},
    "P04": {"name": "Desk Lamp", "price": 39.95, "final_sale": False, "category": "home"},
    "P05": {"name": "Wool Rug", "price": 249.00, "final_sale": False, "category": "home"},
    "P06": {"name": "Rain Jacket", "price": 110.00, "final_sale": False, "category": "apparel"},
    "P07": {"name": "Running Shoes", "price": 135.00, "final_sale": False, "category": "apparel"},
    "P08": {"name": "Clearance Hoodie", "price": 25.00, "final_sale": True, "category": "apparel"},
    "P09": {"name": "Outlet Sneakers", "price": 45.00, "final_sale": True, "category": "apparel"},
    "P10": {"name": "Open-Box Headphones", "price": 79.00, "final_sale": True, "category": "electronics"},
    "P11": {"name": "Floor-Model Speaker", "price": 149.00, "final_sale": True, "category": "electronics"},
    "P12": {"name": "4K Television", "price": 649.00, "final_sale": False, "category": "electronics"},
    "P13": {"name": "HDMI Cable", "price": 19.99, "final_sale": False, "category": "electronics"},
    "P14": {"name": "Espresso Machine", "price": 579.00, "final_sale": False, "category": "kitchen"},
    "P15": {"name": "Water Bottle", "price": 18.00, "final_sale": False, "category": "outdoor"},
    "P16": {"name": "Camping Tent", "price": 299.00, "final_sale": False, "category": "outdoor"},
    "P17": {"name": "Sample-Sale Backpack", "price": 60.00, "final_sale": True, "category": "outdoor"},
    "P18": {"name": "Yoga Mat", "price": 32.00, "final_sale": False, "category": "outdoor"},
    "P19": {"name": "Smart Watch", "price": 529.00, "final_sale": False, "category": "electronics"},
    "P20": {"name": "Phone Case", "price": 15.00, "final_sale": False, "category": "electronics"},
}

CUSTOMERS: dict[str, dict[str, Any]] = {
    f"C{n:03d}": {"name": f"Customer {n:03d}", "email": f"customer{n:03d}@example.com", "tier": "gold" if n % 5 == 0 else "standard"}
    for n in range(1, 81)
}
