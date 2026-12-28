import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from accounts.models import User
from catalog.models import Category, City, Profession
from notifications.models import Notification
from profiles.models import ProviderProfile
from profiles.services import search_providers
from requests_offers.models import Mission, Payment
from requests_offers.services import (
    accept_offer,
    client_mark_paid,
    confirm_completion,
    create_offer,
    create_request,
    mark_done,
    provider_confirm_payment,
    start_mission,
)
from reviews.models import Report, Review
from reviews.services import create_review, reply_to_review, report_review


@pytest.fixture
def base_data(db):
    cat = Category.objects.create(name="خدمات", slug="rev-cat")
    prof = Profession.objects.create(category=cat, name="تكييف", slug="rev-ac")
    city = City.objects.create(name="نواكشوط", slug="rev-city")
    client = User.objects.create_user("+22254000001", password="Pass12345!", name="زبون التقييم")
    prov_user = User.objects.create_user("+22254000002", password="Pass12345!", name="مزوّد التقييم", mode=User.Mode.PROVIDER)
    provider = ProviderProfile.objects.create(
        user=prov_user, city=city, verification_status=ProviderProfile.VerificationStatus.VERIFIED
    )
    provider.professions.add(prof)
    outsider = User.objects.create_user("+22254000003", password="Pass12345!", name="مستخدم آخر")
    admin = User.objects.create_superuser("+22254999999", password="Pass12345!", name="مشرف")
    return {
        "prof": prof, "city": city, "client": client, "prov_user": prov_user,
        "provider": provider, "outsider": outsider, "admin": admin,
    }


def make_mission(data, stage="paid"):
    req = create_request(client=data["client"], data={
        "title": "صيانة مكيف", "description": "تنظيف وتعبئة", "profession": data["prof"], "city": data["city"],
    })
    offer = create_offer(user=data["prov_user"], req=req, price=4000, duration_days=1)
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


@pytest.mark.django_db
@pytest.mark.parametrize("stage", ["assigned", "in_progress", "awaiting_confirmation", "awaiting_payment", "pending_provider"])
def test_review_blocked_until_completed_and_paid(client, base_data, stage):
    mission = make_mission(base_data, stage=stage)
    for user in (base_data["client"], base_data["prov_user"]):
        with pytest.raises(ValidationError):
            create_review(author=user, mission=mission, rating=5, comment="تقييم مبكر")
        assert Review.objects.count() == 0

    client.force_login(base_data["client"])
    r = client.post(reverse("reviews:submit", args=[mission.pk]), data={"rating": 5, "comment": "مبكر"})
    assert r.status_code == 302
    assert Review.objects.count() == 0


@pytest.mark.django_db
def test_completed_status_without_confirmed_payment_still_cannot_be_reviewed(base_data):
    mission = make_mission(base_data, stage="pending_provider")
    mission.status = Mission.Status.COMPLETED
    mission.save(update_fields=["status"])

    with pytest.raises(ValidationError):
        create_review(author=base_data["client"], mission=mission, rating=5)

    Payment.objects.filter(mission=mission).update(status=Payment.Status.CONFIRMED, provider_confirmed_at=None)
    with pytest.raises(ValidationError):
        create_review(author=base_data["client"], mission=mission, rating=5)
    assert Review.objects.count() == 0


@pytest.mark.django_db
def test_disputed_and_cancelled_missions_cannot_be_reviewed(base_data):
    from requests_offers.services import cancel_mission, dispute_mission

    m_cancel = make_mission(base_data, stage="assigned")
    cancel_mission(user=base_data["client"], mission=m_cancel, reason="ظروف")
    with pytest.raises(ValidationError):
        create_review(author=base_data["client"], mission=m_cancel, rating=3)

    m_dispute = make_mission(base_data, stage="in_progress")
    dispute_mission(user=base_data["client"], mission=m_dispute, reason="خلاف")
    with pytest.raises(ValidationError):
        create_review(author=base_data["prov_user"], mission=m_dispute, rating=1)
    assert Review.objects.count() == 0


