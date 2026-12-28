import os
import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from accounts.models import ModerationAction, User
from accounts.services import (
    admin_reset_user_password,
    authenticate_user,
    delete_user_account,
    is_user_suspended,
    suspend_user,
    unsuspend_user,
    warn_user,
)
from catalog.models import Category, City, Profession
from catalog.services import (
    create_category,
    create_profession,
    get_home_professions,
    set_category_active,
    update_category,
)
from dashboard.services import get_dashboard_stats
from messaging.services import (
    get_mission_messages_for_staff,
    get_or_create_conversation_for_mission,
    send_message,
)
from notifications.models import Notification
from profiles.models import ProviderProfile
from profiles.services import (
    approve_verification,
    reject_verification,
    search_providers,
    submit_verification,
)
from requests_offers.models import Mission, Offer, Payment, Request
from requests_offers.services import (
    accept_offer,
    admin_cancel_request,
    can_provider_offer,
    client_mark_paid,
    confirm_completion,
    create_offer,
    create_request,
    dispute_mission,
    mark_done,
    provider_confirm_payment,
    resolve_dispute,
    start_mission,
)
from reviews.models import Report, Review
from reviews.services import create_review, handle_report, report_review


@pytest.fixture(autouse=True)
def _tmp_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.LANGUAGE_CODE = "ar"
    return tmp_path


@pytest.fixture
def base(db):
    cat = Category.objects.create(name="صيانة منزلية", slug="dash-cat", order=1)
    prof = Profession.objects.create(category=cat, name="تكييف", slug="dash-ac", order=1)
    prof2 = Profession.objects.create(category=cat, name="كهرباء", slug="dash-elec", order=2)
    city = City.objects.create(name="نواكشوط", slug="dash-city")
    admin = User.objects.create_superuser("+22255000001", password="AdminPass123!", name="مدير المنصة")
    staff = User.objects.create_user(
        "+22255000002", password="StaffPass123!", name="موظف الإدارة", is_staff=True
    )
    client_user = User.objects.create_user(
        "+22255000003", password="ClientPass123!", name="زبون أحمد", mode=User.Mode.CLIENT
    )
    prov_user = User.objects.create_user(
        "+22255000004", password="ProvPass123!", name="مزوّد محمد", mode=User.Mode.PROVIDER
    )
    provider = ProviderProfile.objects.create(
        user=prov_user,
        city=city,
        verification_status=ProviderProfile.VerificationStatus.VERIFIED,
        bio="خبرة طويلة",
    )
    provider.professions.add(prof)
    prov_user2 = User.objects.create_user(
        "+22255000005", password="ProvPass123!", name="مزوّد جديد", mode=User.Mode.PROVIDER
    )
    provider2 = ProviderProfile.objects.create(user=prov_user2, city=city)
    provider2.professions.add(prof2)
    outsider = User.objects.create_user(
        "+22255000006", password="OutPass12345!", name="مستخدم خارجي"
    )
    return {
        "cat": cat,
        "prof": prof,
        "prof2": prof2,
        "city": city,
        "admin": admin,
        "staff": staff,
        "client": client_user,
        "prov_user": prov_user,
        "provider": provider,
        "prov_user2": prov_user2,
        "provider2": provider2,
        "outsider": outsider,
    }


def _upload(name="id.png"):
    return SimpleUploadedFile(name, b"\x89PNG\r\n\x1a\nfake-image-content", content_type="image/png")


def make_mission(data, stage="in_progress"):
    req = create_request(client=data["client"], data={
        "title": "إصلاح مكيف", "description": "الجهاز لا يبرد", "profession": data["prof"], "city": data["city"],
    })
    offer = create_offer(user=data["prov_user"], req=req, price=3500, duration_days=2)
    mission = accept_offer(client=data["client"], offer=offer)
    if stage == "assigned":
        return mission
    start_mission(user=data["prov_user"], mission=mission)
    if stage == "in_progress":
        return mission
    mark_done(user=data["prov_user"], mission=mission)
    if stage == "awaiting_confirmation":
        return mission
    confirm_completion(user=data["client"], mission=mission)
    if stage == "awaiting_payment":
        return mission
    client_mark_paid(user=data["client"], mission=mission, method=Payment.Method.CASH)
    if stage == "pending_provider":
        return mission
    provider_confirm_payment(user=data["prov_user"], mission=mission)
    return mission


def make_review(data):
    mission = make_mission(data, stage="paid")
    review = create_review(author=data["client"], mission=mission, rating=2, comment="خدمة سيئة جداً")
    return mission, review


def _dashboard_urls(d):
    mission = make_mission(d, stage="in_progress")
    review = Review.objects.create(
        mission=make_mission(d, stage="paid"),
        author=d["client"],
        target_user=d["prov_user"],
        rating=1,
        comment="ضعيف",
    )
    report = Report.objects.create(
        reporter=d["prov_user"], reported_user=d["client"], review=review, reason="سبب تجريبي"
    )
    dispute_mission(user=d["client"], mission=mission, reason="خلاف حول السعر")
    return [
        reverse("dashboard:index"),
        reverse("dashboard:user_list"),
        reverse("dashboard:user_detail", args=[d["client"].pk]),
        reverse("dashboard:category_list"),
        reverse("dashboard:request_list"),
        reverse("dashboard:verification_list"),
        reverse("dashboard:verification_detail", args=[d["provider2"].pk]),
        reverse("dashboard:dispute_list"),
        reverse("dashboard:dispute_detail", args=[mission.pk]),
        reverse("dashboard:report_list"),
        reverse("dashboard:report_detail", args=[report.pk]),
    ]


