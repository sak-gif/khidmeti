from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from catalog.models import Category, City, Profession
from notifications.models import Notification
from profiles.models import ProviderProfile
from requests_offers.models import Mission, Payment
from requests_offers.services import (
    accept_offer,
    client_mark_paid,
    confirm_completion,
    create_offer,
    create_request,
    dispute_mission,
    get_payment_context,
    mark_done,
    process_payment_timeouts,
    provider_confirm_payment,
)

GIF_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff"
    b"!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00"
    b"\x00\x02\x02D\x01\x00;"
)


@pytest.fixture(autouse=True)
def isolated_media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.MEDIA_URL = "/media/"
    settings.DEBUG = True
    return tmp_path


@pytest.fixture
def data(db):
    cat = Category.objects.create(name="بناء", slug="b-task8")
    prof = Profession.objects.create(category=cat, name="سباكة", slug="plumbing-t8")
    city = City.objects.create(name="نواكشوط", slug="nouakchott")
    client = User.objects.create_user("+22251000001", password="Pass12345!", name="زبون")
    prov_user = User.objects.create_user("+22251000002", password="Pass12345!", name="مزوّد", mode=User.Mode.PROVIDER)
    provider = ProviderProfile.objects.create(
        user=prov_user, city=city,
        payment_number="22334455",
        verification_status=ProviderProfile.VerificationStatus.VERIFIED,
    )
    provider.professions.add(prof)
    outsider = User.objects.create_user("+22251000003", password="Pass12345!", name="غريب")
    return {
        "client": client, "prov_user": prov_user, "provider": provider,
        "prof": prof, "city": city, "outsider": outsider,
    }


def make_mission(data, price=1500):
    req = create_request(client=data["client"], data={
        "title": "إصلاح تسريب", "description": "سباكة",
        "profession": data["prof"], "city": data["city"],
    })
    offer = create_offer(user=data["prov_user"], req=req, price=price)
    return accept_offer(client=data["client"], offer=offer)


def to_awaiting_payment(data, mission):
    mark_done(user=data["prov_user"], mission=mission)
    return confirm_completion(user=data["client"], mission=mission)


def pay_cash(data, mission):
    return client_mark_paid(user=data["client"], mission=mission, method=Payment.Method.CASH)


@pytest.mark.django_db
def test_mark_done_sets_72h_deadline_and_payment_record(data):
    mission = make_mission(data)
    mission.refresh_from_db()
    assert mission.status == Mission.Status.ASSIGNED

    with pytest.raises(PermissionDenied):
        mark_done(user=data["client"], mission=mission)
    with pytest.raises(PermissionDenied):
        mark_done(user=data["outsider"], mission=mission)

    before = timezone.now()
    mark_done(user=data["prov_user"], mission=mission)
    mission.refresh_from_db()
    assert mission.status == Mission.Status.AWAITING_CONFIRMATION

    payment = mission.payment
    assert payment.status == Payment.Status.PENDING_CLIENT
    assert payment.amount == mission.agreed_price
    assert payment.client_deadline is not None
    delta = payment.client_deadline - before
    assert timedelta(hours=71, minutes=59) < delta <= timedelta(hours=72, seconds=5)

    mission_after = confirm_completion(user=data["client"], mission=mission)
    mission.refresh_from_db()
    payment.refresh_from_db()
    assert mission.status == Mission.Status.AWAITING_PAYMENT
    assert payment.status == Payment.Status.PENDING_CLIENT
    assert payment.client_confirmed_at is None
    assert payment.provider_confirmed_at is None
    pay_delta = payment.client_deadline - timezone.now()
    assert timedelta(hours=23, minutes=59) < pay_delta <= timedelta(hours=24, seconds=5)

    ctx = get_payment_context(data["client"], mission)
    assert ctx["payment_number"] == "22334455"
    assert ctx["can_pay"] is True
    assert ctx["show_payment_details"] is True
    assert ctx["remaining_seconds"] > 23 * 3600


