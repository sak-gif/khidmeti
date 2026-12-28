import pytest
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from catalog.models import Category, City, Profession
from profiles.models import ProviderProfile
from requests_offers.models import Mission, Offer, Request
from requests_offers.services import accept_offer, create_offer, create_request


@pytest.fixture
def flow_data(db):
    cat = Category.objects.create(name="بناء", slug="buildx")
    prof = Profession.objects.create(category=cat, name="سباكة", slug="plumbing")
    city = City.objects.create(name="نواكشوط", slug="nouakchott")
    client = User.objects.create_user("+22250000001", password="Pass12345!", name="زبون")
    prov_user = User.objects.create_user("+22250000002", password="Pass12345!", name="مزوّد", mode=User.Mode.PROVIDER)
    provider = ProviderProfile.objects.create(user=prov_user, city=city, verification_status=ProviderProfile.VerificationStatus.VERIFIED)
    provider.professions.add(prof)
    other = User.objects.create_user("+22250000003", password="Pass12345!", name="آخر", mode=User.Mode.PROVIDER)
    other_profile = ProviderProfile.objects.create(user=other, city=city, verification_status=ProviderProfile.VerificationStatus.VERIFIED)
    other_profile.professions.add(prof)
    return {"client": client, "provider": provider, "provider_user": prov_user, "other": other_profile, "other_user": other, "prof": prof, "city": city}


@pytest.mark.django_db
def test_create_request_and_offer_and_accept(flow_data):
    req = create_request(client=flow_data["client"], data={"title":"تسريب", "description":"ماء", "profession":flow_data["prof"], "city":flow_data["city"]})
    assert req.status == Request.Status.OPEN
    offer = create_offer(user=flow_data["provider_user"], req=req, price=1000, duration_days=2, message="ok")
    assert offer.status == Offer.Status.PENDING
    mission = accept_offer(client=flow_data["client"], offer=offer)
    req.refresh_from_db(); offer.refresh_from_db()
    assert req.status == Request.Status.ASSIGNED
    assert offer.status == Offer.Status.ACCEPTED
    assert mission.status == Mission.Status.ASSIGNED
    assert mission.agreed_price == 1000


@pytest.mark.django_db
def test_one_offer_per_provider(flow_data):
    req = create_request(client=flow_data["client"], data={"title":"باب", "description":"x", "profession":flow_data["prof"], "city":flow_data["city"]})
    create_offer(user=flow_data["provider_user"], req=req, price=500)
    with pytest.raises(Exception):
        create_offer(user=flow_data["provider_user"], req=req, price=600)


@pytest.mark.django_db
def test_accept_closes_other_offers(flow_data):
    req = create_request(client=flow_data["client"], data={"title":"مكيف", "description":"x", "profession":flow_data["prof"], "city":flow_data["city"]})
    o1 = create_offer(user=flow_data["provider_user"], req=req, price=500)
    o2 = create_offer(user=flow_data["other_user"], req=req, price=700)
    accept_offer(client=flow_data["client"], offer=o1)
    o2.refresh_from_db()
    assert o2.status == Offer.Status.CLOSED


@pytest.mark.django_db
def test_expire_open_request(flow_data):
    req = create_request(client=flow_data["client"], data={"title":"قديم", "description":"x", "profession":flow_data["prof"], "city":flow_data["city"]})
    Request.objects.filter(pk=req.pk).update(expires_at=timezone.now() - timezone.timedelta(days=1))
    from requests_offers.services import expire_old_requests
    expire_old_requests()
    req.refresh_from_db()
    assert req.status == Request.Status.EXPIRED


@pytest.mark.django_db
def test_cancel_and_dispute_rules(flow_data):
    from requests_offers.services import cancel_mission, dispute_mission, start_mission
    req = create_request(client=flow_data["client"], data={"title":"عمل", "description":"x", "profession":flow_data["prof"], "city":flow_data["city"]})
    offer = create_offer(user=flow_data["provider_user"], req=req, price=900)
    mission = accept_offer(client=flow_data["client"], offer=offer)
    # cancel before in progress allowed
    cancel_mission(user=flow_data["client"], mission=mission, reason="changed")
    mission.refresh_from_db()
    assert mission.status == Mission.Status.CANCELLED

    # new mission: after start only dispute
    req2 = create_request(client=flow_data["client"], data={"title":"عمل2", "description":"x", "profession":flow_data["prof"], "city":flow_data["city"]})
    offer2 = create_offer(user=flow_data["provider_user"], req=req2, price=900)
    mission2 = accept_offer(client=flow_data["client"], offer=offer2)
    start_mission(user=flow_data["provider_user"], mission=mission2)
    with pytest.raises(Exception):
        cancel_mission(user=flow_data["client"], mission=mission2, reason="late")
    dispute_mission(user=flow_data["client"], mission=mission2, reason="issue")
    mission2.refresh_from_db()
    assert mission2.status == Mission.Status.DISPUTED
