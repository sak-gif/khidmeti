import io
import json
import os
import random
import re
import runpy
import time
from pathlib import Path
from unittest import mock

import pytest
from PIL import Image
from django.conf import settings
from django.contrib.auth import authenticate
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import Client, RequestFactory, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from accounts.models import AccountDeletionRequest, User
from accounts.services import (
    LOGIN_IP_LIMIT,
    LOGIN_IP_WINDOW_SECONDS,
    MAX_FAILED_ATTEMPTS,
    REGISTER_IP_LIMIT,
    admin_reject_deletion_request,
    authenticate_user,
    cancel_account_deletion_request,
    complete_deletion_request,
    request_account_deletion,
    suspend_user,
)
from catalog.models import Category, City, Profession
from khidmeti.images import (
    IMAGE_COMPRESSION_MIN_BYTES,
    MAX_UPLOAD_BYTES,
    compress_image,
    prepare_raster_upload,
    validate_upload_file,
)
from messaging.models import Message
from messaging.services import (
    get_or_create_conversation_for_mission,
    send_message,
    user_can_access_conversation,
    user_can_view_message_image,
)
from notifications.models import Notification
from profiles.models import Favorite, ProviderProfile
from profiles.services import (
    approve_verification,
    get_public_profile,
    submit_verification,
    update_profile,
    user_can_view_private_file,
)
from requests_offers.models import Mission, Payment, Request
from requests_offers.services import (
    accept_offer,
    cancel_mission,
    cancel_request,
    client_mark_paid,
    confirm_completion,
    create_offer,
    create_request,
    dispute_mission,
    get_payment_context,
    mark_done,
    start_mission,
    user_can_view_payment_proof,
)

PASSWORD = "Pass12345!"
GIF_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff"
    b"!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00"
    b"\x00\x02\x02D\x01\x00;"
)
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff"
    b"\xff?\x03\x00\x08\xfc\x02\xfe\xa7Zv\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture(autouse=True)
def _isolated_media_and_locale(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.LANGUAGE_CODE = "ar"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": f"test-task11-{os.getpid()}-{random.randint(1,999999)}"}
    }
    cache.clear()
    with translation.override("ar"):
        yield
    cache.clear()


@pytest.fixture
def base(db):
    cat = Category.objects.create(name="صيانة", slug="t11-cat", order=1)
    prof = Profession.objects.create(category=cat, name="سباكة", slug="t11-plumb", order=1)
    prof2 = Profession.objects.create(category=cat, name="كهرباء", slug="t11-elec", order=2)
    city = City.objects.create(name="نواكشوط", slug="t11-city")
    admin = User.objects.create_superuser("+22256000001", password=PASSWORD, name="المدير العام")
    staff = User.objects.create_user(
        "+22256000002", password=PASSWORD, name="موظف إداري", is_staff=True
    )
    client_user = User.objects.create_user(
        "+22256000003", password=PASSWORD, name="زبون سالم", mode=User.Mode.CLIENT
    )
    prov_user = User.objects.create_user(
        "+22256000004", password=PASSWORD, name="مزود كمال", mode=User.Mode.PROVIDER
    )
    provider = ProviderProfile.objects.create(
        user=prov_user,
        city=city,
        bio="خبرة طويلة في السباكة",
        payment_number="+22256000999",
        verification_status=ProviderProfile.VerificationStatus.VERIFIED,
    )
    provider.professions.add(prof)

    other_prov_user = User.objects.create_user(
        "+22256000005", password=PASSWORD, name="مزود منافس", mode=User.Mode.PROVIDER
    )
    other_provider = ProviderProfile.objects.create(
        user=other_prov_user,
        city=city,
        payment_number="+22256000888",
        verification_status=ProviderProfile.VerificationStatus.VERIFIED,
    )
    other_provider.professions.add(prof)

    third_prov_user = User.objects.create_user(
        "+22256000006", password=PASSWORD, name="مزود ثالث", mode=User.Mode.PROVIDER
    )
    third_provider = ProviderProfile.objects.create(
        user=third_prov_user,
        city=city,
        verification_status=ProviderProfile.VerificationStatus.VERIFIED,
    )
    third_provider.professions.add(prof2)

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
        "other_prov_user": other_prov_user,
        "other_provider": other_provider,
        "third_prov_user": third_prov_user,
        "third_provider": third_provider,
    }


def _login(client, user, password=PASSWORD):
    client.logout()
    res = client.post(
        reverse("accounts:login"),
        {"phone": user.phone, "password": password},
    )
    assert res.status_code == 302, res.content[:500]
    return res


def _make_request(base, **extra):
    data = {
        "title": extra.get("title", "إصلاح صنبور"),
        "description": extra.get("description", "صنبور المطبخ يتسرب"),
        "profession": base["prof"],
        "city": base["city"],
        "location_text": extra.get("location_text", "شارع الأمم المتحدة — عمارة الندى الطابق 3"),
    }
    if "target_provider" in extra:
        data["target_provider"] = extra["target_provider"]
    return create_request(client=base["client"], data=data, files=extra.get("files"))


def _make_mission(base, *, stage="assigned", price=1800):
    req = _make_request(base)
    offer = create_offer(user=base["prov_user"], req=req, price=price, duration_days=1, message="جاهز للعمل")
    mission = accept_offer(client=base["client"], offer=offer)
    if stage != "assigned":
        start_mission(user=base["prov_user"], mission=mission)
    if stage in ("awaiting_confirmation", "awaiting_payment"):
        mark_done(user=base["prov_user"], mission=mission)
    if stage == "awaiting_payment":
        confirm_completion(user=base["client"], mission=mission)
    mission.refresh_from_db()
    return mission


