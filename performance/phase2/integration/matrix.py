"""Run designs shared by the Kaggle notebook and the local verifier."""

import itertools
import math

BASE = "c5009257fb3488cf63ded9209795cb85cb839354"
KINDS = ("Q", "R", "L", "I", "MIX")


def order_mode(cfg):
    return (("T" if cfg["throttle"] else "") + ("B" if cfg["bulkhead"] else "")) or "L0"


def validate(cfg, pilot):
    if type(pilot) is not bool:
        raise ValueError("Expected a boolean pilot flag")
    if not pilot and cfg.get("confirmed") is not True:
        raise ValueError("Chưa chốt cấu hình B3. Chỉ được chạy pilot.")
    if not all(type(cfg.get(k)) is bool for k in ("throttle", "bulkhead")):
        raise ValueError("Use booleans for throttle and bulkhead")
    if not all(
        type(cfg.get(k)) is int and cfg[k] > 0 for k in ("normal", "high", "slots", "burst")
    ):
        raise ValueError("Client counts, slots and burst must be positive integers")
    if not (
        math.isfinite(cfg["rate"])
        and cfg["rate"] > 0
        and cfg["slots"] < 10
        and cfg["normal"] < cfg["high"]
    ):
        raise ValueError("Check rate, Hikari pool size 10 and normal/high load")


def plan(cfg, kinds, pilot):
    validate(cfg, pilot)
    if not kinds or not set(kinds) <= set(KINDS) or len(kinds) != len(set(kinds)):
        raise ValueError("Choose each scenario once")
    for kind in kinds:
        cases = [(kind, {})]
        if kind == "L":
            levels = (
                [(4, 1)] if pilot else itertools.product([cfg["normal"], cfg["high"]], [1, 100])
            )
            cases = [(f"L-{n}x{sku}", dict(clients=n, skus=sku)) for n, sku in levels]
        if kind == "Q":
            n = 1000 if pilot else 100000
            cases = [(f"Q-{actor}", dict(actor=actor, orders=n)) for actor in ("admin", "alice")]
        for case, params in cases:
            for rep in range(1, 2 if pilot else 4):
                for label in "AC" if rep % 2 else "CA":
                    yield dict(
                        kind=kind,
                        case=case,
                        label=label,
                        repeat=rep,
                        path=f"{label}/{case}/{rep}",
                        **params,
                    )


def validate_meter(rows, slots):
    if not rows:
        raise ValueError("Missing JVM samples")
    if slots is None:
        if any(row["slots_used"] for row in rows):
            raise ValueError("Unexpected semaphore")
        return
    used = [int(row["slots_used"]) for row in rows]
    if min(used) < 0 or max(used) > slots or used[-1] != 0:
        raise ValueError("Slot count out of bounds or not released")


def settings(cfg, label):
    if label == "A":
        return {}
    return {
        "ORDER_THROTTLE_ENABLED": str(cfg["throttle"]).lower(),
        "ORDER_BULKHEAD_ENABLED": str(cfg["bulkhead"]).lower(),
        "ORDER_WRITE_SLOTS": str(cfg["slots"]),
        "ORDER_BURST": str(cfg["burst"]),
        "ORDER_RATE_PER_SECOND": str(cfg["rate"]),
    }