# ---------------------------------------------------------------------------
# Access control & navigation
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_dashboard_get_pages_require_login(client, base):
    for url in _dashboard_urls(base):
        resp = client.get(url)
        assert resp.status_code == 302, f"{url} -> {resp.status_code}"
        assert "/accounts/login" in resp.url


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["client", "prov_user", "outsider"])
def test_dashboard_get_pages_forbid_non_staff(client, base, role):
    urls = _dashboard_urls(base)
    client.force_login(base[role])
    for url in urls:
        resp = client.get(url)
        assert resp.status_code == 403, f"{role} {url} -> {resp.status_code}"


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["admin", "staff"])
def test_dashboard_pages_render_for_staff(client, base, role):
    urls = _dashboard_urls(base) + [
        reverse("dashboard:verification_detail", args=[base["provider"].pk]),
    ]
    client.force_login(base[role])
    for url in urls:
        resp = client.get(url)
        assert resp.status_code == 200, f"{role} {url} -> {resp.status_code}"
        assert b"<!DOCTYPE html>" in resp.content


@pytest.mark.django_db
def test_dashboard_post_actions_forbid_non_staff(client, base):
    user_pk = base["client"].pk
    dispute_m = make_mission(base, stage="in_progress")
    dispute_mission(user=base["client"], mission=dispute_m, reason="مشكلة")
    _, review = make_review(base)
    rep = report_review(reporter=base["prov_user"], review=review, reason="بلاغ")
    open_req = create_request(client=base["client"], data={
        "title": "طلب آخر", "description": "وصف", "profession": base["prof"], "city": base["city"],
    })
    post_cases = [
        (reverse("dashboard:user_warn", args=[user_pk]), {"reason": "تحذير"}),
        (reverse("dashboard:user_suspend", args=[user_pk]), {"reason": "تعليق", "duration_days": 3}),
        (reverse("dashboard:user_unsuspend", args=[user_pk]), {"reason": ""}),
        (reverse("dashboard:user_reset_password", args=[user_pk]), {"password1": "Xyz987654!", "password2": "Xyz987654!"}),
        (reverse("dashboard:user_delete", args=[user_pk]), {"reason": "حذف", "confirm": "on"}),
        (reverse("dashboard:category_create"), {"name": "فئة جديدة", "icon": "icon-brush", "order": 1, "is_active": "on"}),
        (reverse("dashboard:category_update", args=[base["cat"].pk]), {"name": "اسم معدل", "icon": "", "order": 0, "is_active": "on"}),
        (reverse("dashboard:category_toggle", args=[base["cat"].pk]), {}),
        (reverse("dashboard:profession_create", args=[base["cat"].pk]), {"name": "مهنة جديدة", "icon": "", "order": 0}),
        (reverse("dashboard:profession_update", args=[base["prof"].pk]), {"name": "مهنة", "icon": "", "order": 0}),
        (reverse("dashboard:profession_toggle", args=[base["prof"].pk]), {}),
        (reverse("dashboard:request_cancel", args=[open_req.pk]), {"reason": "إلغاء"}),
        (reverse("dashboard:verification_approve", args=[base["provider2"].pk]), {"note": "ok"}),
        (reverse("dashboard:verification_reject", args=[base["provider2"].pk]), {"note": "no"}),
        (reverse("dashboard:dispute_resolve", args=[dispute_m.pk]), {"outcome": Mission.DisputeResolution.CANCEL_MISSION, "note": "قرار"}),
        (reverse("dashboard:report_handle", args=[rep.pk]), {"decision": "dismiss", "admin_note": "ملاحظة"}),
    ]
    client.force_login(base["client"])
    cat_count = Category.objects.count()
    for url, payload in post_cases:
        resp = client.post(url, data=payload)
        assert resp.status_code == 403, f"{url} -> {resp.status_code}"

    base["client"].refresh_from_db()
    assert base["client"].is_suspended is False
    assert Category.objects.count() == cat_count
    assert Report.objects.get(pk=rep.pk).status == Report.Status.OPEN
    assert Mission.objects.get(pk=dispute_m.pk).status == Mission.Status.DISPUTED
    assert Request.objects.get(pk=open_req.pk).status == Request.Status.OPEN
    assert ProviderProfile.objects.get(pk=base["provider2"].pk).verification_status != ProviderProfile.VerificationStatus.VERIFIED


@pytest.mark.django_db
def test_header_and_profile_show_admin_link_only_to_staff(client, base):
    client.force_login(base["client"])
    assert reverse("dashboard:index") not in client.get(reverse("home")).content.decode()
    assert reverse("dashboard:index") not in client.get(reverse("accounts:profile")).content.decode()

    client.force_login(base["staff"])
    assert reverse("dashboard:index") in client.get(reverse("home")).content.decode()
    assert reverse("dashboard:index") in client.get(reverse("accounts:profile")).content.decode()


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_dashboard_stats_metrics(client, base):
    stats0 = get_dashboard_stats(admin=base["admin"])
    m_paid = make_mission(base, stage="paid")
    create_review(author=base["client"], mission=m_paid, rating=5, comment="ممتاز")  # -> RATED
    make_mission(base, stage="paid")  # COMPLETED

    create_request(client=base["client"], data={
        "title": "طلب مفتوح للإحصاء", "description": "تفاصيل الطلب", "profession": base["prof2"], "city": base["city"],
    })
    m_dis = make_mission(base, stage="in_progress")
    dispute_mission(user=base["client"], mission=m_dis, reason="نزاع للإحصاء")

    submit_verification(user=base["prov_user2"], id_document=_upload("id2.png"))
    _, review = make_review(base)
    report_review(reporter=base["prov_user"], review=review, reason="مسيء")
    suspend_user(admin=base["admin"], user=base["outsider"], reason="مخالفة", duration_days=2)

    stats = get_dashboard_stats(admin=base["admin"])
    assert stats["registrations_total"] == User.objects.count()
    assert stats["registrations_total"] == stats0["registrations_total"]
    assert stats["missions_completed"] >= stats0["missions_completed"] + 2
    assert stats["missions_completed"] == Mission.objects.filter(status__in=[Mission.Status.COMPLETED, Mission.Status.RATED]).count()
    assert stats["open_disputes"] == stats0["open_disputes"] + 1
    assert stats["pending_verifications"] == stats0["pending_verifications"] + 1
    assert stats["open_reports"] == stats0["open_reports"] + 1
    assert stats["users_suspended"] == stats0["users_suspended"] + 1

    counts = [item["count"] for item in stats["top_professions"]]
    assert counts == sorted(counts, reverse=True)
    top_ac = next(i for i in stats["top_professions"] if i["profession"].pk == base["prof"].pk)
    assert top_ac["count"] >= 4 and top_ac["pct"] == 100
    assert len(stats["daily_registrations"]) == 7

    User.objects.filter(pk=base["outsider"].pk).update(
        suspended_until=timezone.now() - timedelta(hours=1)
    )
    assert get_dashboard_stats()["users_suspended"] == stats0["users_suspended"]

    client.force_login(base["admin"])
    resp = client.get(reverse("dashboard:index"))
    assert resp.status_code == 200
    assert resp.context["stats"]["missions_completed"] == stats["missions_completed"]

    with pytest.raises(PermissionDenied):
        get_dashboard_stats(admin=base["client"])


