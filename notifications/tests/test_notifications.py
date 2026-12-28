import pytest
from django.urls import reverse

from accounts.models import User
from notifications.models import Notification
from notifications.services import notify_many, notify_user


@pytest.fixture
def users(db):
    u1 = User.objects.create_user("+22253000001", password="Pass12345!", name="مستخدم 1")
    u2 = User.objects.create_user("+22253000002", password="Pass12345!", name="مستخدم 2")
    return u1, u2


@pytest.mark.django_db
def test_notification_list_and_header_badge(client, users):
    u1, u2 = users
    notify_user(user=u1, kind=Notification.Kind.SYSTEM, title="إشعار أول", body="محتوى", url="/")
    notify_many(users=[u1, u2], kind=Notification.Kind.SYSTEM, title="إشعار جماعي")

    client.force_login(u1)
    r = client.get(reverse("notifications:list"))
    assert r.status_code == 200
    assert r.context["unread_notifications_count"] == 2
    html = r.content.decode()
    assert "إشعار أول" in html and "إشعار جماعي" in html

    assert Notification.objects.filter(user=u2, is_read=False).count() == 1


@pytest.mark.django_db
def test_open_notification_marks_read_and_blocks_open_redirect(client, users):
    u1, u2 = users
    n = notify_user(user=u1, kind=Notification.Kind.SYSTEM, title="افتحني", url="/requests/")
    bad = notify_user(user=u1, kind=Notification.Kind.SYSTEM, title="خبيث", url="https://evil.example/phish")
    proto_rel = notify_user(user=u1, kind=Notification.Kind.SYSTEM, title="خبيث2", url="//evil.example/phish")

    client.force_login(u1)
    r = client.get(reverse("notifications:open", args=[n.pk]))
    assert r.status_code == 302 and r.url == "/requests/"
    n.refresh_from_db()
    assert n.is_read

    r = client.get(reverse("notifications:open", args=[bad.pk]))
    assert r.status_code == 302 and r.url == reverse("notifications:list")
    r = client.get(reverse("notifications:open", args=[proto_rel.pk]))
    assert r.status_code == 302 and r.url == reverse("notifications:list")

    # cannot open other user's notification
    n2 = notify_user(user=u2, kind=Notification.Kind.SYSTEM, title="ليس لك", url="/requests/")
    r = client.get(reverse("notifications:open", args=[n2.pk]))
    assert r.status_code == 302 and r.url == reverse("notifications:list")
    n2.refresh_from_db()
    assert not n2.is_read


@pytest.mark.django_db
def test_mark_all_read_and_auth_required(client, users):
    u1, u2 = users
    notify_user(user=u1, kind=Notification.Kind.SYSTEM, title="1")
    notify_user(user=u1, kind=Notification.Kind.SYSTEM, title="2")
    notify_user(user=u2, kind=Notification.Kind.SYSTEM, title="3")

    client.force_login(u1)
    r = client.post(reverse("notifications:read_all"))
    assert r.status_code == 302
    assert Notification.objects.filter(user=u1, is_read=False).count() == 0
    assert Notification.objects.filter(user=u2, is_read=False).count() == 1

    # GET on read_all not allowed
    assert client.get(reverse("notifications:read_all")).status_code == 405

    client.logout()
    assert client.get(reverse("notifications:list")).status_code == 302
    assert client.post(reverse("notifications:read_all")).status_code == 302
