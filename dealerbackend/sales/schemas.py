"""
DEALERCORE v3.0 — Sales Schemas (Pydantic)
--------------------------------------------
Uses ninja.ModelSchema where possible.
All schemas use camelCase alias for frontend compatibility.
SaleRecord uses custom schema due to embedded payments + computed fields.
"""

from __future__ import annotations

from datetime import datetime, date
from decimal import Decimal
from typing import Literal, Optional, List

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from ninja import Schema, ModelSchema

from sales.models import SaleRecord, CreditPayment

# ─── Shared Config ──────────────────────────────────────────
_CAMEL_CONFIG = ConfigDict(
    alias_generator=to_camel,
    populate_by_name=True,
)


# ─── Model-based Output Schemas ─────────────────────────────

class CreditPaymentOut(ModelSchema):
    """Embedded payment record — auto-generated from CreditPayment model."""

    model_config = _CAMEL_CONFIG

    class Meta:
        model = CreditPayment
        fields = ["id", "amount", "date", "received_by"]


# ─── SaleRecord — custom schema (embedded payments) ────────

class SaleRecordOut(Schema):
    """Full sale record with embedded payments list.
    Uses snake_case fields internally; serialized as camelCase via alias."""

    model_config = _CAMEL_CONFIG

    id: str
    product_id: str
    product_name: str
    quantity: int
    customer_name: str
    customer_phone: str = ""
    is_vehicle: bool = False
    vehicle_number: str = ""
    dsr_id: Optional[str] = None
    dsr_name: str = ""
    selling_price: Decimal
    total_amount: Decimal
    payment_type: Literal["Cash", "Credit"]
    amount_paid: Decimal
    collection_status: Literal["Fully Paid", "Pending", "Partial"]
    due_date: Optional[date] = None
    date: datetime
    payments: List[CreditPaymentOut] = []
    is_closed_with_due: bool = False


# ─── Custom Input Schemas ───────────────────────────────────

class CreateSaleIn(Schema):
    """Create a single sale."""

    model_config = _CAMEL_CONFIG

    product_id: str
    quantity: int
    customer_name: str
    customer_phone: Optional[str] = None
    is_vehicle: Optional[bool] = None
    vehicle_number: Optional[str] = None
    dsr_id: Optional[str] = None
    payment_type: Literal["Cash", "Credit"]
    amount_paid: Optional[Decimal] = None
    due_date: Optional[str] = None  # YYYY-MM-DD string


class BulkSaleRowIn(Schema):
    """One row inside a bulk sale request."""

    model_config = _CAMEL_CONFIG

    product_id: str
    quantity: int
    customer_name: str
    customer_phone: str = ""
    payment_type: Literal["Cash", "Credit"]
    amount_paid: Decimal = Decimal("0")
    due_date: Optional[str] = None


class BulkSaleIn(Schema):
    """Bulk sale request — vehicle_number and dsr_id apply to all rows."""

    model_config = _CAMEL_CONFIG

    vehicle_number: str = ""
    dsr_id: Optional[str] = None
    rows: List[BulkSaleRowIn]


class CollectPaymentIn(Schema):
    """Collect a payment against a credit sale."""

    model_config = _CAMEL_CONFIG

    amount: Decimal
    received_by: str