@pytest.mark.django_db
def test_two_way_reviews_after_payment_and_rated_status(client, base_data):
    mission = make_mission(base_data, stage="paid")
    assert mission.status == Mission.Status.COMPLETED

    r1 = create_review(author=base_data["client"], mission=mission, rating=5, comment="عمل ممتاز وسريع")
    assert r1.author == base_data["client"] and r1.target_user == base_data["prov_user"]
    mission.refresh_from_db()
    assert mission.status == Mission.Status.RATED
    assert mission.status_history.filter(to_status=Mission.Status.RATED).exists()
    assert Notification.objects.filter(
        user=base_data["prov_user"], kind=Notification.Kind.REVIEW_RECEIVED
    ).exists()

    # provider can still review client after mission became rated
    r2 = create_review(author=base_data["prov_user"], mission=mission, rating=4, comment="زبون متعاون")
    assert r2.target_user == base_data["client"]
    assert Review.objects.filter(mission=mission).count() == 2

    # mission page displays both reviews and no review form for already-reviewed user
    client.force_login(base_data["client"])
    resp = client.get(reverse("requests_offers:mission_detail", args=[mission.pk]))
    html = resp.content.decode()
    assert resp.status_code == 200 and "عمل ممتاز وسريع" in html and "زبون متعاون" in html
    assert resp.context["review_panel"]["can_review"] is False

    # provider public profile shows rating summary and reviews
    resp = client.get(reverse("profiles:detail", args=[base_data["provider"].pk]))
    html = resp.content.decode()
    assert resp.status_code == 200 and "عمل ممتاز وسريع" in html and resp.context["rating_avg"] == 5.0
    # client personal review of client must NOT show on provider's public profile
    assert "زبون متعاون" not in html


@pytest.mark.django_db
def test_invalid_ratings_outsider_and_duplicate_rules(client, base_data):
    mission = make_mission(base_data, stage="paid")

    for bad in (0, 6, -1, "abc", None, True, 4.5):
        with pytest.raises(ValidationError):
            create_review(author=base_data["client"], mission=mission, rating=bad)

    with pytest.raises(PermissionDenied):
        create_review(author=base_data["outsider"], mission=mission, rating=5)

    client.force_login(base_data["outsider"])
    r = client.post(reverse("reviews:submit", args=[mission.pk]), data={"rating": 5})
    assert r.status_code == 403
    assert Review.objects.count() == 0

    r1 = create_review(author=base_data["client"], mission=mission, rating=5)
    with pytest.raises(ValidationError):
        create_review(author=base_data["client"], mission=mission, rating=2)
    assert Review.objects.get(pk=r1.pk).rating == 5

    # HTTP invalid rating values
    client.force_login(base_data["prov_user"])
    for bad in ("0", "6", "-3", "nope"):
        client.post(reverse("reviews:submit", args=[mission.pk]), data={"rating": bad})
    assert Review.objects.filter(mission=mission).count() == 1

    # database-level check constraint protects against direct inserts
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Review.objects.create(
                mission=mission, author=base_data["prov_user"],
                target_user=base_data["client"], rating=9,
            )


@pytest.mark.django_db
def test_right_of_reply_and_permissions(client, base_data):
    mission = make_mission(base_data, stage="paid")
    review = create_review(author=base_data["client"], mission=mission, rating=3, comment="التأخر قليلاً")

    # author of review cannot reply to it (only target_user has right of reply)
    with pytest.raises(PermissionDenied):
        reply_to_review(user=base_data["client"], review=review, reply="أنا الكاتب")

    client.force_login(base_data["client"])
    r = client.post(reverse("reviews:reply", args=[review.pk]), data={"reply": "محاولة غير مصرح بها"})
    assert r.status_code == 403

    client.force_login(base_data["outsider"])
    r = client.post(reverse("reviews:reply", args=[review.pk]), data={"reply": "غريب"})
    assert r.status_code == 403

    # target (provider user) replies via HTTP from public profile next link
    client.force_login(base_data["prov_user"])
    public_url = reverse("profiles:detail", args=[base_data["provider"].pk])
    r = client.post(
        reverse("reviews:reply", args=[review.pk]),
        data={"reply": "شكراً على الملاحظة، سأكون أدق في المواعيد", "next": public_url},
    )
    assert r.status_code == 302 and r.url == public_url

    review.refresh_from_db()
    assert review.reply == "شكراً على الملاحظة، سأكون أدق في المواعيد" and review.replied_at is not None
    assert Notification.objects.filter(
        user=base_data["client"], kind=Notification.Kind.REVIEW_RECEIVED, title="ردّ على تقييمك"
    ).exists()

    resp = client.get(public_url)
    assert "شكراً على الملاحظة" in resp.content.decode()

    # next external URL rejected (safe redirect)
    r = client.post(
        reverse("reviews:reply", args=[review.pk]),
        data={"reply": "رد معدّل", "next": "https://evil.example/"},
    )
    assert r.status_code == 302 and r.url.startswith("/")


