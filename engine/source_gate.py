"""Prevent unqualified sources from entering automated collection."""
def can_collect(source, *, shadow=True):
    if source.get("status") in {"manual_only","blocked","audit_pending"}:
        return False
    audit=source.get("audit") or {}
    if audit.get("permission_confirmed") is not True:
        return False
    if not audit.get("references") or not audit.get("date") or not audit.get("endpoint"):
        return False
    if audit.get("cost") != 0:
        return False
    if shadow:
        return source.get("status") in {"adapter_tested","shadow_validated","enabled"}
    return source.get("status")=="enabled" and source.get("enabled") is True