@pytest.mark.django_db
def test_payment_number_falls_back_to_provider_phone(data):
    data["provider"].payment_number = ""
    data["provider"].save(update_fields=["payment_number"])
    mission = make_mission(data)
    to_awaiting_payment(data, mission)
    ctx = get_payment_context(data["client"], mission)
    assert ctx["payment_number"] == data["prov_user"].phone


@pytest.mark.django_db
@pytest.mark.parametrize("method", [
    Payment.Method.BANKILY, Payment.Method.MASRVI, Payment.Method.SEDAD,
    Payment.Method.CLICK, Payment.Method.OTHER_APP,
])
def test_banking_methods_require_reference_and_screenshot(data, method):
    mission = make_mission(data)
    to_awaiting_payment(data, mission)

    with pytest.raises(ValidationError):
        client_mark_paid(user=data["client"], mission=mission, method=method, transaction_reference="TX99", proof_image=None)
    with pytest.raises(ValidationError):
        client_mark_paid(
            user=data["client"], mission=mission, method=method,
            transaction_reference="   ",
            proof_image=SimpleUploadedFile("p.gif", GIF_BYTES, content_type="image/gif"),
        )
    with pytest.raises(ValidationError):
        client_mark_paid(user=data["client"], mission=mission, method=method, transaction_reference="TX99", proof_image=None)

    payment = mission.payment
    payment.refresh_from_db()
    mission.refresh_from_db()
    assert payment.status == Payment.Status.PENDING_CLIENT
    assert payment.client_confirmed_at is None
    assert mission.status == Mission.Status.AWAITING_PAYMENT

    shot = SimpleUploadedFile(f"{method}.gif", GIF_BYTES, content_type="image/gif")
    payment = client_mark_paid(
        user=data["client"], mission=mission, method=method,
        transaction_reference=f"TX-{method}-1", proof_image=shot,
    )
    payment.refresh_from_db()
    mission.refresh_from_db()

    assert payment.status == Payment.Status.PENDING_PROVIDER
    assert payment.method == method
    assert payment.transaction_reference == f"TX-{method}-1"
    assert payment.proof_image.name.startswith("payments/proofs/")
    assert payment.client_confirmed_at is not None
    assert payment.provider_confirmed_at is None
    assert payment.provider_deadline > timezone.now() + timedelta(hours=23, minutes=59)
    assert mission.status == Mission.Status.AWAITING_PAYMENT

    with pytest.raises(ValidationError):
        pay_cash(data, mission)
    with pytest.raises(PermissionDenied):
        provider_confirm_payment(user=data["client"], mission=mission)
    with pytest.raises(PermissionDenied):
        provider_confirm_payment(user=data["outsider"], mission=mission)

    provider_confirm_payment(user=data["prov_user"], mission=mission)
    payment.refresh_from_db()
    mission.refresh_from_db()
    assert payment.status == Payment.Status.CONFIRMED
    assert payment.provider_confirmed_at is not None
    assert mission.status == Mission.Status.COMPLETED


@pytest.mark.django_db
def test_cash_payment_via_ui_flow_and_warning_banner(client, data):
    mission = make_mission(data)

    client.force_login(data["prov_user"])
    res = client.post(reverse("requests_offers:mission_action", args=[mission.pk, "done"]))
    assert res.status_code == 302
    mission.refresh_from_db()
    assert mission.status == Mission.Status.AWAITING_CONFIRMATION

    client.force_login(data["client"])
    res = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    assert res.status_code == 200
    assert "72" in res.content.decode()

    res = client.post(reverse("requests_offers:mission_action", args=[mission.pk, "confirm"]))
    assert res.status_code == 302
    mission.refresh_from_db()
    assert mission.status == Mission.Status.AWAITING_PAYMENT

    page = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    html = page.content.decode()
    assert "22334455" in html
    assert "لقد دفعت" in html
    assert "1500" in html
    assert "js-countdown" in html

    res = client.post(reverse("requests_offers:mission_action", args=[mission.pk, "mark_paid"]), {
        "method": Payment.Method.CASH,
        "transaction_reference": "",
    })
    assert res.status_code == 302
    payment = mission.payment
    payment.refresh_from_db()
    mission.refresh_from_db()
    assert payment.method == Payment.Method.CASH
    assert payment.status == Payment.Status.PENDING_PROVIDER
    assert not payment.proof_image
    assert mission.status == Mission.Status.AWAITING_PAYMENT

    provider_client = client
    provider_client.force_login(data["prov_user"])
    page = provider_client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    html = page.content.decode()
    assert "لا تعتمد على لقطة الشاشة وحدها" in html
    assert "استلمت المبلغ" in html

    res = provider_client.post(reverse("requests_offers:mission_action", args=[mission.pk, "receive_payment"]))
    assert res.status_code == 302
    payment.refresh_from_db()
    mission.refresh_from_db()
    assert payment.status == Payment.Status.CONFIRMED
    assert mission.status == Mission.Status.COMPLETED

    page = provider_client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    html = page.content.decode()
    assert "مكتملة" in html
    assert ">awaiting_payment<" not in html