# ---------------------------------------------------------------------------
# Moderation: warn, suspend, unsuspend, password reset
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_warn_user_service_and_view(client, base):
    with pytest.raises(ValidationError):
        warn_user(admin=base["admin"], user=base["client"], reason="  ")

    act = warn_user(admin=base["staff"], user=base["client"], reason="مخالفة شروط الاستخدام")
    assert act.action == ModerationAction.ActionType.WARNING
    assert act.user_id == base["client"].pk
    assert act.user_phone == base["client"].phone
    assert act.user_name == base["client"].name
    assert act.admin_id == base["staff"].pk
    assert Notification.objects.filter(user=base["client"], kind=Notification.Kind.SYSTEM, body__icontains="مخالفة").exists()

    client.force_login(base["admin"])
    url = reverse("dashboard:user_warn", args=[base["client"].pk])
    resp = client.post(url, data={"reason": "تحذير ثانٍ"})
    assert resp.status_code == 302 and resp.url == reverse("dashboard:user_detail", args=[base["client"].pk])
    assert ModerationAction.objects.filter(action=ModerationAction.ActionType.WARNING).count() == 2
    assert client.get(url).status_code == 405


@pytest.mark.django_db
def test_suspend_unsuspend_blocks_auth_offers_and_search(base):
    req = create_request(client=base["client"], data={
        "title": "طلب متاح", "description": "تفاصيل", "profession": base["prof"], "city": base["city"],
    })
    assert can_provider_offer(base["prov_user"], req)[0] is True

    pks_before = {p.pk for p in search_providers(q="محمد")["results"]}
    assert base["provider"].pk in pks_before

    suspend_user(admin=base["admin"], user=base["prov_user"], reason="سلوك غير لائق", duration_days=3)
    base["prov_user"].refresh_from_db()
    assert is_user_suspended(base["prov_user"]) is True
    assert base["prov_user"].suspended_until is not None

    auth_user, err = authenticate_user(None, phone=base["prov_user"].phone, password="ProvPass123!")
    assert auth_user is None and err

    ok, msg = can_provider_offer(base["prov_user"], req)
    assert ok is False and msg
    with pytest.raises(ValidationError):
        create_offer(user=base["prov_user"], req=req, price=1000)

    pks_after = {p.pk for p in search_providers(q="محمد")["results"]}
    assert base["provider"].pk not in pks_after

    assert Notification.objects.filter(user=base["prov_user"], kind=Notification.Kind.SYSTEM).exists()

    unsuspend_user(admin=base["admin"], user=base["prov_user"], reason="بعد مراجعة الالتزام")
    base["prov_user"].refresh_from_db()
    assert is_user_suspended(base["prov_user"]) is False
    assert can_provider_offer(base["prov_user"], req)[0] is True
    auth_user, err = authenticate_user(None, phone=base["prov_user"].phone, password="ProvPass123!")
    assert auth_user is not None and err is None
    assert ModerationAction.objects.filter(user=base["prov_user"], action=ModerationAction.ActionType.UNSUSPEND).exists()


@pytest.mark.django_db
def test_suspended_middleware_logs_out_active_session(client, base):
    client.force_login(base["prov_user"])
    assert client.get(reverse("accounts:profile")).status_code == 200

    User.objects.filter(pk=base["prov_user"].pk).update(is_suspended=True, suspension_reason="تعليق فوري")
    resp = client.get(reverse("accounts:profile"))
    assert resp.status_code == 302 and "/accounts/login" in resp.url
    assert client.get(reverse("accounts:profile")).status_code == 302


@pytest.mark.django_db
def test_suspension_duration_validation_and_expiry(base):
    for bad in (0, 366, -1, True, "abc"):
        with pytest.raises(ValidationError):
            suspend_user(admin=base["admin"], user=base["client"], reason="سبب", duration_days=bad)
    base["client"].refresh_from_db()
    assert base["client"].is_suspended is False

    suspend_user(admin=base["admin"], user=base["client"], reason="دائم مؤقتاً", duration_days=None)
    base["client"].refresh_from_db()
    assert is_user_suspended(base["client"]) and base["client"].suspended_until is None

    User.objects.filter(pk=base["client"].pk).update(suspended_until=timezone.now() - timedelta(minutes=5))
    base["client"].refresh_from_db()
    assert is_user_suspended(base["client"]) is False
    auth_user, _err = authenticate_user(None, phone=base["client"].phone, password="ClientPass123!")
    assert auth_user is not None


