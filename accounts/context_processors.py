from django.conf import settings


def session_policy(request):
    return {
        "session_idle_minutes": settings.KF_SESSION_IDLE_MINUTES,
        "session_max_hours": settings.KF_SESSION_MAX_HOURS,
    }
