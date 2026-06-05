"""
DEALERCORE v3.0 — Dealer API Controller
-----------------------------------------
Class-based controller using django-ninja-extra.

Endpoints:
  GET  /api/dealers   → list all dealer configs
  POST /api/dealers/update → update dealer settings
"""

from ninja_extra import api_controller, route

from dealer.models import DealerConfig
from dealer.schemas import DealerConfigOut, UpdateDealerIn


@api_controller("/dealers", tags=["Dealer"])
class DealerController:

    @route.get("", response=list[DealerConfigOut], summary="List dealer configs")
    async def list_dealers(self):
        """Return all dealer configurations."""
        return [d async for d in DealerConfig.objects.all().order_by("username")]

    @route.post("update", response=DealerConfigOut, summary="Update dealer settings")
    async def update_dealer_settings(self, payload: UpdateDealerIn):
        """Update a dealer's currency and locale settings.
        `username` is the lookup key."""
        dealer = await DealerConfig.objects.aget(username=payload.username)
        dealer.default_currency = payload.default_currency
        dealer.default_locale = payload.default_locale
        await dealer.asave()
        return dealer
