from .models import Notification


def notify_user(*, user, kind, title, body="", url=""):
    return Notification.objects.create(user=user, kind=kind, title=title, body=body, url=url)


def notify_many(*, users, kind, title, body="", url=""):
    notifications = [Notification(user=u, kind=kind, title=title, body=body, url=url) for u in users]
    if notifications:
        Notification.objects.bulk_create(notifications)
    return notifications
