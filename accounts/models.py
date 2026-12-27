from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .services import normalize_phone, validate_phone


class UserManager(BaseUserManager):
    def create_user(self, phone, password=None, **extra_fields):
        if not phone:
            raise ValueError(_("رقم الهاتف مطلوب"))
        user = self.model(phone=normalize_phone(phone), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not extra_fields.get("is_staff") or not extra_fields.get("is_superuser"):
            raise ValidationError(_("مدير النظام يجب أن يكون لديه صلاحيات المدير"))
        return self.create_user(phone, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Language(models.TextChoices):
        ARABIC = "ar", _("العربية")
        FRENCH = "fr", _("الفرنسية")

    class Mode(models.TextChoices):
        CLIENT = "client", _("زبون")
        PROVIDER = "provider", _("مزوّد خدمة")
        BOTH = "both", _("الاثنان")

    phone = models.CharField(
        _("رقم الهاتف"),
        max_length=12,
        unique=True,
        validators=[validate_phone],
    )
    name = models.CharField(_("الاسم"), max_length=120)
    language = models.CharField(
        _("اللغة"),
        max_length=2,
        choices=Language.choices,
        default=Language.ARABIC,
    )
    mode = models.CharField(
        _("الوضع"),
        max_length=10,
        choices=Mode.choices,
        default=Mode.CLIENT,
    )
    is_active = models.BooleanField(_("نشط"), default=True)
    is_staff = models.BooleanField(_("موظف إداري"), default=False)
    date_joined = models.DateTimeField(_("تاريخ التسجيل"), default=timezone.now)
    failed_login_attempts = models.PositiveSmallIntegerField(_("محاولات دخول فاشلة"), default=0)
    locked_until = models.DateTimeField(_("مقفل حتى"), null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        verbose_name = _("مستخدم")
        verbose_name_plural = _("المستخدمون")

    def __str__(self):
        return f"{self.name} ({self.phone})"

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name