@pytest.mark.django_db
def test_moderation_permission_guards(client, base):
    with pytest.raises(ValidationError):
        warn_user(admin=base["admin"], user=base["admin"], reason="ضد النفس")
    with pytest.raises(PermissionDenied):
        suspend_user(admin=base["staff"], user=base["admin"], reason="موظف يعلق مدير")
    with pytest.raises(ValidationError):
        warn_user(admin=base["staff"], user=base["staff"], reason="موظف لنفسه")

    other_staff = User.objects.create_user("+22255000077", password="StaffPass123!", name="موظف 2", is_staff=True)
    with pytest.raises(PermissionDenied):
        suspend_user(admin=base["staff"], user=other_staff, reason="تعليق موظف آخر")

    suspend_user(admin=base["admin"], user=other_staff, reason="مخالفة جسيمة", duration_days=1)
    other_staff.refresh_from_db()
    assert is_user_suspended(other_staff)

    with pytest.raises(PermissionDenied):
        warn_user(admin=base["client"], user=base["prov_user"], reason="مستخدم عادي")

    client.force_login(base["staff"])
    resp = client.post(
        reverse("dashboard:user_suspend", args=[base["admin"].pk]),
        data={"reason": "محاولة غير مصرح بها"},
    )
    assert resp.status_code == 302
    base["admin"].refresh_from_db()
    assert base["admin"].is_suspended is False


@pytest.mark.django_db
def test_admin_password_reset_service_and_view(client, base):
    target = base["client"]
    User.objects.filter(pk=target.pk).update(failed_login_attempts=5, locked_until=timezone.now() + timedelta(hours=1))
    target_client = Client()
    target_client.force_login(target)
    assert target_client.get(reverse("accounts:profile")).status_code == 200

    with pytest.raises(ValidationError):
        admin_reset_user_password(admin=base["admin"], user=target, new_password="123")

    new_pw = "NewStrong#Pass2026"
    act = admin_reset_user_password(admin=base["staff"], user=target, new_password=new_pw)
    assert act.action == ModerationAction.ActionType.PASSWORD_RESET
    assert new_pw not in act.reason

    target.refresh_from_db()
    assert target.failed_login_attempts == 0 and target.locked_until is None
    assert target.check_password(new_pw) and not target.check_password("ClientPass123!")
    assert not Notification.objects.filter(user=target, body__icontains=new_pw).exists()
    assert target_client.get(reverse("accounts:profile")).status_code == 302

    client.force_login(base["admin"])
    resp = client.post(
        reverse("dashboard:user_reset_password", args=[target.pk]),
        data={"password1": "Another#Pass99", "password2": "Different#Pass99"},
    )
    assert resp.status_code == 302
    target.refresh_from_db()
    assert not target.check_password("Another#Pass99")

    resp = client.post(
        reverse("dashboard:user_reset_password", args=[target.pk]),
        data={"password1": "Another#Pass99", "password2": "Another#Pass99"},
    )
    assert resp.status_code == 302
    target.refresh_from_db()
    assert target.check_password("Another#Pass99")


# ---------------------------------------------------------------------------
# Account deletion & anonymization
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_delete_user_without_history_hard_deletes_and_cleans_files(tmp_path, base):
    user = User.objects.create_user("+22255111222", password="DelPass123!", name="مستخدم جديد")
    profile = ProviderProfile.objects.create(user=user, city=base["city"])
    profile.id_document.save("id_doc.png", ContentFile(b"binary-data"), save=True)
    profile.photo.save("avatar.png", ContentFile(b"avatar-data"), save=True)
    file_paths = [profile.id_document.path, profile.photo.path]
    assert all(os.path.exists(p) for p in file_paths)

    result = delete_user_account(admin=base["admin"], user=user, reason="طلب المستخدم حذف حسابه")
    assert result == "deleted"
    assert not User.objects.filter(pk=user.pk).exists()
    for p in file_paths:
        assert not os.path.exists(p)

    log = ModerationAction.objects.get(action=ModerationAction.ActionType.DELETE)
    assert log.user_id is None
    assert log.user_phone == "+22255111222"
    assert log.user_name == "مستخدم جديد"


@pytest.mark.django_db
def test_delete_user_with_history_anonymizes_and_preserves_missions(base):
    target = base["client"]
    profile = ProviderProfile.objects.create(
        user=target, city=base["city"], bio="بيانات شخصية", service_area="تفرغ زينة", payment_number="5555"
    )
    profile.id_document.save("client_id.png", ContentFile(b"id-data"), save=True)
    id_path = profile.id_document.path
    req = create_request(client=target, data={
        "title": "طلب للتاريخ", "description": "وصف", "profession": base["prof"], "city": base["city"],
    })
    old_phone = target.phone

    result = delete_user_account(admin=base["admin"], user=target, reason="مخالفة شديدة تستدعي الحذف")
    assert result == "anonymized"
    target.refresh_from_db()
    assert target.is_active is False
    assert target.is_staff is False and target.is_superuser is False
    assert target.name != "زبون أحمد"
    assert re.match(r"^\+222\d{8}$", target.phone) and target.phone != old_phone
    assert not target.has_usable_password()
    assert target.is_suspended is False

    profile.refresh_from_db()
    assert profile.bio == "" and profile.service_area == "" and profile.payment_number == ""
    assert not profile.id_document
    assert profile.verification_status == ProviderProfile.VerificationStatus.UNVERIFIED
    assert not os.path.exists(id_path)

    req.refresh_from_db()
    assert req.client_id == target.pk
    log = ModerationAction.objects.filter(action=ModerationAction.ActionType.DELETE, user_id=target.pk).first()
    assert log is not None and log.user_phone == old_phone

    auth_user, _err = authenticate_user(None, phone=target.phone, password="ClientPass123!")
    assert auth_user is None


@pytest.mark.django_db
def test_delete_user_view_confirmation(client, base):
    target = base["outsider"]
    client.force_login(base["admin"])
    url = reverse("dashboard:user_delete", args=[target.pk])
    resp = client.post(url, data={"reason": "سبب الحذف"})
    assert resp.status_code == 302
    assert User.objects.filter(pk=target.pk).exists()
    assert not ModerationAction.objects.filter(action=ModerationAction.ActionType.DELETE).exists()

    resp = client.post(url, data={"reason": "سبب الحذف", "confirm": "on"})
    assert resp.status_code == 302 and resp.url == reverse("dashboard:user_list")
    assert not User.objects.filter(pk=target.pk).exists()


