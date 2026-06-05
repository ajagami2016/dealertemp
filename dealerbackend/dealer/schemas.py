"""
DEALERCORE v3.0 — Dealer Schemas (Pydantic)
---------------------------------------------
Uses ninja.ModelSchema for output.
Custom input schema for settings update.
All schemas use camelCase alias for frontend compatibility.
"""

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from ninja import Schema, ModelSchema

from dealer.models import DealerConfig

# ─── Shared Config ──────────────────────────────────────────
_CAMEL_CONFIG = ConfigDict(
    alias_generator=to_camel,
    populate_by_name=True,
)


# ─── Model-based Output Schema ──────────────────────────────

class DealerConfigOut(ModelSchema):
    """Dealer configuration — fully auto-generated from DealerConfig model."""

    model_config = _CAMEL_CONFIG

    class Meta:
        model = DealerConfig
        fields = [
            "username", "full_name", "role",
            "default_currency", "default_locale",
        ]


# ─── Custom Input Schema ────────────────────────────────────

class UpdateDealerIn(Schema):
    """Update dealer settings. `username` is the lookup key."""

    model_config = _CAMEL_CONFIG

    username: str
    default_currency: str = "INR"
    default_locale: str = "en-IN"
