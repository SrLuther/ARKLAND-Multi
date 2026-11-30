"""Read-only player projection of native observations; never grants quota authority."""
from __future__ import annotations

import math
import time


def _identity(value):
    return str(value or "").replace("\\", "/").rstrip("/").casefold()


def _blueprint(value):
    value = str(value or "").casefold()
    return value[:-2] if value.endswith("_c") else value


def player_map(server, config, observed, steam_id, instance_path, *, now=None):
    """Expose only the session owner's counts, with explicit observation quality."""
    now = time.time() if now is None else now
    observed = observed if isinstance(observed, dict) else {}
    stamp = observed.get("updated_at_unix")
    fresh = (type(stamp) in (int, float) and math.isfinite(stamp)
             and 0 <= now - stamp <= 90)
    linked = (bool(instance_path) and observed.get("format") == "arkland-structure-limits-observed-v2"
              and _identity(observed.get("canonical_instance_path")) == _identity(instance_path))
    healthy = (fresh and linked and observed.get("runtime_healthy") is True
               and observed.get("journal_healthy") is True)
    effective = observed.get("configuration") if healthy else None
    config = effective if isinstance(effective, dict) else config
    configured = "LPG" in config and "ExtraPercentage" in config
    primary = int(config.get("LPG", 0))
    percentage = int(config.get("ExtraPercentage", 25))
    extra = (primary * percentage + 99) // 100
    rows = observed.get("structures", [])
    usable = (healthy and isinstance(rows, list) and observed.get("completed_scans", 0) > 0
              and not any(observed.get(k) for k in
                          ("identity_conflicts", "actor_watch_overflow", "scan_duplicate_ids")))
    memberships = [m for m in observed.get("player_memberships", [])
                   if isinstance(m, dict) and m.get("steam_id") == steam_id
                   and m.get("source") == "native_connected"] if healthy else []
    tribes = {str(m.get("tribe_id") or "") for m in memberships}
    tribe = next(iter(tribes)) if len(tribes) == 1 else ""
    selected = []
    scope = "unavailable"
    if usable:
        if tribe and tribe not in ("0", "-1"):
            scope = "tribe"
            selected = [r for r in rows if isinstance(r, dict) and str(r.get("tribe_id")) == tribe]
        elif not memberships:
            selected = [r for r in rows if isinstance(r, dict) and not r.get("tribe_id")
                        and str(r.get("steam_id") or "") == steam_id]
            # No confirmed membership and no individually linked actors is unknown, not zero.
            if selected:
                scope = "solo"
    used = len(selected) if scope != "unavailable" else None
    counts = {}
    for row in selected:
        key = _blueprint(row.get("blueprint"))
        counts[key] = counts.get(key, 0) + 1
    specific = []
    for row in config.get("SpecificBlueprints", []):
        leg = int(row["LEG"])
        lee = row.get("LEE")
        lee = (leg * percentage + 99) // 100 if lee is None else int(lee)
        count = counts.get(_blueprint(row["Blueprint"]), 0) if used is not None else None
        specific.append({"blueprint": row["Blueprint"], "name": str(row.get("Name") or ""),
                         "leg": leg, "lee": lee, "used": count,
                         "remaining_primary": max(0, leg - count) if count is not None else None})
    quality = ("validated" if usable and observed.get("complete_inventory") is True
               and observed.get("inventory_certificate_state") == "certified_current" else
               "observed" if usable else "warming_up" if healthy else
               "stale" if linked and not fresh else "unavailable")
    return {"map_id": str(server["server_id"]), "map_name": str(server.get("label") or server["server_id"]),
            "configuration_available": configured,
            "global_primary": primary if configured else None, "extra_percentage": percentage, "lpe": extra,
            "global_max": primary + extra, "global_used": used,
            "global_remaining_primary": max(0, primary - used) if used is not None else None,
            "specific": specific, "scope": scope, "inventory_state": quality,
            "inventory_validated_at": None, "updated_at_unix": stamp if linked else None,
            "configuration_source": "runtime" if isinstance(effective, dict) else "saved",
            "enforcement": observed.get("enforcement") is True if healthy else None,
            "note": ("Contagens observadas; a conferência integral do inventário ainda está pendente."
                     if quality == "observed" else "Inventário indisponível ou ainda em atualização."
                     if not usable else "Inventário validado pelo plugin.")}
