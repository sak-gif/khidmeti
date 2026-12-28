from .models import Notification


def notify_user(*, user, kind, title, body="", url=""):
    return Notification.objects.create(user=user, kind=kind, title=title, body=body, url=url)


def notify_many(*, users, kind, title, body="", url=""):
    notifications = [Notification(user=u, kind=kind, title=title, body=body, url=url) for u in users]
    if notifications:
        Notification.objects.bulk_create(notifications)
    return notifications


def get_unread_notifications_count(user):
    if not user or not user.is_authenticated:
        return 0
    return Notification.objects.filter(user=user, is_read=False).count()


def mark_notification_read(*, user, notification_id):
    notification = Notification.objects.filter(pk=notification_id, user=user).first()
    if notification is None:
        return None
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read"])
    return notification


def mark_all_notifications_read(user):
    if not user or not user.is_authenticated:
        return 0
    return Notification.objects.filter(user=user, is_read=False).update(is_read=True)
