"""
DEALERCORE v3.0 — Supplier API Controller
--------------------------------------------
Class-based controller using django-ninja-extra.

Endpoints:
  GET  /api/suppliers  → list all suppliers
"""

from ninja_extra import api_controller, route

from supplier.models import Supplier
from supplier.schemas import SupplierOut


@api_controller("/suppliers", tags=["Supplier"])
class SupplierController:

    @route.get("", response=list[SupplierOut], summary="List all suppliers")
    async def list_suppliers(self):
        """Return all suppliers ordered by name."""
        return [s async for s in Supplier.objects.all().order_by("name")]