@pytest.mark.django_db
def test_client_72h_confirmation_timeout_opens_dispute_and_never_confirms(data):
    mission = make_mission(data)
    mark_done(user=data["prov_user"], mission=mission)
    Payment.objects.filter(mission=mission).update(client_deadline=timezone.now() - timedelta(hours=1))

    with pytest.raises(ValidationError):
        confirm_completion(user=data["client"], mission=mission)

    mission.refresh_from_db()
    payment = mission.payment
    payment.refresh_from_db()
    assert mission.status == Mission.Status.DISPUTED
    assert payment.status == Payment.Status.DISPUTED
    assert payment.provider_confirmed_at is None
    assert Notification.objects.filter(user=data["client"], title__contains="نزاع").exists()
    assert Notification.objects.filter(user=data["prov_user"], title__contains="نزاع").exists()


@pytest.mark.django_db
def test_client_24h_payment_timeout_action_and_sweep(data):
    mission = make_mission(data)
    to_awaiting_payment(data, mission)
    Payment.objects.filter(mission=mission).update(client_deadline=timezone.now() - timedelta(minutes=10))

    with pytest.raises(ValidationError):
        pay_cash(data, mission)

    mission.refresh_from_db()
    payment = mission.payment
    payment.refresh_from_db()
    assert mission.status == Mission.Status.DISPUTED
    assert payment.status == Payment.Status.DISPUTED

    mission2 = make_mission(data)
    to_awaiting_payment(data, mission2)
    Payment.objects.filter(mission=mission2).update(client_deadline=timezone.now() - timedelta(minutes=5))
    count = process_payment_timeouts()
    assert count >= 1
    mission2.refresh_from_db()
    mission2.payment.refresh_from_db()
    assert mission2.status == Mission.Status.DISPUTED
    assert mission2.payment.status == Payment.Status.DISPUTED


@pytest.mark.django_db
def test_provider_24h_receipt_timeout_never_auto_confirms(data):
    mission = make_mission(data)
    to_awaiting_payment(data, mission)
    pay_cash(data, mission)

    Payment.objects.filter(mission=mission).update(provider_deadline=timezone.now() - timedelta(minutes=1))
    with pytest.raises(ValidationError):
        provider_confirm_payment(user=data["prov_user"], mission=mission)

    mission.refresh_from_db()
    payment = mission.payment
    payment.refresh_from_db()
    assert payment.status == Payment.Status.DISPUTED
    assert payment.provider_confirmed_at is None
    assert mission.status == Mission.Status.DISPUTED

    mission2 = make_mission(data)
    to_awaiting_payment(data, mission2)
    pay_cash(data, mission2)
    Payment.objects.filter(mission=mission2).update(provider_deadline=timezone.now() - timedelta(minutes=1))
    process_payment_timeouts()
    mission2.refresh_from_db()
    mission2.payment.refresh_from_db()
    assert mission2.status == Mission.Status.DISPUTED
    assert mission2.payment.status == Payment.Status.DISPUTED

