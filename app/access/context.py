def can(request):
    """Biến can trong mọi mẫu, xem access/guard.py."""
    guard = getattr(request, "access", None)
    return {"can": guard.can if guard else {}}
