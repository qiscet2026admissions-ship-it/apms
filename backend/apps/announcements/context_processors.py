from .services import unread_count


def announcements(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"unread_announcements": unread_count(user)}
