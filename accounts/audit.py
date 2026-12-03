from .models import SecurityEvent


def client_ip(request):
    # REMOTE_ADDR only. If the app is deployed behind a proxy, set the real
    # client address there (for example with the proxy's PROXY protocol or a
    # trusted middleware) rather than trusting X-Forwarded-For from anyone.
    return request.META.get("REMOTE_ADDR") or None


def record(request, kind, user=None, detail=""):
    if user is None and request is not None and getattr(request, "user", None) is not None:
        if request.user.is_authenticated:
            user = request.user
    return SecurityEvent.objects.create(
        user=user,
        kind=kind,
        ip_address=client_ip(request) if request is not None else None,
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:200] if request is not None else ""),
        detail=detail[:200],
    )