@pytest.mark.django_db
def test_lazy_timeout_on_page_view_disputes_and_blocks_actions(client, data):
    mission = make_mission(data)
    to_awaiting_payment(data, mission)
    pay_cash(data, mission)
    Payment.objects.filter(mission=mission).update(provider_deadline=timezone.now() - timedelta(seconds=5))

    client.force_login(data["client"])
    res = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    assert res.status_code == 200
    html = res.content.decode()
    assert "هذا الدفع في حالة نزاع" in html

    mission.refresh_from_db()
    mission.payment.refresh_from_db()
    assert mission.status == Mission.Status.DISPUTED
    assert mission.payment.status == Payment.Status.DISPUTED

    client.force_login(data["prov_user"])
    client.post(reverse("requests_offers:mission_action", args=[mission.pk, "receive_payment"]))
    mission.payment.refresh_from_db()
    assert mission.payment.status == Payment.Status.DISPUTED
    assert mission.payment.provider_confirmed_at is None


@pytest.mark.django_db
@pytest.mark.parametrize("stage", ["awaiting_confirmation", "awaiting_payment", "pending_provider"])
def test_disagreement_opens_dispute_and_blocks_confirmation(data, stage):
    mission = make_mission(data)
    mark_done(user=data["prov_user"], mission=mission)
    if stage in ("awaiting_payment", "pending_provider"):
        confirm_completion(user=data["client"], mission=mission)
    if stage == "pending_provider":
        pay_cash(data, mission)

    if stage == "awaiting_confirmation":
        dispute_mission(user=data["client"], mission=mission, reason="العمل غير مكتمل")
    else:
        dispute_mission(user=data["prov_user"], mission=mission, reason="لم يصلني المبلغ أو هناك خلاف")

    mission.refresh_from_db()
    payment = mission.payment
    payment.refresh_from_db()
    assert mission.status == Mission.Status.DISPUTED
    assert payment.status == Payment.Status.DISPUTED

    with pytest.raises(ValidationError):
        confirm_completion(user=data["client"], mission=mission)
    with pytest.raises(ValidationError):
        pay_cash(data, mission)
    with pytest.raises(ValidationError):
        provider_confirm_payment(user=data["prov_user"], mission=mission)

    payment.refresh_from_db()
    assert payment.provider_confirmed_at is None


@pytest.mark.django_db
def test_invalid_method_and_non_participant_access(client, data):
    mission = make_mission(data)
    to_awaiting_payment(data, mission)

    with pytest.raises(ValidationError):
        client_mark_paid(user=data["client"], mission=mission, method="invalid_app")
    with pytest.raises(PermissionDenied):
        client_mark_paid(user=data["prov_user"], mission=mission, method=Payment.Method.CASH)

    client.force_login(data["outsider"])
    r = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    assert r.status_code == 403


@pytest.mark.django_db
def test_payment_screenshot_is_private_to_participants(client, data):
    mission = make_mission(data)
    to_awaiting_payment(data, mission)
    proof_bytes = GIF_BYTES
    client_mark_paid(
        user=data["client"], mission=mission, method=Payment.Method.BANKILY,
        transaction_reference="BANK-XYZ-9",
        proof_image=SimpleUploadedFile("receipt.gif", proof_bytes, content_type="image/gif"),
    )
    payment = mission.payment
    payment.refresh_from_db()
    url = payment.proof_image.url
    assert url.startswith("/media/payments/proofs/")

    client.force_login(data["client"])
    r = client.get(url)
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == proof_bytes

    client.force_login(data["prov_user"])
    r = client.get(url)
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == proof_bytes

    admin = User.objects.create_superuser("+22251000099", password="Pass12345!", name="Admin")
    client.force_login(admin)
    r = client.get(url)
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == proof_bytes

    client.force_login(data["outsider"])
    for candidate in (
        url,
        url.replace("/media/", "/media/fake/../", 1),
        url.replace("/media/", "/media//", 1),
    ):
        r = client.get(candidate)
        assert r.status_code == 404

    client.logout()
    r = client.get(url)
    assert r.status_code in (302, 404)