@pytest.mark.django_db
def test_abuse_reporting_permissions_duplicates_and_admin_alerts(client, base_data):
    mission = make_mission(base_data, stage="paid")
    review = create_review(author=base_data["client"], mission=mission, rating=2, comment="تعليق قابل للبلاغ")

    # author cannot report own review
    with pytest.raises(ValidationError):
        report_review(reporter=base_data["client"], review=review, reason="سبب")
    assert Report.objects.count() == 0

    client.force_login(base_data["prov_user"])
    public_url = reverse("profiles:detail", args=[base_data["provider"].pk])
    r = client.post(
        reverse("reviews:report", args=[review.pk]),
        data={"reason": "معلومات غير صحيحة", "description": "التفاصيل هنا", "next": public_url},
    )
    assert r.status_code == 302 and r.url == public_url
    assert Report.objects.count() == 1
    rep = Report.objects.get()
    assert rep.review == review and rep.reported_user == base_data["client"] and rep.status == Report.Status.OPEN
    assert Notification.objects.filter(
        user=base_data["admin"], kind=Notification.Kind.SYSTEM, title="بلاغ جديد عن تقييم"
    ).exists()

    # duplicate active report blocked
    with pytest.raises(ValidationError):
        report_review(reporter=base_data["prov_user"], review=review, reason="تكرار")
    assert Report.objects.count() == 1

    # outsider can also report abuse from public profile, empty reason rejected
    client.force_login(base_data["outsider"])
    client.post(reverse("reviews:report", args=[review.pk]), data={"reason": "   "})
    assert Report.objects.count() == 1
    client.post(reverse("reviews:report", args=[review.pk]), data={"reason": "إساءة لفظية"})
    assert Report.objects.count() == 2

    # anonymous cannot report
    client.logout()
    r = client.post(reverse("reviews:report", args=[review.pk]), data={"reason": "أي شيء"})
    assert r.status_code == 302 and "/accounts/login/" in r.url
    assert Report.objects.count() == 2


@pytest.mark.django_db
def test_reviews_affect_search_rating_filter_and_average(client, base_data):
    m1 = make_mission(base_data, stage="paid")
    create_review(author=base_data["client"], mission=m1, rating=5, comment="ممتاز")

    prov2_user = User.objects.create_user("+22254000111", password="Pass12345!", name="مزوّد آخر", mode=User.Mode.PROVIDER)
    prov2 = ProviderProfile.objects.create(user=prov2_user, city=base_data["city"], verification_status=ProviderProfile.VerificationStatus.VERIFIED)
    prov2.professions.add(base_data["prof"])
    # create second client and mission for second provider
    client2 = User.objects.create_user("+22254000112", password="Pass12345!", name="زبون 2")
    req2 = create_request(client=client2, data={"title": "عمل", "description": "x", "profession": base_data["prof"]})
    off2 = create_offer(user=prov2_user, req=req2, price=2000)
    m2 = accept_offer(client=client2, offer=off2)
    mark_done(user=prov2_user, mission=m2)
    confirm_completion(user=client2, mission=m2)
    client_mark_paid(user=client2, mission=m2, method=Payment.Method.CASH)
    provider_confirm_payment(user=prov2_user, mission=m2)
    create_review(author=client2, mission=m2, rating=2, comment="ضعيف")

    res = search_providers(user=None, min_rating=4, city="", profession="", moughataa="", neighborhood="", max_price="", availability="", verified="", sort="rating", q="")
    providers = res["results"]
    ids = [p.id for p in providers]
    assert base_data["provider"].id in ids and prov2.id not in ids
