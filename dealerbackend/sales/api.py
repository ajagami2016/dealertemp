"""
DEALERCORE v3.0 — Sales API Controller
-----------------------------------------
Class-based controller using django-ninja-extra.

IMPORTANT: Literal paths (e.g. "bulk") MUST be registered BEFORE
parameterized paths (e.g. "{sale_id}") to avoid route conflicts.
Django Ninja matches URL patterns first, then checks HTTP method.

Route registration order matters ACROSS all HTTP methods:
  1. Literal sub-paths first (POST, GET, etc.)
  2. Parameterized paths last

Endpoints:
  GET    /api/sales                   → list all sales
  POST   /api/sales                   → create a single sale
  POST   /api/sales/bulk              → create multiple sales at once
  GET    /api/sales/{id}              → get a single sale
  POST   /api/sales/{id}/collect      → collect payment on a credit sale
  POST   /api/sales/{id}/close-with-due → close a sale with outstanding due
"""

from datetime import datetime, date
from decimal import Decimal

from django.db.models import F, Max

from ninja_extra import api_controller, route
from ninja.errors import HttpError

from dealercore.async_db import aatomic, async_aggregate, async_exists

from inventory.models import Product
from dsr.models import DSR
from sales.models import SaleRecord, CreditPayment
from sales.schemas import (
    BulkSaleIn,
    CollectPaymentIn,
    CreateSaleIn,
    SaleRecordOut,
    CreditPaymentOut,
)