# ---------------------------------------------------------------------------
# Category & profession CRUD
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_category_and_profession_crud_and_home_visibility(client, base):
    cat = create_category(admin=base["staff"], name="تنظيف المباني", icon="icon-brush", order=4)
    assert cat.slug and cat.order == 4
    with pytest.raises(ValidationError):
        create_category(admin=base["admin"], name="تنظيف المباني")

    p = create_profession(admin=base["admin"], category=cat, name="تنظيف السجاد", icon="icon-brush", order=1)
    assert p.slug
    assert Profession.objects.filter(is_active=True, category__is_active=True, pk=p.pk).exists()

    set_category_active(admin=base["admin"], category=cat, is_active=False)
    assert not Profession.objects.filter(is_active=True, category__is_active=True, pk=p.pk).exists()

    updated = update_category(admin=base["admin"], category=cat, name="التنظيف العام", icon="icon-brush", order=2, is_active=True)
    assert updated.name == "التنظيف العام" and updated.slug == cat.slug

    client.force_login(base["staff"])
    assert client.get(reverse("dashboard:category_list")).status_code == 200

    resp = client.post(reverse("dashboard:category_create"), data={
        "name": "الحدادة والألمنيوم", "icon": "icon-hammer", "order": 7, "is_active": "on",
    })
    assert resp.status_code == 302
    new_cat = Category.objects.get(name="الحدادة والألمنيوم")
    assert new_cat.slug and new_cat.is_active

    client.post(reverse("dashboard:category_create"), data={"name": "الحدادة والألمنيوم", "icon": "", "order": 0})
    assert Category.objects.filter(name="الحدادة والألمنيوم").count() == 1

    resp = client.post(reverse("dashboard:category_update", args=[new_cat.pk]), data={
        "name": "أعمال الألمنيوم", "icon": "icon-hammer", "order": 8, "is_active": "on",
    })
    assert resp.status_code == 302
    new_cat.refresh_from_db()
    assert new_cat.name == "أعمال الألمنيوم" and new_cat.order == 8 and new_cat.is_active is True

    client.post(reverse("dashboard:category_toggle", args=[new_cat.pk]))
    new_cat.refresh_from_db()
    assert new_cat.is_active is False

    client.post(reverse("dashboard:profession_create", args=[new_cat.pk]), data={
        "name": "تركيب الألمنيوم", "icon": "", "order": 1, "is_active": "on",
    })
    prof = Profession.objects.get(category=new_cat, name="تركيب الألمنيوم")
    client.post(reverse("dashboard:profession_update", args=[prof.pk]), data={
        "name": "صناعة الألمنيوم", "icon": "icon-hammer", "order": 3, "is_active": "on",
    })
    prof.refresh_from_db()
    assert prof.name == "صناعة الألمنيوم" and prof.order == 3
    client.post(reverse("dashboard:profession_toggle", args=[prof.pk]))
    prof.refresh_from_db()
    assert prof.is_active is False

    with pytest.raises(PermissionDenied):
        create_category(admin=base["client"], name="غير مصرح")


# ---------------------------------------------------------------------------
# Admin request cancellation
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_cancel_request_rules(client, base):
    req = create_request(client=base["client"], data={
        "title": "طلب لإلغائه", "description": "تفاصيل", "profession": base["prof"], "city": base["city"],
    })
    offer = create_offer(user=base["prov_user"], req=req, price=2000)

    with pytest.raises(PermissionDenied):
        admin_cancel_request(admin=base["client"], req=req, reason="لا")

    client.force_login(base["staff"])
    resp = client.post(reverse("dashboard:request_cancel", args=[req.pk]), data={"reason": "مخالف لشروط النشر"})
    assert resp.status_code == 302
    req.refresh_from_db()
    offer.refresh_from_db()
    assert req.status == Request.Status.CANCELLED
    assert offer.status == Offer.Status.CLOSED
    assert Notification.objects.filter(user=base["client"], kind=Notification.Kind.SYSTEM, body__icontains="مخالف لشروط").exists()

    with pytest.raises(ValidationError):
        admin_cancel_request(admin=base["admin"], req=req, reason="إلغاء مرة أخرى")

    assigned_m = make_mission(base, stage="assigned")
    assigned_req = Request.objects.get(pk=assigned_m.request_id)
    with pytest.raises(ValidationError):
        admin_cancel_request(admin=base["admin"], req=assigned_req, reason="طلب مسند")


# ---------------------------------------------------------------------------
# Verification (IDs & diplomas)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_verification_full_lifecycle_and_views(client, base):
    prof = base["provider2"]
    user2 = base["prov_user2"]

    with pytest.raises(ValidationError):
        approve_verification(admin=base["admin"], provider_profile=prof)

    profile = submit_verification(user=user2, id_document=_upload("cni_front.png"))
    assert profile.verification_status == ProviderProfile.VerificationStatus.PENDING

    with pytest.raises(PermissionDenied):
        approve_verification(admin=base["client"], provider_profile=prof)
    with pytest.raises(ValidationError):
        reject_verification(admin=base["admin"], provider_profile=prof, note="")

    client.force_login(base["staff"])
    detail_url = reverse("dashboard:verification_detail", args=[prof.pk])
    assert client.get(detail_url).status_code == 200

    resp = client.post(reverse("dashboard:verification_reject", args=[prof.pk]), data={"note": "الصورة غير واضحة"})
    assert resp.status_code == 302
    prof.refresh_from_db()
    assert prof.verification_status == ProviderProfile.VerificationStatus.REJECTED
    assert prof.verification_note == "الصورة غير واضحة"
    assert prof.verified_at is None
    assert Notification.objects.filter(user=user2, body__icontains="الصورة غير واضحة").exists()

    profile = submit_verification(user=user2, id_document=_upload("cni_new.png"))
    assert profile.verification_status == ProviderProfile.VerificationStatus.PENDING
    assert profile.verification_note == ""

    resp = client.post(reverse("dashboard:verification_approve", args=[prof.pk]), data={"note": "الوثائق مطابقة"})
    assert resp.status_code == 302
    prof.refresh_from_db()
    assert prof.verification_status == ProviderProfile.VerificationStatus.VERIFIED
    assert prof.verified_at is not None and prof.verification_note == "الوثائق مطابقة"
    assert Notification.objects.filter(user=user2, title__icontains="تم توثيق").exists()

    html = client.get(detail_url).content.decode()
    assert prof.id_document.url in html and "<img" in html
    assert client.get(prof.id_document.url).status_code == 200

    outsider_client = Client()
    outsider_client.force_login(base["outsider"])
    assert outsider_client.get(prof.id_document.url).status_code in (302, 403, 404)


