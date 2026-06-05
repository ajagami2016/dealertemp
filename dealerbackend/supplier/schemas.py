"""
DEALERCORE v3.0 — Supplier Schemas (Pydantic)
----------------------------------------------
Uses ninja.ModelSchema — fully auto-generated.
All fields are single words, so camelCase alias is a no-op,
but added for consistency across the project.
"""

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from ninja import ModelSchema

from supplier.models import Supplier

# ─── Shared Config ──────────────────────────────────────────
_CAMEL_CONFIG = ConfigDict(
    alias_generator=to_camel,
    populate_by_name=True,
)


class SupplierOut(ModelSchema):
    """Supplier response — fully auto-generated from Supplier model."""

    model_config = _CAMEL_CONFIG

    class Meta:
        model = Supplier
        fields = ["id", "name", "phone", "category"]
