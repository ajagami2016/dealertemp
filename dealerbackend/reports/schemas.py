"""
DEALERCORE v3.0 — Reports Schemas (Pydantic)
----------------------------------------------
Response schemas for computed report data.
All data here is aggregated — no database models to derive from.
Kept as plain Ninja Schema (no ModelSchema applicable).
All schemas use camelCase alias for frontend compatibility.
"""

from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from ninja import Schema

# ─── Shared Config ──────────────────────────────────────────
_CAMEL_CONFIG = ConfigDict(
    alias_generator=to_camel,
    populate_by_name=True,
)


# ─── Low Stock ──────────────────────────────────────────────

class LowStockItem(Schema):
    """Product below its minimum stock alert threshold."""

    model_config = _CAMEL_CONFIG

    id: str
    name: str
    stock: int
    min_stock_alert: int
    category: str


# ─── DSR Performance ────────────────────────────────────────

class DsrPerformanceRow(Schema):
    """Aggregated performance metrics for a DSR."""

    model_config = _CAMEL_CONFIG

    id: str
    name: str
    role: str
    parent_dsr_id: Optional[str] = None
    parent_dsr_name: Optional[str] = None
    total_sales: Decimal
    collected: Decimal
    pending: Decimal
    count: int


# ─── Product Performance ─────────────────────────────────────

class ProductPerformanceRow(Schema):
    """Aggregated sales performance for a product."""

    model_config = _CAMEL_CONFIG

    name: str
    quantity: int
    total: Decimal


# ─── Summary Response ──────────────────────────────────────

class SummaryOut(Schema):
    """Complete dashboard summary data."""

    model_config = _CAMEL_CONFIG

    revenue: Decimal
    cogs: Decimal
    gross_profit: Decimal
    credit_pending: Decimal
    credit_collected: Decimal
    low_stock_count: int
    low_stock_items: List[LowStockItem]
    dsr_performance: List[DsrPerformanceRow]
    product_performance: List[ProductPerformanceRow]
    total_sales_count: int
    total_products_count: int


# ─── AI Reconciliation Response ─────────────────────────────

class AiReconciliationOut(Schema):
    """AI-generated reconciliation text (Markdown string)."""

    model_config = _CAMEL_CONFIG

    text: str