@pytest.mark.django_db
def test_verification_list_filters(client, base):
    submit_verification(user=base["prov_user2"], id_document=_upload("x.png"))
    client.force_login(base["admin"])
    resp = client.get(reverse("dashboard:verification_list"), {"status": "pending"})
    assert resp.status_code == 200
    ids = [p.pk for p in resp.context["page_obj"].object_list]
    assert base["provider2"].pk in ids
    assert base["provider"].pk not in ids


# ---------------------------------------------------------------------------
# Disputes
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_open_dispute_notifies_staff_and_sets_fields(base):
    mission = make_mission(base, stage="pending_provider")
    dispute_mission(user=base["client"], mission=mission, reason="لم يستلم المبلغ المتفق عليه")
    mission.refresh_from_db()
    assert mission.status == Mission.Status.DISPUTED
    assert mission.dispute_reason == "لم يستلم المبلغ المتفق عليه"
    assert mission.dispute_opened_at is not None
    payment = Payment.objects.get(mission=mission)
    assert payment.status == Payment.Status.DISPUTED

    for staff_member in (base["admin"], base["staff"]):
        assert Notification.objects.filter(
            user=staff_member,
            kind=Notification.Kind.SYSTEM,
            url=f"/dashboard/disputes/{mission.pk}/",
        ).exists()


@pytest.mark.django_db
def test_resolve_dispute_confirm_payment_completes_and_allows_review(base):
    mission = make_mission(base, stage="awaiting_payment")
    dispute_mission(user=base["prov_user"], mission=mission, reason="الزبون رفض تأكيد الدفع")

    with pytest.raises(PermissionDenied):
        resolve_dispute(admin=base["client"], mission=mission, outcome=Mission.DisputeResolution.CONFIRM_PAYMENT, note="قرار")
    with pytest.raises(ValidationError):
        resolve_dispute(admin=base["admin"], mission=mission, outcome="bogus", note="قرار")
    with pytest.raises(ValidationError):
        resolve_dispute(admin=base["admin"], mission=mission, outcome=Mission.DisputeResolution.CONFIRM_PAYMENT, note="")

    resolved = resolve_dispute(
        admin=base["admin"], mission=mission,
        outcome=Mission.DisputeResolution.CONFIRM_PAYMENT, note="تم التحقق من تحويل بنكيلي",
    )
    assert resolved.status == Mission.Status.COMPLETED
    assert resolved.dispute_resolution == Mission.DisputeResolution.CONFIRM_PAYMENT
    assert resolved.dispute_resolved_by_id == base["admin"].pk
    assert resolved.dispute_resolved_at is not None
    assert resolved.completed_at is not None

    payment = Payment.objects.get(mission=resolved)
    assert payment.status == Payment.Status.CONFIRMED
    assert payment.client_confirmed_at is not None and payment.provider_confirmed_at is not None
    assert payment.client_deadline is None and payment.provider_deadline is None

    assert resolved.status_history.filter(to_status=Mission.Status.COMPLETED, note__icontains="تحويل بنكيلي").exists()
    for u in (base["client"], base["prov_user"]):
        assert Notification.objects.filter(user=u, kind=Notification.Kind.MISSION_STATUS, title__icontains="تم حل النزاع").exists()

    rev = create_review(author=base["client"], mission=resolved, rating=4, comment="انتهى الأمر")
    assert rev.pk is not None

    with pytest.raises(ValidationError):
        resolve_dispute(admin=base["admin"], mission=resolved, outcome=Mission.DisputeResolution.CONFIRM_PAYMENT, note="ثانية")


@pytest.mark.django_db
def test_resolve_dispute_cancel_mission_cancels_request_and_payment(base):
    mission = make_mission(base, stage="awaiting_payment")
    dispute_mission(user=base["client"], mission=mission, reason="اعتراض على جودة العمل")

    resolved = resolve_dispute(
        admin=base["staff"], mission=mission,
        outcome=Mission.DisputeResolution.CANCEL_MISSION, note="إلغاء المهمة بعد مراجعة الأدلة",
    )
    assert resolved.status == Mission.Status.CANCELLED
    assert resolved.dispute_resolution == Mission.DisputeResolution.CANCEL_MISSION
    assert resolved.cancelled_at is not None and resolved.cancellation_reason == "إلغاء المهمة بعد مراجعة الأدلة"
    payment = Payment.objects.get(mission=resolved)
    assert payment.status == Payment.Status.CANCELLED
    assert payment.client_deadline is None and payment.provider_deadline is None
    assert Request.objects.get(pk=resolved.request_id).status == Request.Status.CANCELLED
    assert get_dashboard_stats()["open_disputes"] == 0


