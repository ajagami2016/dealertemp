"""
DEALERCORE v3.0 — Dealer API Controller
-----------------------------------------
Class-based controller using django-ninja-extra.

IMPORTANT: Literal paths (e.g. "update") MUST be registered BEFORE
parameterized paths (e.g. "{username}") to avoid route conflicts.
Django Ninja matches URL patterns first, then checks HTTP method.

Endpoints:
  GET  /api/dealers              → list all dealer configs
  POST /api/dealers/update       → update dealer settings
  GET  /api/dealers/{username}   → get a single dealer config
"""

from ninja_extra import api_controller, route
from ninja.errors import HttpError

from dealer.models import DealerConfig
from dealer.schemas import DealerConfigOut, UpdateDealerIn


@api_controller("/dealers", tags=["Dealer"])
class DealerController:

    @route.get("", response=list[DealerConfigOut], summary="List dealer configs")
    async def list_dealers(self, limit: int = 100, offset: int = 0):
        """Return all dealer configurations."""
        return [d async for d in DealerConfig.objects.all().order_by("username")[offset:offset+limit]]

    @route.post("update", response=DealerConfigOut, summary="Update dealer settings")
    async def update_dealer_settings(self, payload: UpdateDealerIn):
        """Update a dealer's currency and locale settings.
        `username` is the lookup key."""
        try:
            dealer = await DealerConfig.objects.aget(username=payload.username)
        except DealerConfig.DoesNotExist:
            raise HttpError(404, f"Dealer with username '{payload.username}' not found")
        dealer.default_currency = payload.default_currency
        dealer.default_locale = payload.default_locale
        await dealer.asave()
        return dealer

    @route.get("{username}", response=DealerConfigOut, summary="Get a dealer config")
    async def get_dealer(self, username: str):
        """Return a single dealer configuration by username."""
        try:
            return await DealerConfig.objects.aget(username=username)
        except DealerConfig.DoesNotExist:
            raise HttpError(404, f"Dealer with username '{username}' not found")
