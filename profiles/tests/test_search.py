import pytest
from django.urls import reverse

from accounts.models import User
from catalog.models import Category, City, Moughataa, Profession
from profiles.models import Favorite, ProviderProfile


@pytest.fixture
def search_data(db):
    cat = Category.objects.create(name="بناء", slug="build2")
    plumbing = Profession.objects.create(category=cat, name="سباكة", slug="plumbing")
    elec = Profession.objects.create(category=cat, name="كهرباء", slug="electricity")
    nkc = City.objects.create(name="نواكشوط", slug="nouakchott", latitude=18.0735, longitude=-15.9582)
    ndb = City.objects.create(name="نواذيبو", slug="nouadhibou", latitude=20.9333, longitude=-17.0333)
    zr = City.objects.create(name="ازويرات", slug="zouerate", latitude=22.7187, longitude=-12.4525)
    tz = Moughataa.objects.create(city=nkc, name="تفرغ زينة", slug="tevragh-zeina")
    k = Moughataa.objects.create(city=nkc, name="لكصر", slug="ksar")

    def mk(phone, name, city, moughataa, prof, **kwargs):
        u = User.objects.create_user(phone, password="Pass12345!", name=name, mode=User.Mode.PROVIDER)
        p = ProviderProfile.objects.create(user=u, city=city, moughataa=moughataa, **kwargs)
        p.professions.add(prof)
        return p

    p1 = mk("+22241000001", "أحمد", nkc, tz, plumbing, starting_price=500, availability=ProviderProfile.Availability.AVAILABLE, verification_status=ProviderProfile.VerificationStatus.VERIFIED, experience_years=4)
    p2 = mk("+22241000002", "سالم", nkc, k, plumbing, starting_price=1500, availability=ProviderProfile.Availability.BUSY, experience_years=8)
    p3 = mk("+22241000003", "مريم", ndb, None, plumbing, starting_price=700, availability=ProviderProfile.Availability.AVAILABLE, experience_years=2)
    p4 = mk("+22241000004", "إبراهيم", nkc, tz, elec, starting_price=400, availability=ProviderProfile.Availability.AVAILABLE, experience_years=1)
    return {"plumbing": plumbing, "elec": elec, "nkc": nkc, "ndb": ndb, "tz": tz, "p1": p1, "p2": p2, "p3": p3, "p4": p4}


@pytest.mark.django_db
def test_search_profession_in_user_city_first(client, search_data):
    res = client.get(reverse("profiles:search"), {"profession": "plumbing", "city": "nouakchott"})
    assert res.status_code == 200
    names = [p.user.name for p in res.context["results"]]
    assert "أحمد" in names and "سالم" in names
    assert "مريم" not in names
    assert res.context["fallback_city"] is None


@pytest.mark.django_db
def test_search_falls_back_to_nearest_city(client, search_data):
    res = client.get(reverse("profiles:search"), {"q": "سباكة", "city": "zouerate"})
    assert res.status_code == 200
    assert res.context["fallback_city"].slug in {"nouakchott", "nouadhibou"}
    assert len(res.context["results"]) > 0


@pytest.mark.django_db
def test_filters_and_sort(client, search_data):
    res = client.get(reverse("profiles:search"), {"profession": "plumbing", "city": "nouakchott", "moughataa": search_data["tz"].id, "verified": "1", "max_price": "600", "availability": "available"})
    names = [p.user.name for p in res.context["results"]]
    assert names == ["أحمد"]

    res2 = client.get(reverse("profiles:search"), {"profession": "plumbing", "city": "nouakchott", "sort": "seniority"})
    names2 = [p.user.name for p in res2.context["results"]]
    assert names2[0] == "سالم"


@pytest.mark.django_db
def test_favorite_toggle(client, search_data):
    user = User.objects.create_user("+22249999999", password="Pass12345!", name="زبون")
    client.force_login(user)
    url = reverse("profiles:toggle_favorite", args=[search_data["p1"].id])
    res = client.post(url, {"next": reverse("profiles:search")})
    assert res.status_code == 302
    assert Favorite.objects.filter(user=user, provider=search_data["p1"]).exists()
    res = client.post(url, {"next": reverse("profiles:search")})
    assert not Favorite.objects.filter(user=user, provider=search_data["p1"]).exists()