@pytest.mark.django_db
def test_dispute_detail_page_shows_chat_proof_and_timeline_for_staff_only(client, base):
    mission = make_mission(base, stage="in_progress")
    conv = get_or_create_conversation_for_mission(user=base["client"], mission=mission)
    send_message(sender=base["client"], conversation=conv, body="متى ستصل؟")
    send_message(sender=base["prov_user"], conversation=conv, body="سأصل بعد ساعة")

    mark_done(user=base["prov_user"], mission=mission)
    confirm_completion(user=base["client"], mission=mission)
    client_mark_paid(user=base["client"], mission=mission, method=Payment.Method.BANKILY, transaction_reference="TX-9988", proof_image=_upload("proof_bankily.png"))
    payment = Payment.objects.get(mission=mission)
    dispute_mission(user=base["client"], mission=mission, reason="الإيصال غير مطابق للمبلغ")

    with pytest.raises(PermissionDenied):
        get_mission_messages_for_staff(user=base["client"], mission=mission)

    client.force_login(base["staff"])
    detail_url = reverse("dashboard:dispute_detail", args=[mission.pk])
    resp = client.get(detail_url)
    assert resp.status_code == 200
    html = resp.content.decode()
    assert "متى ستصل؟" in html and "سأصل بعد ساعة" in html
    assert "الإيصال غير مطابق للمبلغ" in html
    assert "TX-9988" in html
    assert payment.proof_image.url in html
    assert "متنازع عليه" in html

    assert client.get(payment.proof_image.url).status_code == 200
    other = Client()
    other.force_login(base["outsider"])
    assert other.get(payment.proof_image.url).status_code in (302, 403, 404)
    assert other.get(detail_url).status_code == 403

    resp = client.post(reverse("dashboard:dispute_resolve", args=[mission.pk]), data={
        "outcome": Mission.DisputeResolution.CANCEL_MISSION, "note": "رفض الإيصال المزور",
    })
    assert resp.status_code == 302
    assert Mission.objects.get(pk=mission.pk).status == Mission.Status.CANCELLED

    resp = client.get(reverse("dashboard:dispute_list"), {"show": "resolved"})
    assert resp.status_code == 200
    assert mission.pk in [m.pk for m in resp.context["page_obj"].object_list]
    assert client.get(detail_url).status_code == 200


# ---------------------------------------------------------------------------
# Reports handling
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_report_review_notifies_staff_with_dashboard_url(base):
    _, review = make_review(base)
    report = report_review(reporter=base["prov_user"], review=review, reason="لغة بذيئة", description="تفاصيل الإساءة")
    assert report.status == Report.Status.OPEN
    assert report.reported_user_id == base["client"].pk
    for staff_member in (base["admin"], base["staff"]):
        assert Notification.objects.filter(
            user=staff_member, url=reverse("dashboard:report_detail", args=[report.pk])
        ).exists()


@pytest.mark.django_db
def test_handle_report_dismiss_rules(base):
    _, review = make_review(base)
    report = report_review(reporter=base["prov_user"], review=review, reason="اتهام")

    with pytest.raises(ValidationError):
        handle_report(admin=base["admin"], report=report, decision="dismiss", admin_note="")
    with pytest.raises(ValidationError):
        handle_report(admin=base["admin"], report=report, decision="invalid", admin_note="ملاحظة")
    with pytest.raises(PermissionDenied):
        handle_report(admin=base["client"], report=report, decision="dismiss", admin_note="ملاحظة")

    handled = handle_report(admin=base["staff"], report=report, decision="dismiss", admin_note="التقييم يطابق الواقع")
    assert handled.status == Report.Status.DISMISSED
    assert handled.sanction == ""
    assert handled.resolved_by_id == base["staff"].pk and handled.resolved_at is not None
    assert ModerationAction.objects.filter(report=report).count() == 0
    assert Notification.objects.filter(user=base["prov_user"], title__icontains="تمت معالجة بلاغك").exists()

    with pytest.raises(ValidationError):
        handle_report(admin=base["admin"], report=report, decision="dismiss", admin_note="مرة ثانية")


@pytest.mark.django_db
def test_handle_report_warning_and_suspend_sanctions(client, base):
    _, rev1 = make_review(base)
    rep1 = report_review(reporter=base["prov_user"], review=rev1, reason="كلام مسيء")

    with pytest.raises(ValidationError):
        handle_report(admin=base["admin"], report=rep1, decision="confirm", sanction="", admin_note="ملاحظة")
    rep1.refresh_from_db()
    assert rep1.status == Report.Status.OPEN

    handled1 = handle_report(
        admin=base["admin"], report=rep1, decision="confirm",
        sanction=Report.Sanction.WARNING, admin_note="تحذير بسبب الألفاظ المسيئة",
    )
    assert handled1.status == Report.Status.RESOLVED and handled1.sanction == Report.Sanction.WARNING
    assert handled1.review_id == rev1.pk
    ma1 = ModerationAction.objects.get(action=ModerationAction.ActionType.WARNING, report=rep1)
    assert ma1.user_id == base["client"].pk

    _, rev2 = make_review(base)
    rep2 = report_review(reporter=base["prov_user"], review=rev2, reason="سب وشتم")
    handled2 = handle_report(
        admin=base["admin"], report=rep2, decision="confirm",
        sanction=Report.Sanction.SUSPEND, duration_days=7,
        admin_note="تعليق لمدة أسبوع وحذف التقييم", remove_review=True,
    )
    assert handled2.status == Report.Status.RESOLVED
    assert handled2.sanction == Report.Sanction.SUSPEND
    assert handled2.review_id is None and handled2.review_removed is True
    assert not Review.objects.filter(pk=rev2.pk).exists()
    base["client"].refresh_from_db()
    assert is_user_suspended(base["client"]) is True
    assert ModerationAction.objects.filter(action=ModerationAction.ActionType.SUSPEND, report=rep2).exists()

    unsuspend_user(admin=base["admin"], user=base["client"])
    _, rev3 = make_review(base)
    rep3 = report_review(reporter=base["prov_user"], review=rev3, reason="بلاغ آخر")
    client.force_login(base["staff"])
    detail_url = reverse("dashboard:report_detail", args=[rep3.pk])
    assert client.get(detail_url).status_code == 200
    assert client.get(reverse("dashboard:report_list")).status_code == 200
    assert client.get(reverse("dashboard:report_list"), {"status": "all"}).status_code == 200

    resp = client.post(reverse("dashboard:report_handle", args=[rep3.pk]), data={
        "decision": "confirm", "sanction": Report.Sanction.WARNING, "admin_note": "تنبيه نهائي",
    })
    assert resp.status_code == 302
    rep3.refresh_from_db()
    assert rep3.status == Report.Status.RESOLVED and rep3.sanction == Report.Sanction.WARNING

    resp = client.post(reverse("dashboard:report_handle", args=[rep3.pk]), data={
        "decision": "dismiss", "admin_note": "",
    })
    assert resp.status_code == 302
    rep3.refresh_from_db()
    assert rep3.status == Report.Status.RESOLVED


