import pytest
from django.urls import reverse

from accounts.models import User


@pytest.mark.django_db
def test_register_with_mr_phone(client):
    res = client.post(reverse("accounts:register"), {
        "name": "سالم",
        "phone": "+22234567890",
        "mode": User.Mode.CLIENT,
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "consent": "on",
    })
    assert res.status_code == 302
    user = User.objects.get(phone="+22234567890")
    assert user.name == "سالم"
    assert user.check_password("StrongPass123!")
    assert user.consent_at is not None


@pytest.mark.django_db
def test_register_rejects_non_mr_phone(client):
    res = client.post(reverse("accounts:register"), {
        "name": "سالم",
        "phone": "+33123456789",
        "mode": User.Mode.CLIENT,
        "password1": "StrongPass123!",
        "password2": "StrongPass123!",
        "consent": "on",
    })
    assert res.status_code == 200
    assert User.objects.count() == 0


@pytest.mark.django_db
def test_login_with_phone_and_password(client):
    User.objects.create_user("+22231112222", password="StrongPass123!", name="عميل")
    res = client.post(reverse("accounts:login"), {
        "phone": "+22231112222",
        "password": "StrongPass123!",
    })
    assert res.status_code == 302
    assert res.url == reverse("accounts:profile")


@pytest.mark.django_db
def test_account_lock_after_failed_attempts(client, settings):
    user = User.objects.create_user("+22233334444", password="StrongPass123!", name="عميل")
    for _ in range(5):
        client.post(reverse("accounts:login"), {"phone": user.phone, "password": "badpass"})
    user.refresh_from_db()
    assert user.locked_until is not None
    res = client.post(reverse("accounts:login"), {"phone": user.phone, "password": "StrongPass123!"})
    assert res.status_code == 200
    assert "قفل" in res.content.decode()


@pytest.mark.django_db
def test_switch_mode(client):
    user = User.objects.create_user("+22235556666", password="StrongPass123!", name="عميل", mode=User.Mode.CLIENT)
    client.force_login(user)
    res = client.post(reverse("accounts:switch_mode"), {"mode": User.Mode.PROVIDER})
    assert res.status_code == 302
    user.refresh_from_db()
    assert user.mode == User.Mode.PROVIDER
