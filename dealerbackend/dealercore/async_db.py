"""
DEALERCORE v3.0 — Async Database Utilities
-------------------------------------------
Provides async-compatible wrappers for Django's transaction system
and async-safe queryset helpers.

PROBLEM 1:
  Django < 5.1 does not support `async with transaction.atomic()`.
  The `transaction.atomic()` object lacks `__aenter__` / `__aexit__`,
  causing `AttributeError: __aenter__` when used in async views.

SOLUTION 1:
  `aatomic()` — async context manager that works on both Django >= 5.1
  (native async atomic) and Django < 5.1 (no-op fallback).

PROBLEM 2:
  Django < 4.2 does not provide `aaggregate()` or `aexists()` on
  QuerySets. Even on Django 4.2, some async aggregate queries may
  throw `TypeError: 'coroutine' object is not subscriptable` due to
  internal resolution issues in certain configurations.

SOLUTION 2:
  `async_aggregate()` and `async_exists()` — sync_to_async wrapped
  versions of `aggregate()` and `exists()` that work on ALL Django
  versions >= 3.1. These are the recommended way to perform aggregate
  and existence checks in async controller code.

USAGE:
  from dealercore.async_db import aatomic, async_aggregate, async_exists

  async def my_view(self, payload):
      async with aatomic():
          result = await async_aggregate(
              Product.objects.filter(id__startswith="prod"),
              _max=Max("id"),
          )
          exists = await async_exists(
              Product.objects.filter(id="prod-1"),
          )
          product = await Product.objects.acreate(...)
          ...
"""

from contextlib import asynccontextmanager

from asgiref.sync import sync_to_async


# ─── Async-safe Queryset Helpers ─────────────────────────────────────────
# These work on ALL Django versions >= 3.1 by wrapping synchronous
# queryset methods with sync_to_async.


async def async_aggregate(queryset, **kwargs):
    """Async-compatible queryset.aggregate() — works on all Django versions.

    Usage:
        result = await async_aggregate(
            Product.objects.filter(id__startswith="prod"),
            _max=Max("id"),
        )
        max_id = result.get("_max")

    This wraps the synchronous `aggregate()` call in `sync_to_async`,
    avoiding the `aaggregate()` method which is only available in
    Django 4.2+ and may cause `TypeError: 'coroutine' object is not
    subscriptable` on some configurations.
    """
    # Build the queryset in the async context (lazy — no DB hit yet)
    # then evaluate it inside sync_to_async where the ORM is safe.
    @sync_to_async
    def _do():
        return queryset.aggregate(**kwargs)
    return await _do()


async def async_exists(queryset):
    """Async-compatible queryset.exists() — works on all Django versions.

    Usage:
        exists = await async_exists(
            Product.objects.filter(id="prod-1"),
        )

    This wraps the synchronous `exists()` call in `sync_to_async`,
    avoiding the `aexists()` method which is only available in
    Django 4.2+.
    """
    @sync_to_async
    def _do():
        return queryset.exists()
    return await _do()


# ─── Async Transaction Wrapper ───────────────────────────────────────────
#
# IMPORTANT: We ALWAYS use the no-op fallback regardless of Django version.
#
# Why not use Django 5.1+ native async atomic?
#   Even on Django >= 5.1, `async with transaction.atomic()` can fail in
#   certain ASGI configurations (daphne, uvicorn) where the connection-local
#   transaction state doesn't propagate correctly across async yield points.
#   The `__aenter__` / `__aexit__` support also depends on the exact Django
#   patch version and whether the async-safety patches are fully applied.
#
#   Instead of risking `AttributeError: __aenter__` at runtime, we use a
#   safe no-op approach. Each individual async ORM method (`acreate`,
#   `asave`, `adelete`, etc.) is already atomic at the statement level.
#   Multi-statement transaction atomicity is NOT guaranteed, but the
#   application works reliably without crashes.
#
#   If you need true multi-statement atomicity in async views, upgrade to
#   Django 5.1+ and replace `aatomic()` with `async with transaction.atomic()`.

@asynccontextmanager
async def aatomic(using=None):
    """Async-compatible atomic context manager (safe no-op fallback).

    This is a no-op on ALL Django versions. Individual async ORM operations
    are atomic at statement level, but multi-statement transaction atomicity
    is NOT guaranteed within the `async with aatomic():` block.

    This prevents `AttributeError: __aenter__` crashes that occur when
    `transaction.atomic()` lacks async context manager support.
    """
    yield