@pytest.mark.django_db
def test_handle_report_delete_sanction_anonymizes_and_deletes_review(base):
    _, review = make_review(base)
    target_id = review.author_id
    report = report_review(reporter=base["prov_user"], review=review, reason="احتيال ونصب")

    handled = handle_report(
        admin=base["admin"], report=report, decision="confirm",
        sanction=Report.Sanction.DELETE, admin_note="حساب احتيالي يحذف فوراً", remove_review=True,
    )
    handled.refresh_from_db()
    assert handled.status == Report.Status.RESOLVED
    assert handled.sanction == Report.Sanction.DELETE
    assert handled.review_removed is True and handled.review_id is None
    assert not Review.objects.filter(pk=review.pk).exists()

    target = User.objects.get(pk=target_id)
    assert target.is_active is False and not target.has_usable_password()
    log = ModerationAction.objects.filter(action=ModerationAction.ActionType.DELETE, report=report).first()
    assert log is not None and log.user_id == target_id

    admin_client = Client()
    admin_client.force_login(base["admin"])
    resp = admin_client.get(reverse("dashboard:report_detail", args=[report.pk]))
    assert resp.status_code == 200
    assert "حساب احتيالي يحذف فوراً" in resp.content.decode()


# ---------------------------------------------------------------------------
# Pagination, French rendering, and Django admin integration
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_user_list_pagination_and_filters(client, base):
    for i in range(25):
        User.objects.create_user(f"+222{i + 56100000:08d}", password="Pass123456!", name=f"مستخدم رقم {i}")

    client.force_login(base["admin"])
    resp = client.get(reverse("dashboard:user_list"))
    assert resp.status_code == 200
    assert resp.context["page_obj"].paginator.num_pages >= 2
    assert len(resp.context["page_obj"].object_list) == 20

    resp2 = client.get(reverse("dashboard:user_list"), {"page": 2, "q": "مستخدم رقم"})
    assert resp2.status_code == 200
    assert resp2.context["q"] == "مستخدم رقم"

    q_resp = client.get(reverse("dashboard:user_list"), {"q": base["client"].phone})
    assert [u.pk for u in q_resp.context["page_obj"].object_list] == [base["client"].pk]


@pytest.mark.django_db
def test_dashboard_pages_render_in_french(client, base):
    dispute_m = make_mission(base, stage="in_progress")
    dispute_mission(user=base["client"], mission=dispute_m, reason="Motif du litige")
    _, review = make_review(base)
    report = report_review(reporter=base["prov_user"], review=review, reason="Abus")

    client.force_login(base["admin"])
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = "fr"
    checks = [
        (reverse("dashboard:index"), "Tableau de bord"),
        (reverse("dashboard:user_list"), "Gestion des utilisateurs"),
        (reverse("dashboard:user_detail", args=[base["client"].pk]), "Gérer le compte"),
        (reverse("dashboard:category_list"), "Catégories et métiers"),
        (reverse("dashboard:request_list"), "Gestion des demandes"),
        (reverse("dashboard:verification_list"), "Vérification des prestataires"),
        (reverse("dashboard:verification_detail", args=[base["provider2"].pk]), "Vérification des documents"),
        (reverse("dashboard:dispute_list"), "Gestion des litiges"),
        (reverse("dashboard:dispute_detail", args=[dispute_m.pk]), "Dossier du litige"),
        (reverse("dashboard:report_list"), "Signalements d'avis"),
        (reverse("dashboard:report_detail", args=[report.pk]), "Traiter le signalement"),
    ]
    for url, expected_fr in checks:
        resp = client.get(url)
        assert resp.status_code == 200, url
        assert b'dir="ltr"' in resp.content
        assert expected_fr in resp.content.decode(), f"missing {expected_fr!r} on {url}"


@pytest.mark.django_db
def test_django_admin_enhancements(client, base):
    submit_verification(user=base["prov_user2"], id_document=_upload("admin_cni.png"))
    client.force_login(base["admin"])

    for url in [
        "/admin/",
        "/admin/accounts/user/",
        "/admin/accounts/moderationaction/",
        "/admin/catalog/category/",
        "/admin/catalog/profession/",
        "/admin/catalog/city/",
        "/admin/profiles/providerprofile/",
        "/admin/reviews/review/",
        "/admin/reviews/report/",
        "/admin/requests_offers/mission/",
    ]:
        resp = client.get(url)
        assert resp.status_code == 200, f"{url} -> {resp.status_code}"

    mission = make_mission(base, stage="in_progress")
    assert client.get(f"/admin/requests_offers/mission/{mission.pk}/change/").status_code == 200

    _, review = make_review(base)
    rep = report_review(reporter=base["prov_user"], review=review, reason="test admin")
    assert client.get(f"/admin/reviews/report/{rep.pk}/change/").status_code == 200

    resp = client.post("/admin/profiles/providerprofile/", data={
        "action": "mark_verified", "_selected_action": [str(base["provider2"].pk)],
    })
    assert resp.status_code == 302
    base["provider2"].refresh_from_db()
    assert base["provider2"].verification_status == ProviderProfile.VerificationStatus.VERIFIED
    assert base["provider2"].verified_at is not None

    User.objects.filter(pk=base["client"].pk).update(failed_login_attempts=4, locked_until=timezone.now() + timedelta(minutes=10))
    resp = client.post("/admin/accounts/user/", data={
        "action": "unlock_accounts", "_selected_action": [str(base["client"].pk)],
    })
    assert resp.status_code == 302
    base["client"].refresh_from_db()
    assert base["client"].failed_login_attempts == 0 and base["client"].locked_until is None

    assert client.get("/admin/accounts/moderationaction/add/").status_code == 403
