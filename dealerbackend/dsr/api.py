"""
DEALERCORE v3.0 — DSR API Controller
----------------------------------------
Class-based controller using django-ninja-extra.

Endpoints:
  GET    /api/dsrs        → list all DSRs (with active_sales_count)
  GET    /api/dsrs/{id}   → get a single DSR
  POST   /api/dsrs        → create a new DSR / Order Collector
  PATCH  /api/dsrs/{id}   → update a DSR (name, phone, role, parent)
  DELETE /api/dsrs/{id}   → delete a DSR
"""

from django.db.models import Count, Q, Max

from ninja_extra import api_controller, route
from ninja.errors import HttpError

from dealercore.async_db import async_aggregate, async_exists
from dsr.models import DSR
from dsr.schemas import CreateDSRIn, DSROut, UpdateDSRIn
from sales.models import SaleRecord


@api_controller("/dsrs", tags=["DSR"])
class DSRController:

    @route.get("", response=list[DSROut], summary="List all DSRs")
    async def list_dsrs(self, limit: int = 100, offset: int = 0):
        """Return all DSRs with annotated active_sales_count
        (count of sales with collection_status != 'Fully Paid')."""
        qs = DSR.objects.prefetch_related("subordinates").annotate(
            active_sales_count=Count(
                "sales",
                filter=~Q(sales__collection_status=SaleRecord.STATUS_FULLY_PAID),
            ),
        ).order_by("name")[offset:offset+limit]
        results = []
        async for dsr in qs:
            results.append(
                DSROut(
                    id=dsr.id,
                    name=dsr.name,
                    phone=dsr.phone,
                    active_sales_count=dsr.active_sales_count,
                    role=dsr.role,
                    parent_dsr_id=dsr.parent_dsr_id,
                    parent_dsr_name=dsr.parent_dsr_name,
                )
            )
        return results

    @route.get("{dsr_id}", response=DSROut, summary="Get a DSR")
    async def get_dsr(self, dsr_id: str):
        """Return a single DSR by ID with active_sales_count."""
        try:
            dsr = await DSR.objects.annotate(
                active_sales_count=Count(
                    "sales",
                    filter=~Q(sales__collection_status=SaleRecord.STATUS_FULLY_PAID),
                ),
            ).aget(id=dsr_id)
        except DSR.DoesNotExist:
            raise HttpError(404, f"DSR with id '{dsr_id}' not found")
        return DSROut(
            id=dsr.id,
            name=dsr.name,
            phone=dsr.phone,
            active_sales_count=dsr.active_sales_count,
            role=dsr.role,
            parent_dsr_id=dsr.parent_dsr_id,
            parent_dsr_name=dsr.parent_dsr_name,
        )

    @route.post("", response=DSROut, summary="Create a DSR")
    async def create_dsr(self, payload: CreateDSRIn):
        """Create a new DSR or Order Collector."""
        parent_dsr_name = ""
        if payload.parent_dsr_id:
            try:
                parent = await DSR.objects.aget(id=payload.parent_dsr_id)
                parent_dsr_name = parent.name
            except DSR.DoesNotExist:
                pass

        dsr = await DSR.objects.acreate(
            id=await self._generate_id(),
            name=payload.name,
            phone=payload.phone,
            role=payload.role or "DSR",
            parent_dsr_id=payload.parent_dsr_id,
            parent_dsr_name=parent_dsr_name,
        )

        return DSROut(
            id=dsr.id,
            name=dsr.name,
            phone=dsr.phone,
            active_sales_count=0,
            role=dsr.role,
            parent_dsr_id=dsr.parent_dsr_id,
            parent_dsr_name=dsr.parent_dsr_name,
        )

    @route.patch("{dsr_id}", response=DSROut, summary="Update a DSR")
    async def update_dsr(self, dsr_id: str, payload: UpdateDSRIn):
        """Partial update on a DSR — name, phone, role, parent reassignment."""
        try:
            dsr = await DSR.objects.aget(id=dsr_id)
        except DSR.DoesNotExist:
            raise HttpError(404, f"DSR with id '{dsr_id}' not found")

        update_data = payload.model_dump(exclude_unset=True)

        # Handle parent_dsr_id → resolve parent_dsr_name
        if "parent_dsr_id" in update_data:
            parent_id = update_data["parent_dsr_id"]
            if parent_id:
                try:
                    parent = await DSR.objects.aget(id=parent_id)
                    update_data["parent_dsr_name"] = parent.name
                    update_data["parent_dsr"] = parent
                except DSR.DoesNotExist:
                    raise HttpError(400, f"Parent DSR with id '{parent_id}' not found")
            else:
                update_data["parent_dsr_name"] = ""
                update_data["parent_dsr"] = None
            # Remove raw FK id from update_data (use the model instance instead)
            del update_data["parent_dsr_id"]

        for field, value in update_data.items():
            setattr(dsr, field, value)
        await dsr.asave(update_fields=list(update_data.keys()) + ["updated_at"])

        # Return with active_sales_count
        await dsr.arefresh_from_db()
        active_count = await dsr.sales.filter(
            ~Q(collection_status=SaleRecord.STATUS_FULLY_PAID)
        ).acount()
        return DSROut(
            id=dsr.id,
            name=dsr.name,
            phone=dsr.phone,
            active_sales_count=active_count,
            role=dsr.role,
            parent_dsr_id=dsr.parent_dsr_id,
            parent_dsr_name=dsr.parent_dsr_name,
        )

    @route.delete("{dsr_id}", summary="Delete a DSR")
    async def delete_dsr(self, dsr_id: str):
        """Delete a DSR. Sales linked to this DSR will have dsr set to NULL (SET_NULL)."""
        try:
            dsr = await DSR.objects.aget(id=dsr_id)
        except DSR.DoesNotExist:
            raise HttpError(404, f"DSR with id '{dsr_id}' not found")
        await dsr.adelete()
        return {"message": f"DSR '{dsr.name}' deleted successfully"}

    # ─── Helpers ────────────────────────────────────────

    async def _generate_id(self) -> str:
        """Generate a unique DSR ID (format: dsr-{n}).
        Uses a retry loop with existence check to handle race conditions
        under concurrent requests.

        NOTE: Uses async_aggregate/async_exists from dealercore.async_db
        instead of aaggregate/aexists — those methods were only added in
        Django 4.2 and may cause TypeError on older versions.
        """
        prefix = "dsr"
        max_retries = 5
        for attempt in range(max_retries):
            result = await async_aggregate(
                DSR.objects.filter(id__startswith=prefix),
                _max=Max("id"),
            )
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
            exists = await async_exists(
                DSR.objects.filter(id=candidate_id),
            )
            if not exists:
                return candidate_id

        # Fallback: use a timestamp-based suffix if all retries exhausted
        import time
        return f"{prefix}-{int(time.time() * 1000)}"
