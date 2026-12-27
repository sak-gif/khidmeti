import pytest
from django.db import IntegrityError

from accounts.models import User
from catalog.models import Category, City, Profession
from profiles.models import ProviderProfile
from requests_offers.models import Mission, Offer, Request


@pytest.fixture
def base_data(db):
    category = Category.objects.create(name="بناء", slug="build")
    profession = Profession.objects.create(category=category, name="سباكة", slug="plumbing")
    city = City.objects.create(name="نواكشوط", slug="nouakchott")
    client = User.objects.create_user("+22231111111", password="pass12345", name="زبون")
    provider_user = User.objects.create_user(
        "+22232222222", password="pass12345", name="مزوّد", mode=User.Mode.PROVIDER
    )
    provider = ProviderProfile.objects.create(user=provider_user, city=city)
    provider.professions.add(profession)
    return {
        "category": category,
        "profession": profession,
        "city": city,
        "client": client,
        "provider": provider,
        "provider_user": provider_user,
    }


@pytest.mark.django_db
def test_offer_is_unique_per_provider_and_request(base_data):
    req = Request.objects.create(
        client=base_data["client"],
        profession=base_data["profession"],
        city=base_data["city"],
        title="تسريب ماء",
        description="مشكلة في الحمام",
    )
    Offer.objects.create(request=req, provider=base_data["provider"], price=1000)
    with pytest.raises(IntegrityError):
        Offer.objects.create(request=req, provider=base_data["provider"], price=1200)


@pytest.mark.django_db
def test_mission_links_request_and_offer(base_data):
    req = Request.objects.create(
        client=base_data["client"],
        profession=base_data["profession"],
        title="إصلاح باب",
        description="باب خشبي",
    )
    offer = Offer.objects.create(request=req, provider=base_data["provider"], price=800)
    mission = Mission.objects.create(
        request=req,
        offer=offer,
        client=base_data["client"],
        provider=base_data["provider"],
        agreed_price=offer.price,
    )
    assert mission.status == Mission.Status.ASSIGNED
    assert mission.request == req
    assert mission.offer == offer
