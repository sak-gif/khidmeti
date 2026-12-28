import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from accounts.models import User
from catalog.models import Category, City, Profession
from profiles.models import ProviderProfile


@pytest.fixture
def provider_user(db):
    cat = Category.objects.create(name="بناء", slug="b1")
    prof = Profession.objects.create(category=cat, name="سباكة", slug="plumbing")
    city = City.objects.create(name="نواكشوط", slug="nouakchott")
    user = User.objects.create_user("+22260000001", password="Pass12345!", name="مزوّد", mode=User.Mode.PROVIDER)
    return {"user": user, "prof": prof, "city": city, "cat": cat}


@pytest.mark.django_db
def test_provider_can_update_profile(client, provider_user):
    client.force_login(provider_user["user"])
    res = client.post(reverse("profiles:my_profile"), {
        "bio": "خبير سباكة",
        "professions": [provider_user["prof"].pk],
        "experience_years": 5,
        "city": provider_user["city"].pk,
        "service_area": "تفرغ زينة",
        "hourly_rate": "500",
        "daily_rate": "3000",
        "starting_price": "400",
        "availability": ProviderProfile.Availability.AVAILABLE,
    })
    assert res.status_code == 302
    p = ProviderProfile.objects.get(user=provider_user["user"])
    assert p.bio == "خبير سباكة"
    assert p.experience_years == 5
    assert p.professions.count() == 1
    assert str(p.starting_price) in ("400", "400.00")


@pytest.mark.django_db
def test_verified_provider_can_send_offer_only_when_verified(provider_user):
    from requests_offers.services import can_provider_offer, create_request
    client_user = User.objects.create_user("+22260000003", password="Pass12345!", name="زبون")
    profile = ProviderProfile.objects.create(user=provider_user["user"], city=provider_user["city"])
    profile.professions.add(provider_user["prof"])
    req = create_request(client=client_user, data={"title":"t","description":"d","profession":provider_user["prof"],"city":provider_user["city"]})
    ok, err = can_provider_offer(provider_user["user"], req)
    assert ok is False
    assert err
    profile.verification_status = ProviderProfile.VerificationStatus.VERIFIED
    profile.save(update_fields=["verification_status"])
    ok2, err2 = can_provider_offer(provider_user["user"], req)
    assert ok2 is True
    assert err2 is None


@pytest.mark.django_db
def test_verification_upload_sets_pending_and_file_private(client, provider_user):
    client.force_login(provider_user["user"])
    idf = SimpleUploadedFile("id.txt", b"id", content_type="text/plain")
    res = client.post(reverse("profiles:verification_submit"), {"id_document": idf})
    assert res.status_code == 302
    p = ProviderProfile.objects.get(user=provider_user["user"])
    assert p.verification_status == ProviderProfile.VerificationStatus.PENDING
    assert p.id_document.name.startswith("profiles/verification/ids/")

    # owner can access
    media_url = "/media/" + p.id_document.name
    res_owner = client.get(media_url)
    assert res_owner.status_code == 200

    # other user cannot access
    other = User.objects.create_user("+22260000002", password="Pass12345!", name="آخر")
    client.force_login(other)
    res_other = client.get(media_url)
    assert res_other.status_code == 404

    # staff can access
    admin = User.objects.create_superuser("+22260000009", password="Pass12345!", name="Admin")
    client.force_login(admin)
    res_admin = client.get(media_url)
    assert res_admin.status_code == 200

    # anonymous cannot access
    client.logout()
    res_anon = client.get(media_url)
    assert res_anon.status_code in (302, 404)