@api_controller("/sales", tags=["Sales"])
class SalesController:

    @route.get("", response=list[SaleRecordOut], summary="List all sales")
    async def list_sales(self, limit: int = 100, offset: int = 0):
        """Return all sales ordered by date descending."""
        return await self._list_sales_qs(limit, offset)

    # ─── Literal POST sub-paths MUST come before {sale_id} parameterized route ──
    # Otherwise /api/sales/bulk would be matched by GET {sale_id} and return
    # 405 Method Not Allowed for POST requests.

    @route.post("", response=SaleRecordOut, summary="Create a sale")
    async def create_sale(self, payload: CreateSaleIn):
        """Create a single sale. Decreases product stock, handles cash/credit logic."""
        async with aatomic():
            return await self._process_single_sale(payload)

    @route.post("bulk", response=list[SaleRecordOut], summary="Create bulk sales")
    async def create_bulk_sales(self, payload: BulkSaleIn):
        """Create multiple sales in one transaction. Shares vehicle_number and dsr_id."""
        async with aatomic():
            results = []
            for row in payload.rows:
                sale_data = CreateSaleIn(
                    product_id=row.product_id,
                    quantity=row.quantity,
                    customer_name=row.customer_name,
                    customer_phone=row.customer_phone,
                    is_vehicle=payload.vehicle_number != "",
                    vehicle_number=payload.vehicle_number if payload.vehicle_number else None,
                    dsr_id=payload.dsr_id,
                    payment_type=row.payment_type,
                    amount_paid=row.amount_paid,
                    due_date=row.due_date,
                )
                sale = await self._process_single_sale(sale_data)
                results.append(sale)
            return results

    @route.get("{sale_id}", response=SaleRecordOut, summary="Get a sale")
    async def get_sale(self, sale_id: str):
        """Return a single sale by ID with its embedded payments."""
        try:
            sale = await SaleRecord.objects.prefetch_related("payments").aget(id=sale_id)
        except SaleRecord.DoesNotExist:
            raise HttpError(404, f"Sale with id '{sale_id}' not found")
        return await self._serialize_sale(sale)

    @route.post("{sale_id}/collect", response=SaleRecordOut, summary="Collect payment")
    async def collect_payment(self, sale_id: str, payload: CollectPaymentIn):
        """Collect a payment against a credit sale. Updates amount_paid and status."""
        async with aatomic():
            try:
                sale = await SaleRecord.objects.prefetch_related("payments").aget(id=sale_id)
            except SaleRecord.DoesNotExist:
                raise HttpError(404, f"Sale with id '{sale_id}' not found")

            await CreditPayment.objects.acreate(
                id=await self._generate_id("pay"),
                sale=sale,
                amount=payload.amount,
                date=datetime.now(),
                received_by=payload.received_by,
            )

            sale.amount_paid = F("amount_paid") + payload.amount
            await sale.asave(update_fields=["amount_paid", "updated_at"])
            await sale.arefresh_from_db()

            sale.collection_status = self._calc_collection_status(
                float(sale.total_amount), float(sale.amount_paid)
            )
            await sale.asave(update_fields=["collection_status", "updated_at"])

            return await self._serialize_sale(sale)

    @route.post(
        "{sale_id}/close-with-due", response=SaleRecordOut, summary="Close sale with due"
    )
    async def close_sale_with_due(self, sale_id: str):
        """Write off a sale as bad debt. Sets is_closed_with_due flag."""
        async with aatomic():
            try:
                sale = await SaleRecord.objects.prefetch_related("payments").aget(id=sale_id)
            except SaleRecord.DoesNotExist:
                raise HttpError(404, f"Sale with id '{sale_id}' not found")
            sale.is_closed_with_due = True
            sale.collection_status = SaleRecord.STATUS_WRITTEN_OFF
            await sale.asave()
            return await self._serialize_sale(sale)

    # ─── Helpers ────────────────────────────────────────

    async def _list_sales_qs(self, limit: int = 100, offset: int = 0) -> list[SaleRecordOut]:
        """List all sales with serialized payments."""
        results = []
        async for sale in SaleRecord.objects.select_related("dsr").prefetch_related("payments").all()[offset:offset+limit]:
            results.append(await self._serialize_sale(sale))
        return results

    async def _process_single_sale(self, payload: CreateSaleIn) -> SaleRecordOut:
        """Core sale creation logic — shared between single and bulk endpoints."""
        try:
            product = await Product.objects.aget(id=payload.product_id)
        except Product.DoesNotExist:
            raise HttpError(404, f"Product with id '{payload.product_id}' not found")

        # Validate stock availability before decreasing
        await product.arefresh_from_db()
        if product.stock < payload.quantity:
            raise HttpError(400, f"Insufficient stock: only {product.stock} available, {payload.quantity} requested")

        # Decrease stock
        product.stock = F("stock") - payload.quantity
        await product.asave()

        # Resolve DSR if provided
        dsr_name = ""
        if payload.dsr_id:
            try:
                dsr = await DSR.objects.aget(id=payload.dsr_id)
                dsr_name = dsr.name
            except DSR.DoesNotExist:
                pass

        # Compute totals
        total_amount = payload.quantity * product.selling_price
        amount_paid = payload.amount_paid or Decimal("0")

        # Determine initial collection status
        payment_type = payload.payment_type
        if payment_type == "Cash":
            collection_status = SaleRecord.STATUS_FULLY_PAID
            amount_paid = total_amount
        else:
            collection_status = self._calc_collection_status(
                float(total_amount), float(amount_paid)
            )

        # due_date is already a date object (Pydantic parses ISO strings automatically)
        due_date = payload.due_date

        is_vehicle = payload.is_vehicle or False
        vehicle_number = payload.vehicle_number or ""

        sale = await SaleRecord.objects.acreate(
            id=await self._generate_id("sale"),
            product=product,
            product_name=product.name,
            quantity=payload.quantity,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone or "",
            is_vehicle=is_vehicle,
            vehicle_number=vehicle_number,
            dsr_id=payload.dsr_id,
            dsr_name=dsr_name,
            selling_price=product.selling_price,
            total_amount=total_amount,
            payment_type=payment_type,
            amount_paid=amount_paid,
            collection_status=collection_status,
            due_date=due_date,
            date=datetime.now(),
        )

        return await self._serialize_sale(sale)

    @staticmethod
    def _calc_collection_status(total: float, paid: float) -> str:
        """Determine collection status based on total vs paid amounts."""
        if paid <= 0:
            return SaleRecord.STATUS_PENDING
        elif paid >= total:
            return SaleRecord.STATUS_FULLY_PAID
        else:
            return SaleRecord.STATUS_PARTIAL

    @staticmethod
    async def _serialize_sale(sale: SaleRecord) -> SaleRecordOut:
        """Serialize a SaleRecord with its embedded payments list."""
        payments = [p async for p in sale.payments.all()]
        return SaleRecordOut(
            id=sale.id,
            product_id=sale.product_id,
            product_name=sale.product_name,
            quantity=sale.quantity,
            customer_name=sale.customer_name,
            customer_phone=sale.customer_phone,
            is_vehicle=sale.is_vehicle,
            vehicle_number=sale.vehicle_number,
            dsr_id=sale.dsr_id,
            dsr_name=sale.dsr_name,
            selling_price=sale.selling_price,
            total_amount=sale.total_amount,
            payment_type=sale.payment_type,
            amount_paid=sale.amount_paid,
            collection_status=sale.collection_status,
            due_date=sale.due_date,
            date=sale.date,
            payments=[
                CreditPaymentOut(
                    id=p.id,
                    amount=p.amount,
                    date=p.date,
                    received_by=p.received_by,
                )
                for p in payments
            ],
            is_closed_with_due=sale.is_closed_with_due,
        )

    async def _generate_id(self, prefix: str) -> str:
        """Generate a unique string ID: {prefix}-{n}.
        Uses a retry loop with existence check to handle race conditions
        under concurrent requests.

        NOTE: Uses async_aggregate/async_exists from dealercore.async_db
        instead of aaggregate/aexists — those methods were only added in
        Django 4.2 and may cause TypeError on older versions.
        """
        max_retries = 5
        for attempt in range(max_retries):
            if prefix == "sale":
                result = await async_aggregate(
                    SaleRecord.objects.filter(id__startswith=prefix),
                    _max=Max("id"),
                )
            elif prefix == "pay":
                result = await async_aggregate(
                    CreditPayment.objects.filter(id__startswith=prefix),
                    _max=Max("id"),
                )
            else:
                result = {"_max": None}

            last = result.get("_max")

            num = 1
            if last:
                try:
                    num = int(last.split("-")[-1]) + 1
                except (ValueError, IndexError):
                    num = 1

            # Add attempt offset to reduce collision probability
            num += attempt
            candidate_id = f"{prefix}-{num}"

            # Check if candidate already exists
            if prefix == "sale":
                exists = await async_exists(
                    SaleRecord.objects.filter(id=candidate_id),
                )
            elif prefix == "pay":
                exists = await async_exists(
                    CreditPayment.objects.filter(id=candidate_id),
                )
            else:
                exists = False

            if not exists:
                return candidate_id

        # Fallback: use a timestamp-based suffix if all retries exhausted
        import time
        return f"{prefix}-{int(time.time() * 1000)}"
