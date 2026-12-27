import pytest
from django.core.management import call_command

from accounts.models import User
from catalog.models import Category, City, Moughataa, Profession
from catalog.services import get_home_professions, seed_catalog
from profiles.models import ProviderProfile


@pytest.mark.django_db
def test_seed_catalog_creates_expected_data():
    seed_catalog()

    assert Category.objects.filter(is_active=True).count() == 6
    assert Profession.objects.filter(is_active=True).count() >= 30
    assert City.objects.count() >= 12

    nouakchott = City.objects.get(slug="nouakchott")
    assert nouakchott.latitude is not None and nouakchott.longitude is not None
    assert Moughataa.objects.filter(city=nouakchott).count() == 9

    # idempotent
    seed_catalog()
    assert Category.objects.filter(slug="building").count() == 1
    assert City.objects.filter(slug="nouakchott").count() == 1


@pytest.mark.django_db
def test_seed_demo_command_creates_demo_users_and_provider():
    call_command("seed_demo")

    client = User.objects.get(phone="+22230000001")
    provider = User.objects.get(phone="+22230000002")
    both = User.objects.get(phone="+22230000003")

    assert client.mode == User.Mode.CLIENT
    assert provider.mode == User.Mode.PROVIDER
    assert both.mode == User.Mode.BOTH
    assert provider.check_password("demo12345")

    profile = ProviderProfile.objects.get(user=provider)
    assert profile.verification_status == ProviderProfile.VerificationStatus.VERIFIED
    assert profile.city.slug == "nouakchott"
    assert profile.professions.count() == 2


@pytest.mark.django_db
def test_home_professions_use_seeded_data():
    seed_catalog()
    professions = get_home_professions()
    assert len(professions) == 9
    assert professions[0]["key"]
    assert professions[0]["label"]
    assert professions[0]["icon"]