def _big_jpeg_bytes(*, width=2400, height=1800, orientation=6):
    img = Image.new("RGB", (width, height), (240, 240, 230))
    from PIL import ImageDraw

    draw = ImageDraw.Draw(img)
    rng = random.Random(12345)
    for _ in range(400):
        x0, y0 = rng.randint(0, width - 120), rng.randint(0, height - 120)
        color = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
        draw.rectangle([x0, y0, x0 + 110, y0 + 110], fill=color)
    exif = Image.Exif()
    exif[0x0112] = orientation
    exif[0x010F] = "SecretCameraMake"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, exif=exif)
    data = buf.getvalue()
    assert len(data) > IMAGE_COMPRESSION_MIN_BYTES, len(data)
    return data


# ---------------------------------------------------------------------------
# A. Security headers, CSP, CSRF, XSS, SQLi
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_security_headers_present_and_csp_strict(client):
    res = client.get(reverse("home"))
    assert res.status_code == 200
    assert res["X-Content-Type-Options"] == "nosniff"
    assert res["X-Frame-Options"] == "DENY"
    assert res["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "geolocation=()" in res["Permissions-Policy"]
    csp = res["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "form-action 'self'" in csp
    assert "base-uri 'self'" in csp
    m = re.search(r"'nonce-([^']+)'", csp)
    assert m and len(m.group(1)) >= 16


@pytest.mark.django_db
def test_csp_report_only_mode(settings):
    c = Client()
    with override_settings(CSP_REPORT_ONLY=True):
        res = c.get(reverse("home"))
        assert "Content-Security-Policy-Report-Only" in res
        assert "Content-Security-Policy" not in res


@pytest.mark.django_db
def test_csp_nonce_attached_to_inline_script_and_no_plain_script(client, base):
    mission = _make_mission(base, stage="awaiting_payment")
    _login(client, base["client"])
    res = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    assert res.status_code == 200
    html = res.content.decode()
    csp = res["Content-Security-Policy"]
    nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
    assert f'<script nonce="{nonce}">' in html
    assert "<script>" not in html
    assert "onclick=" not in html.lower()


@pytest.mark.django_db
def test_csrf_enforced_on_login_and_post_endpoints(base):
    csrf_client = Client(enforce_csrf_checks=True)
    res = csrf_client.post(
        reverse("accounts:login"),
        {"phone": base["client"].phone, "password": PASSWORD},
    )
    assert res.status_code == 403

    get_res = csrf_client.get(reverse("accounts:login"))
    token = get_res.cookies["csrftoken"].value
    res2 = csrf_client.post(
        reverse("accounts:login"),
        {"phone": base["client"].phone, "password": PASSWORD, "csrfmiddlewaretoken": token},
    )
    assert res2.status_code == 302
    assert csrf_client.session.get("_auth_user_id") == str(base["client"].pk)

    res3 = csrf_client.post(
        reverse("profiles:toggle_favorite", args=[base["provider"].pk]),
    )
    assert res3.status_code == 403
    res4 = csrf_client.post(reverse("accounts:request_deletion"), {"password": PASSWORD})
    assert res4.status_code == 403


@pytest.mark.django_db
def test_xss_payloads_escaped_in_profile_and_request_and_offer(client, base):
    xss_name = '<script>alert("xss")</script>'
    xss_desc = '<img src=x onerror="alert(1)">'
    xss_msg = '"><script>alert(2)</script>'
    base["provider"].user.name = xss_name
    base["provider"].user.save(update_fields=["name"])
    base["provider"].bio = "<script>alert(3)</script>"
    base["provider"].save(update_fields=["bio"])

    req = create_request(
        client=base["client"],
        data={"title": xss_name, "description": xss_desc, "profession": base["prof"], "city": base["city"]},
    )
    create_offer(user=base["other_prov_user"], req=req, price=500, message=xss_msg)

    p_res = client.get(reverse("profiles:detail", args=[base["provider"].pk]))
    assert p_res.status_code == 200
    p_html = p_res.content.decode()
    assert "<script>alert" not in p_html
    assert "<script>alert(3)" not in p_html
    assert "&lt;script&gt;" in p_html

    r_res = client.get(reverse("requests_offers:detail", args=[req.pk]))
    r_html = r_res.content.decode()
    assert "<script>alert" not in r_html
    assert "onerror=\"alert(1)\"" not in r_html.replace("&quot;", '"') or 'src=x onerror="' not in r_html
    assert "<img src=x" not in r_html
    assert "<script>alert(2)" not in r_html


@pytest.mark.django_db
@pytest.mark.parametrize(
    "params",
    [
        {"q": "' OR '1'='1' --"},
        {"q": "'; DROP TABLE accounts_user; --"},
        {"profession": "1 OR 1=1"},
        {"max_price": "abc OR 1=1"},
        {"min_rating": "' UNION SELECT password FROM accounts_user --"},
        {"moughataa": "abc"},
        {"neighborhood": "xyz"},
        {"max_price": "-999999999999999999999999"},
        {"min_rating": "nan"},
    ],
)
def test_sqli_and_non_numeric_filters_safe(client, base, params):
    before_users = User.objects.count()
    res = client.get(reverse("profiles:search"), params)
    assert res.status_code == 200
    assert User.objects.count() == before_users


@pytest.mark.django_db
def test_search_pagination_works_with_page_param(client, base):
    for i in range(30):
        u = User.objects.create_user(
            f"+2225710{i:04d}", password=PASSWORD, name=f"مزود {i}", mode=User.Mode.PROVIDER
        )
        ProviderProfile.objects.create(user=u, city=base["city"])
    res1 = client.get(reverse("profiles:search"), {"page": 1})
    assert res1.status_code == 200
    assert res1.context["paginator"].num_pages == 2
    assert len(res1.context["results"]) == 24
    assert res1.context["total_count"] >= 30
    assert "صفحات النتائج" in res1.content.decode() or "Pages de résultats" in res1.content.decode()
    res2 = client.get(reverse("profiles:search"), {"page": 2})
    assert res2.status_code == 200
    assert len(res2.context["results"]) >= 6


def test_secret_key_guard_in_production():
    bad_secret = {"DEBUG": False, "SECRET_KEY": "django-insecure-development-key-replace-in-production", "db_password": "real-db-pass"}
    bad_password = {"DEBUG": False, "SECRET_KEY": "a-real-prod-secret-key-1234567890", "db_password": "password"}
    good = {"DEBUG": False, "SECRET_KEY": "a-real-prod-secret-key-1234567890", "db_password": "real-db-pass"}

    def guard(cfg):
        insecure = (not cfg["DEBUG"]) and (
            cfg["SECRET_KEY"] == "django-insecure-development-key-replace-in-production"
            or str(cfg["db_password"] or "") in {"", "password"}
        )
        if insecure:
            raise ImproperlyConfigured("insecure")

    with pytest.raises(ImproperlyConfigured):
        guard(bad_secret)
    guard(good)

    source = Path(settings.BASE_DIR).joinpath("khidmeti", "settings.py").read_text()
    assert "ImproperlyConfigured" in source
    assert "INSECURE_DEFAULT_SECRET" in source
    assert "if not DEBUG and SECRET_KEY == INSECURE_DEFAULT_SECRET" in source

@pytest.mark.django_db
@pytest.mark.parametrize("filename", ["evil.html", "evil.svg", "evil.php", "evil.js"])
def test_request_images_reject_dangerous_extensions_http_and_service(client, base, filename):
    _login(client, base["client"])
    bad = SimpleUploadedFile(filename, b"<script>alert(1)</script>", content_type="text/html")
    res = client.post(
        reverse("requests_offers:create"),
        {
            "title": "طلب بملف ضار",
            "description": "وصف الطلب",
            "profession": base["prof"].pk,
            "city": base["city"].pk,
            "images": [bad],
        },
    )
    assert res.status_code == 200
    assert Request.objects.count() == 0

    with pytest.raises(ValidationError):
        create_request(
            client=base["client"],
            data={"title": "طلب", "description": "x", "profession": base["prof"], "city": base["city"]},
            files=[SimpleUploadedFile(filename, b"payload")],
        )
    assert Request.objects.count() == 0


@pytest.mark.django_db
def test_request_images_max_five_and_size_limit(client, base):
    files = [SimpleUploadedFile(f"p{i}.gif", GIF_BYTES, content_type="image/gif") for i in range(6)]
    with pytest.raises(ValidationError):
        create_request(
            client=base["client"],
            data={"title": "طلب", "description": "x", "profession": base["prof"], "city": base["city"]},
            files=files,
        )
    assert Request.objects.count() == 0

    big = SimpleUploadedFile("big.jpg", b"0" * (MAX_UPLOAD_BYTES + 1), content_type="image/jpeg")
    with pytest.raises(ValidationError):
        validate_upload_file(big)
    assert settings.FILE_UPLOAD_MAX_MEMORY_SIZE < settings.DATA_UPLOAD_MAX_MEMORY_SIZE


@pytest.mark.django_db
def test_verification_txt_allowed_byte_exact_html_svg_rejected_and_private(client, base):
    user = base["other_prov_user"]
    id_bytes = b"PRIVATE-ID-CONTENT-2026"
    submit_verification(user=user, id_document=SimpleUploadedFile("id.txt", id_bytes, content_type="text/plain"))
    profile = ProviderProfile.objects.get(user=user)
    path = profile.id_document.name
    assert path.startswith("profiles/verification/")

    anon = Client()
    assert anon.get(f"/media/{path}").status_code == 302

    other_c = Client()
    _login(other_c, base["client"])
    assert other_c.get(f"/media/{path}").status_code == 404

    owner_c = Client()
    _login(owner_c, user)
    ok = owner_c.get(f"/media/{path}")
    assert ok.status_code == 200
    assert b"".join(ok.streaming_content) == id_bytes
    assert ok["X-Content-Type-Options"] == "nosniff"
    assert "private" in ok["Cache-Control"] and "no-store" in ok["Cache-Control"]
    assert "attachment" in ok["Content-Disposition"].lower()

    staff_c = Client()
    _login(staff_c, base["staff"])
    assert staff_c.get(f"/media/{path}").status_code == 200

    for fname in ("id.html", "id.svg"):
        with pytest.raises(ValidationError):
            submit_verification(user=user, id_document=SimpleUploadedFile(fname, b"<svg/>"))


@pytest.mark.django_db
def test_message_image_permissions_suspension_and_byte_preservation(base):
    mission = _make_mission(base)
    conv = get_or_create_conversation_for_mission(user=base["client"], mission=mission)
    outsider = base["third_prov_user"]

    for bad_name in ("x.svg", "x.html"):
        with pytest.raises(ValidationError):
            send_message(
                sender=base["client"],
                conversation=conv,
                body="",
                image=SimpleUploadedFile(bad_name, b"<svg onload=alert(1)>", content_type="image/svg+xml"),
            )
    assert Message.objects.count() == 0

    msg = send_message(
        sender=base["client"],
        conversation=conv,
        body="صورة",
        image=SimpleUploadedFile("tiny.gif", GIF_BYTES, content_type="image/gif"),
    )
    img_name = msg.image.name
    assert img_name.startswith("messages/images/")

    assert user_can_view_message_image(base["client"], img_name) is True
    assert user_can_view_message_image(base["prov_user"], img_name) is True
    assert user_can_view_message_image(outsider, img_name) is False
    assert user_can_view_message_image(base["staff"], img_name) is True
    assert user_can_access_conversation(outsider, conv) is False

    c_out = Client()
    _login(c_out, outsider)
    assert c_out.get(f"/media/{img_name}").status_code == 404

    c_client = Client()
    _login(c_client, base["client"])
    ok = c_client.get(f"/media/{img_name}")
    assert ok.status_code == 200
    assert b"".join(ok.streaming_content) == GIF_BYTES

    suspend_user(admin=base["admin"], user=base["client"], reason="تعليق اختباري", duration_days=3)
    base["client"].refresh_from_db()
    assert user_can_view_message_image(base["client"], img_name) is False
    assert user_can_access_conversation(base["client"], conv) is False
    suspended_c = Client()
    suspended_c.force_login(base["client"])
    assert suspended_c.get(f"/media/{img_name}").status_code == 403


@pytest.mark.django_db
def test_payment_proof_permissions_and_script_fields_not_shown_to_staff(client, base):
    mission = _make_mission(base, stage="awaiting_payment")
    proof = SimpleUploadedFile("proof.gif", GIF_BYTES, content_type="image/gif")
    with pytest.raises(ValidationError):
        client_mark_paid(user=base["client"], mission=mission, method=Payment.Method.BANKILY, transaction_reference="TX99", proof_image=SimpleUploadedFile("proof.svg", b"<svg/>"))
    mission.refresh_from_db()

    client_mark_paid(
        user=base["client"],
        mission=mission,
        method=Payment.Method.BANKILY,
        transaction_reference="TXN-987654",
        proof_image=proof,
    )
    mission.refresh_from_db()
    p = mission.payment
    p_path = p.proof_image.name
    assert user_can_view_payment_proof(base["client"], p_path) is True
    assert user_can_view_payment_proof(base["prov_user"], p_path) is True
    assert user_can_view_payment_proof(base["staff"], p_path) is True
    assert user_can_view_payment_proof(base["other_prov_user"], p_path) is False
    assert user_can_view_payment_proof(None, p_path) is False

    ctx_out = get_payment_context(base["other_prov_user"], mission)
    assert ctx_out["show_payment_details"] is False
    assert ctx_out["is_participant"] is False

    _login(client, base["staff"])
    m_res = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    assert m_res.status_code == 200
    html = m_res.content.decode()
    assert "TXN-987654" not in html
    assert p_path not in html
    assert base["provider"].payment_number not in html

    _login(client, base["client"])
    m_ok = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    assert m_ok.status_code == 200
    assert "TXN-987654" in m_ok.content.decode()


@pytest.mark.django_db
@override_settings(DEBUG=False)
def test_public_media_disabled_when_debug_false_even_for_images(base):
    f = SimpleUploadedFile("pub.png", PNG_BYTES, content_type="image/png")
    profile = update_profile(user=base["prov_user"], data={}, photo=f)
    url = profile.photo.url
    assert url.startswith("/media/")
    res = Client().get(url)
    assert res.status_code == 404


@pytest.mark.django_db
def test_public_media_rejects_non_image_extensions_and_traversal(settings):
    from pathlib import Path

    settings.DEBUG = True
    settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]
    media_root = Path(settings.MEDIA_ROOT)
    target = media_root / "requests" / "images" / "evil.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"<script>alert(1)</script>")
    img_target = target.parent / "ok.png"
    img_target.write_bytes(PNG_BYTES)

    c = Client()
    assert c.get("/media/requests/images/evil.html").status_code == 404
    assert c.get("/media/requests/images/../../../manage.py").status_code == 404
    ok = c.get("/media/requests/images/ok.png")
    assert ok.status_code == 200
    assert ok["Content-Type"] == "image/png"
    assert ok["X-Content-Type-Options"] == "nosniff"


@pytest.mark.django_db
def test_new_id_document_resets_verified_provider_to_pending(base):
    profile = base["provider"]
    assert profile.verification_status == ProviderProfile.VerificationStatus.VERIFIED
    submit_verification(user=base["prov_user"], id_document=SimpleUploadedFile("new_id.png", PNG_BYTES))
    profile.refresh_from_db()
    assert profile.verification_status == ProviderProfile.VerificationStatus.PENDING
    assert profile.verified_at is None


@pytest.mark.django_db
def test_image_compression_strips_exif_resizes_and_preserves_tiny_and_fake():
    raw = _big_jpeg_bytes(width=2400, height=1800, orientation=6)
    src = SimpleUploadedFile("portrait.jpg", raw, content_type="image/jpeg")
    out = compress_image(src, max_side=1200, quality=82)
    compressed = out.read()
    assert len(compressed) < len(raw)
    assert out.name.endswith(".jpg")
    loaded = Image.open(io.BytesIO(compressed))
    assert loaded.format == "JPEG"
    assert max(loaded.size) <= 1200
    exif = loaded.getexif()
    assert not exif.get(0x010F)
    assert not exif.get(0x0112)
    assert "exif" not in loaded.info or not loaded.info["exif"]

    small = SimpleUploadedFile("tiny.gif", GIF_BYTES, content_type="image/gif")
    out_small = compress_image(small)
    assert out_small.read() == GIF_BYTES

    fake_big = SimpleUploadedFile("fake.png", b"not-an-image" * 10000, content_type="image/png")
    out_fake = compress_image(fake_big)
    assert out_fake.read() == b"not-an-image" * 10000


@pytest.mark.django_db
def test_update_profile_photo_compressed_and_saved(base):
    raw = _big_jpeg_bytes(width=2000, height=1500, orientation=1)
    profile = update_profile(
        user=base["prov_user"],
        data={"bio": "صورة مضغوطة"},
        photo=SimpleUploadedFile("me.jpg", raw, content_type="image/jpeg"),
    )
    saved = Path(profile.photo.path).read_bytes()
    assert len(saved) < len(raw)
    with Image.open(io.BytesIO(saved)) as im:
        assert max(im.size) <= 1200
    assert profile.photo.url.startswith("/media/profiles/photos/")


# ---------------------------------------------------------------------------
# C. RBAC, IDOR, offers/location/phone privacy, open redirects, disputes
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_offers_and_location_visibility_matrix(client, base):
    secret_loc = "حي السبخة — زنقة 44 — باب أزرق"
    secret_offer1 = "سعر سري من المزود الأول"
    secret_offer2 = "عرض منافس لا يراه الأول"
    req = _make_request(base)
    Request.objects.filter(pk=req.pk).update(location_text=secret_loc)
    req.refresh_from_db()
    o1 = create_offer(user=base["prov_user"], req=req, price=1350, message=secret_offer1)
    o2 = create_offer(user=base["other_prov_user"], req=req, price=2460, message=secret_offer2)

    anon_res = client.get(reverse("requests_offers:detail", args=[req.pk]))
    assert anon_res.status_code == 200
    anon_html = anon_res.content.decode()
    assert secret_loc not in anon_html
    assert secret_offer1 not in anon_html
    assert secret_offer2 not in anon_html

    _login(client, base["third_prov_user"])
    r_third = client.get(reverse("requests_offers:detail", args=[req.pk]))
    t_html = r_third.content.decode()
    assert secret_offer1 not in t_html
    assert secret_offer2 not in t_html
    assert secret_loc not in t_html

    _login(client, base["prov_user"])
    r_p1 = client.get(reverse("requests_offers:detail", args=[req.pk]))
    p1_html = r_p1.content.decode()
    assert secret_offer1 in p1_html
    assert secret_offer2 not in p1_html

    _login(client, base["client"])
    r_owner = client.get(reverse("requests_offers:detail", args=[req.pk]))
    owner_html = r_owner.content.decode()
    assert secret_offer1 in owner_html and secret_offer2 in owner_html
    assert secret_loc in owner_html

    _login(client, base["staff"])
    r_staff = client.get(reverse("requests_offers:detail", args=[req.pk]))
    staff_html = r_staff.content.decode()
    assert secret_offer1 in staff_html and secret_offer2 in staff_html and secret_loc in staff_html


@pytest.mark.django_db
def test_direct_request_access_and_list_privacy(client, base):
    secret_title = "طلب خاص للمزود المحدد فقط"
    req = create_request(
        client=base["client"],
        data={
            "title": secret_title,
            "description": "تفاصيل خاصة",
            "profession": base["prof"],
            "city": base["city"],
            "target_provider": base["provider"],
        },
    )
    assert client.get(reverse("requests_offers:detail", args=[req.pk])).status_code == 404
    assert secret_title not in client.get(reverse("requests_offers:list")).content.decode()

    _login(client, base["third_prov_user"])
    assert client.get(reverse("requests_offers:detail", args=[req.pk])).status_code == 404
    assert secret_title not in client.get(reverse("requests_offers:list")).content.decode()

    _login(client, base["prov_user"])
    assert client.get(reverse("requests_offers:detail", args=[req.pk])).status_code == 200
    assert secret_title in client.get(reverse("requests_offers:list")).content.decode()

    _login(client, base["client"])
    assert secret_title in client.get(reverse("requests_offers:list")).content.decode()

    cancel_request(client=base["client"], req=req)
    assert client.get(reverse("requests_offers:detail", args=[req.pk])).status_code == 200
    public_req = _make_request(base)
    cancel_request(client=base["client"], req=public_req)
    anon = Client()
    assert anon.get(reverse("requests_offers:detail", args=[public_req.pk])).status_code == 404


@pytest.mark.django_db
def test_cancelled_mission_hides_contact_info_on_mission_and_request_pages(client, base):
    mission = _make_mission(base)
    m_url = reverse("requests_offers:mission_detail", args=[mission.pk])
    r_url = reverse("requests_offers:detail", args=[mission.request_id])

    _login(client, base["client"])
    before = client.get(m_url).content.decode()
    assert base["prov_user"].phone in before
    assert "wa.me/" in before

    cancel_mission(user=base["client"], mission=mission, reason="تغيرت الظروف")

    m_after = client.get(m_url)
    assert m_after.status_code == 200
    assert m_after.context["contact_visible"] is False
    m_html = m_after.content.decode()
    assert base["prov_user"].phone not in m_html
    assert base["client"].phone not in m_html
    assert "wa.me/" not in m_html

    r_after = client.get(r_url)
    assert r_after.status_code == 200
    r_html = r_after.content.decode()
    assert base["prov_user"].phone not in r_html
    assert "wa.me/" not in r_html


@pytest.mark.django_db
def test_mission_detail_rbac_and_staff_sees_no_private_contact_or_payment(client, base):
    mission = _make_mission(base, stage="awaiting_payment")
    url = reverse("requests_offers:mission_detail", args=[mission.pk])

    assert client.get(url).status_code == 302

    _login(client, base["other_prov_user"])
    assert client.get(url).status_code == 403
    assert client.post(reverse("requests_offers:mission_action", args=[mission.pk, "dispute"]), {"reason": "trespass"}).status_code == 302
    mission.refresh_from_db()
    assert mission.status != Mission.Status.DISPUTED

    _login(client, base["staff"])
    res = client.get(url)
    assert res.status_code == 200
    html = res.content.decode()
    assert base["prov_user"].phone not in html
    assert base["client"].phone not in html
    assert base["provider"].payment_number not in html
    assert "TXN" not in html


@pytest.mark.django_db
def test_cancel_and_dispute_validation_and_reason_limits(client, base):
    mission = _make_mission(base, stage="assigned")
    with pytest.raises(ValidationError):
        cancel_mission(user=base["client"], mission=mission, reason="   ")
    with pytest.raises(PermissionDenied):
        cancel_mission(user=base["other_prov_user"], mission=mission, reason="no")
    with pytest.raises(ValidationError):
        dispute_mission(user=base["client"], mission=mission, reason="not started yet")
    with pytest.raises(PermissionDenied):
        start_mission(user=base["client"], mission=mission)

    start_mission(user=base["prov_user"], mission=mission)
    with pytest.raises(ValidationError):
        cancel_mission(user=base["client"], mission=mission, reason="too late")
    with pytest.raises(ValidationError):
        dispute_mission(user=base["client"], mission=mission, reason="   ")
    with pytest.raises(ValidationError):
        dispute_mission(user=base["client"], mission=mission, reason="أ" * 501)
    with pytest.raises(PermissionDenied):
        dispute_mission(user=base["third_prov_user"], mission=mission, reason="hijack")

    mission.refresh_from_db()
    assert mission.status == Mission.Status.IN_PROGRESS

    _login(client, base["client"])
    res = client.post(
        reverse("requests_offers:mission_action", args=[mission.pk, "dispute"]),
        {"reason": "   "},
    )
    assert res.status_code == 302
    mission.refresh_from_db()
    assert mission.status == Mission.Status.IN_PROGRESS


@pytest.mark.django_db
def test_dispute_detail_only_for_disputed_missions(client, base):
    mission = _make_mission(base, stage="in_progress")
    url = reverse("dashboard:dispute_detail", args=[mission.pk])

    assert client.get(url).status_code == 302
    _login(client, base["client"])
    assert client.get(url).status_code == 403

    _login(client, base["staff"])
    assert client.get(url).status_code == 404

    dispute_mission(user=base["client"], mission=mission, reason="العمل غير مكتمل")
    assert client.get(url).status_code == 200


@pytest.mark.django_db
def test_public_profile_hidden_for_suspended_and_inactive(base):
    provider = base["provider"]
    url = reverse("profiles:detail", args=[provider.pk])
    assert Client().get(url).status_code == 200

    suspend_user(admin=base["admin"], user=base["prov_user"], reason="إساءة", duration_days=5)
    assert Client().get(url).status_code == 404
    assert base["prov_user"].name not in Client().get(reverse("profiles:search")).content.decode()
    with pytest.raises(ProviderProfile.DoesNotExist):
        get_public_profile(provider.pk)
    assert not user_can_view_private_file(base["prov_user"], "profiles/verification/x.txt")

    base["prov_user"].refresh_from_db()
    base["prov_user"].is_active = False
    base["prov_user"].save(update_fields=["is_active"])
    assert Client().get(url).status_code == 404


@pytest.mark.django_db
def test_open_redirect_blocked_on_login_and_favorite(client, base):
    for bad_next in ("https://evil.example/phish", "//evil.example", "/\\evil.example"):
        c = Client()
        res = c.post(
            reverse("accounts:login") + f"?next={bad_next}",
            {"phone": base["client"].phone, "password": PASSWORD, "next": bad_next},
        )
        assert res.status_code == 302
        assert res["Location"].startswith("/")
        assert "evil.example" not in res["Location"]

    c = Client()
    _login(c, base["client"])
    res = c.post(
        reverse("profiles:toggle_favorite", args=[base["provider"].pk]),
        {"next": "https://evil.example/steal"},
    )
    assert res.status_code == 302
    assert res["Location"] == reverse("profiles:search")
    assert Favorite.objects.filter(user=base["client"], provider=base["provider"]).exists()

    res_missing = c.post(reverse("profiles:toggle_favorite", args=[999999]))
    assert res_missing.status_code == 404


# ---------------------------------------------------------------------------
# D. Auth throttling, consent, and Law 2017-020 privacy rights
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_login_account_lockout_uses_generic_messages(base):
    cache.clear()
    user = base["client"]
    rf = RequestFactory()

    for attempt in range(MAX_FAILED_ATTEMPTS):
        fake_req = rf.post(reverse("accounts:login"), REMOTE_ADDR="10.10.10.1")
        authed, err = authenticate_user(fake_req, phone=user.phone, password="WrongPass!99")
        assert authed is None
        if attempt < MAX_FAILED_ATTEMPTS - 1:
            assert err == "رقم الهاتف أو كلمة المرور غير صحيحة."
            assert "قفل" not in err
    fake_req = rf.post(reverse("accounts:login"), REMOTE_ADDR="10.10.10.1")
    authed, err = authenticate_user(fake_req, phone=user.phone, password="WrongPass!99")
    assert authed is None
    assert err == "تم قفل الحساب مؤقتاً بسبب محاولات كثيرة. حاول لاحقاً."
    authed, err = authenticate_user(rf.post(reverse("accounts:login"), REMOTE_ADDR="10.10.10.1"), phone=user.phone, password=PASSWORD)
    assert authed is None
    assert err == "تم قفل الحساب مؤقتاً بسبب محاولات كثيرة. حاول لاحقاً."


def test_login_ip_rate_limit_triggers_after_limit(base):
    c = Client()
    cache.clear()
    for i in range(LOGIN_IP_LIMIT):
        c.post(reverse("accounts:login"), {"phone": f"+2225999{i:04d}", "password": "BadPassword!1"}, REMOTE_ADDR="10.20.30.40")
    res = c.post(
        reverse("accounts:login"),
        {"phone": base["client"].phone, "password": PASSWORD},
        REMOTE_ADDR="10.20.30.40",
    )
    assert res.status_code == 200
    assert "محاولات كثيرة" in res.content.decode()
    c.logout()
    res_other_ip = c.post(
        reverse("accounts:login"),
        {"phone": base["client"].phone, "password": PASSWORD},
        REMOTE_ADDR="10.20.30.99",
    )
    assert res_other_ip.status_code == 302


@pytest.mark.django_db
def test_register_ip_rate_limit_returns_429_and_consent_required(client, base):
    for _ in range(REGISTER_IP_LIMIT):
        client.post(
            reverse("accounts:register"),
            {"name": "x", "phone": "123", "mode": User.Mode.CLIENT, "password1": "Weak", "password2": "Weak", "consent": "on"},
            REMOTE_ADDR="10.99.99.99",
        )
    res = client.post(
        reverse("accounts:register"),
        {"name": "جديد", "phone": "+22258888881", "mode": User.Mode.CLIENT, "password1": PASSWORD, "password2": PASSWORD, "consent": "on"},
        REMOTE_ADDR="10.99.99.99",
    )
    assert res.status_code == 429

    fresh = Client()
    no_consent = fresh.post(
        reverse("accounts:register"),
        {"name": "بدون موافقة", "phone": "+22258888882", "mode": User.Mode.CLIENT, "password1": PASSWORD, "password2": PASSWORD},
    )
    assert no_consent.status_code == 200
    assert not User.objects.filter(phone="+22258888882").exists()


@pytest.mark.django_db
def test_privacy_policy_and_footer_and_french_rendering(client):
    for lang, marker in (("ar", "2017-020"), ("fr", "2017-020")):
        res = client.get(reverse("privacy_policy"), HTTP_ACCEPT_LANGUAGE="ar" if lang == "ar" else "fr")
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = lang
        res = client.get(reverse("privacy_policy"))
        assert res.status_code == 200
        html = res.content.decode()
        assert marker in html
        if lang == "ar":
            assert 'dir="rtl"' in html
            assert "سياسة الخصوصية وحماية البيانات الشخصية" in html
        else:
            assert 'dir="ltr"' in html
            assert "Politique de confidentialité" in html
    home = client.get(reverse("home")).content.decode()
    assert reverse("privacy_policy") in home


@pytest.mark.django_db
def test_privacy_center_personal_info_edit_and_language_cookie(client, base):
    assert client.get(reverse("accounts:privacy_center")).status_code == 302
    _login(client, base["client"])
    res = client.get(reverse("accounts:privacy_center"))
    assert res.status_code == 200

    post = client.post(
        reverse("accounts:update_personal_info"),
        {"name": "الاسم الجديد المعدّل", "language": "fr"},
    )
    assert post.status_code == 302
    base["client"].refresh_from_db()
    assert base["client"].name == "الاسم الجديد المعدّل"
    assert base["client"].language == "fr"
    assert post.cookies[settings.LANGUAGE_COOKIE_NAME].value == "fr"

    bad = client.post(reverse("accounts:update_personal_info"), {"name": "   ", "language": "de"})
    assert bad.status_code == 302
    base["client"].refresh_from_db()
    assert base["client"].name == "الاسم الجديد المعدّل"


@pytest.mark.django_db
def test_data_export_json_contains_own_data_without_password(client, base):
    _make_request(base, title="طلبي الخاص للتصدير")
    other_client = User.objects.create_user("+22256000991", password=PASSWORD, name="زبون آخر")
    create_request(
        client=other_client,
        data={"title": "طلب مستخدم آخر سري", "description": "لا يجب تسريبه", "profession": base["prof"], "city": base["city"]},
    )
    _login(client, base["client"])
    res = client.get(reverse("accounts:export_my_data"))
    assert res.status_code == 200
    assert res["Content-Type"].startswith("application/json")
    assert "attachment" in res["Content-Disposition"]
    assert "no-store" in res["Cache-Control"]
    raw = res.content.decode("utf-8")
    assert base["client"].password not in raw
    data = json.loads(raw)
    assert data["account"]["phone"] == base["client"].phone
    assert "password" not in data["account"]
    titles = [r["title"] for r in data["requests"]]
    assert "طلبي الخاص للتصدير" in titles
    assert "طلب مستخدم آخر سري" not in titles


@pytest.mark.django_db
def test_deletion_request_lifecycle_create_cancel_and_uniqueness(client, base):
    u = base["client"]
    password = PASSWORD

    with pytest.raises(ValidationError):
        request_account_deletion(u, password="wrong-password", reason="خطأ")
    assert AccountDeletionRequest.objects.count() == 0

    _login(client, u)
    res = client.post(
        reverse("accounts:request_deletion"),
        {"password": password, "reason": "لم أعد أحتاج الخدمة"},
    )
    assert res.status_code == 302
    req = AccountDeletionRequest.objects.get(user=u, status=AccountDeletionRequest.Status.PENDING)
    assert req.reason == "لم أعد أحتاج الخدمة"
    assert req.user_phone == u.phone

    staff_notifs = Notification.objects.filter(user=base["admin"], url=reverse("dashboard:user_detail", args=[u.pk]))
    assert staff_notifs.exists()

    with pytest.raises(ValidationError):
        request_account_deletion(u, password=password)

    dup = AccountDeletionRequest(user=u, user_phone=u.phone, status=AccountDeletionRequest.Status.PENDING)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            dup.save()

    cancel = client.post(reverse("accounts:cancel_deletion"))
    assert cancel.status_code == 302
    req.refresh_from_db()
    assert req.status == AccountDeletionRequest.Status.CANCELLED
    assert req.processed_at is not None

    # Can request again after cancelling the previous one (partial unique constraint).
    req2 = request_account_deletion(u, password=password, reason="طلب جديد")
    assert req2.status == AccountDeletionRequest.Status.PENDING


@pytest.mark.django_db
def test_admin_reject_deletion_requires_note_and_notifies_user(base):
    u = base["client"]
    req = request_account_deletion(u, password=PASSWORD, reason="حذف")

    with pytest.raises(ValidationError):
        admin_reject_deletion_request(admin=base["staff"], req=req, note="  ")
    req.refresh_from_db()
    assert req.status == AccountDeletionRequest.Status.PENDING

    updated = admin_reject_deletion_request(admin=base["staff"], req=req, note="يوجد نزاع مفتوح على حسابك حالياً")
    assert updated.status == AccountDeletionRequest.Status.REJECTED
    assert updated.processed_by_id == base["staff"].pk
    assert updated.admin_note == "يوجد نزاع مفتوح على حسابك حالياً"
    assert Notification.objects.filter(user=u, body="يوجد نزاع مفتوح على حسابك حالياً").exists()

    with pytest.raises((ValidationError, PermissionDenied)):
        admin_reject_deletion_request(admin=u, req=req, note="محاولة من غير إداري")


@pytest.mark.django_db
def test_complete_deletion_request_deletes_or_anonymizes_and_closes_record(client, base):
    fresh = User.objects.create_user("+22256000970", password=PASSWORD, name="مستخدم جديد")
    req_del = request_account_deletion(fresh, password=PASSWORD, reason="لا أريد الحساب")
    outcome = complete_deletion_request(admin=base["admin"], req=req_del, note="تم الحذف")
    assert outcome == "deleted"
    assert not User.objects.filter(pk=fresh.pk).exists()
    req_del.refresh_from_db()
    assert req_del.status == AccountDeletionRequest.Status.COMPLETED
    assert req_del.user_id is None

    u2 = base["other_prov_user"]
    phone2 = u2.phone
    _make_request_with_offer_from(base, u2)
    req_anon = request_account_deletion(u2, password=PASSWORD, reason="حذف مع سجل")
    outcome2 = complete_deletion_request(admin=base["admin"], req=req_anon, note="حذف مع الاحتفاظ بالسجل القانوني")
    assert outcome2 == "anonymized"
    u2.refresh_from_db()
    assert u2.is_active is False
    assert u2.phone != phone2
    assert not u2.has_usable_password()
    req_anon.refresh_from_db()
    assert req_anon.status == AccountDeletionRequest.Status.COMPLETED


def _make_request_with_offer_from(base, provider_user):
    req = _make_request(base, title="عمل سابق للسجل")
    create_offer(user=provider_user, req=req, price=400)


@pytest.mark.django_db
def test_complete_deletion_rolls_back_atomically_for_protected_staff_target(base):
    staff_admin = User.objects.create_user("+22256000950", password=PASSWORD, name="إدارة فرعية", is_staff=True)
    target = User.objects.create_user(
        "+22256000960", password=PASSWORD, name="موظف يطلب الحذف", is_staff=True
    )
    req = request_account_deletion(target, password=PASSWORD, reason="مغادرة العمل")
    with pytest.raises((ValidationError, PermissionDenied)):
        complete_deletion_request(admin=staff_admin, req=req)
    req.refresh_from_db()
    target.refresh_from_db()
    assert req.status == AccountDeletionRequest.Status.PENDING
    assert User.objects.filter(pk=target.pk, is_active=True).exists()


@pytest.mark.django_db
def test_delete_user_account_auto_closes_pending_requests(base):
    from accounts.services import delete_user_account

    u = User.objects.create_user("+22256000950", password=PASSWORD, name="حذف مباشر")
    req = request_account_deletion(u, password=PASSWORD)
    delete_user_account(admin=base["admin"], user=u, reason="طلب صاحب الحساب")
    req.refresh_from_db()
    assert req.status == AccountDeletionRequest.Status.COMPLETED
    assert not User.objects.filter(pk=u.pk).exists()


@pytest.mark.django_db
def test_dashboard_deletion_request_action_and_user_list_filter(client, base):
    u = base["client"]
    req = request_account_deletion(u, password=PASSWORD, reason="حذف من مركز الخصوصية")
    action_url = reverse("dashboard:user_deletion_request_action", args=[u.pk, req.pk])

    _login(client, u)
    assert client.post(action_url, {"action": "complete"}).status_code == 403

    _login(client, base["staff"])
    assert client.post(action_url, {"action": "reject", "note": " "}).status_code == 302
    req.refresh_from_db()
    assert req.status == AccountDeletionRequest.Status.PENDING

    res = client.get(reverse("dashboard:user_list") + "?status=deletion")
    assert res.status_code == 200
    assert u.phone in res.content.decode()

    detail_res = client.get(reverse("dashboard:user_detail", args=[u.pk]))
    assert detail_res.status_code == 200
    assert req.pk.to_bytes(1, "big") is not None
    assert "طلبات حذف الحساب" in detail_res.content.decode()

    done = client.post(action_url, {"action": "complete", "note": "موافقة الإدارة"})
    assert done.status_code == 302
    req.refresh_from_db()
    assert req.status == AccountDeletionRequest.Status.COMPLETED
    assert not User.objects.filter(pk=u.pk).exists()


@pytest.mark.django_db
def test_admin_account_deletion_request_changelist_accessible(client, base):
    u = base["client"]
    request_account_deletion(u, password=PASSWORD, reason="اختبار الأدمن")
    _login(client, base["admin"])
    url = reverse("admin:accounts_accountdeletionrequest_changelist")
    res = client.get(url)
    assert res.status_code == 200
    assert base["client"].phone in res.content.decode()


# ---------------------------------------------------------------------------
# E. Performance / query budget (<3s pages) and lazy-loaded images
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_pages_render_under_3s_and_search_queries_bounded(client, base):
    for i in range(30):
        u = User.objects.create_user(f"+2225720{i:04d}", password=PASSWORD, name=f"مزود سرعة {i}", mode=User.Mode.PROVIDER)
        p = ProviderProfile.objects.create(user=u, city=base["city"], bio="خبرة في الصيانة")
        p.professions.add(base["prof"], base["prof2"])
    mission = _make_mission(base, stage="awaiting_payment")

    c = Client()
    _login(c, base["client"])
    urls = [
        reverse("home"),
        reverse("profiles:search"),
        reverse("privacy_policy"),
        reverse("requests_offers:list"),
        reverse("requests_offers:detail", args=[mission.request_id]),
        reverse("requests_offers:mission_detail", args=[mission.pk]),
        reverse("accounts:profile"),
        reverse("accounts:privacy_center"),
    ]
    for url in urls:
        start = time.perf_counter()
        res = c.get(url)
        elapsed = time.perf_counter() - start
        assert res.status_code == 200, f"{url} -> {res.status_code}"
        assert elapsed < 3.0, f"{url} took {elapsed:.2f}s"

    with CaptureQueriesContext(connection) as ctx:
        res = c.get(reverse("profiles:search"))
        assert res.status_code == 200
    assert len(ctx.captured_queries) < 40, f"search executed {len(ctx.captured_queries)} queries"


@pytest.mark.django_db
def test_all_img_tags_lazy_loaded_or_explicitly_decorated(client, base):
    raw = _big_jpeg_bytes(width=900, height=700, orientation=1)
    update_profile(user=base["prov_user"], data={}, photo=SimpleUploadedFile("p.jpg", raw, content_type="image/jpeg"))
    html_home = client.get(reverse("home")).content.decode()
    for tag in re.findall(r"<img\b[^>]*>", html_home):
        assert 'loading="lazy"' in tag and 'decoding="async"' in tag

    html_search = client.get(reverse("profiles:search")).content.decode()
    for tag in re.findall(r"<img\b[^>]*>", html_search):
        assert 'loading="lazy"' in tag and 'decoding="async"' in tag

    req = _make_request(base)
    from requests_offers.models import RequestImage

    req_img = RequestImage.objects.create(request=req, image=SimpleUploadedFile("r.gif", GIF_BYTES))
    detail_html = client.get(reverse("requests_offers:detail", args=[req.pk])).content.decode()
    assert req_img.image.name in detail_html
    for tag in re.findall(r"<img\b[^>]*>", detail_html):
        assert 'loading="lazy"' in tag and 'decoding="async"' in tag
