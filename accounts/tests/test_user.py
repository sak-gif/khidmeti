import pytest
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from accounts.services import normalize_phone

User = get_user_model()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+22234567890", "+22234567890"),
        ("+222 34 56 78 90", "+22234567890"),
        ("22234567890", "+22234567890"),
        ("0022234567890", "+22234567890"),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw", ["12345678", "+2221234567", "+222123456789", "abc", None])
def test_normalize_phone_rejects_invalid(raw):
    with pytest.raises(ValidationError):
        normalize_phone(raw)


@pytest.mark.django_db
def test_user_logs_in_with_phone_and_has_no_email():
    assert User.USERNAME_FIELD == "phone"
    assert "email" not in [field.name for field in User._meta.get_fields()]

    user = User.objects.create_user("+222 34 56 78 90", password="secret123", name="أحمد")
    assert user.phone == "+22234567890"
    assert user.check_password("secret123")
    assert user.language == "ar"
    assert user.mode == User.Mode.CLIENT
    assert authenticate(phone="+22234567890", password="secret123") == user
    assert authenticate(phone="+22234567890", password="wrong") is None


@pytest.mark.django_db
def test_create_superuser_requires_privileges():
    admin = User.objects.create_superuser("22234567890", password="adminpass", name="المدير")
    assert admin.is_staff and admin.is_superuser
    with pytest.raises(ValidationError):
        User.objects.create_superuser("22299999999", password="adminpass", is_staff=False)


def test_project_configuration():
    assert settings.AUTH_USER_MODEL == "accounts.User"
    assert settings.LANGUAGE_CODE == "ar"
    assert [code for code, _ in settings.LANGUAGES] == ["ar", "fr"]
    assert "django.middleware.locale.LocaleMiddleware" in settings.MIDDLEWARE
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
    assert settings.DATABASES["default"]["NAME"].endswith("khidmeti")
    assert settings.DATABASES["default"]["USER"] == "khidmeti"
    for app in (
        "accounts",
        "profiles",
        "catalog",
        "requests_offers",
        "messaging",
        "reviews",
        "notifications",
        "dashboard",
    ):
        assert any(config.startswith(f"{app}.") for config in settings.INSTALLED_APPS)
