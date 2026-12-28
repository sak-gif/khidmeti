from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from accounts.models import User
from catalog.models import Category, City, Profession
from profiles.models import GalleryItem, ProviderProfile


@pytest.fixture(autouse=True)
def isolated_media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.MEDIA_URL = "/media/"
    settings.DEBUG = True
    return tmp_path


@pytest.fixture
def provider_user(db):
    cat = Category.objects.create(name="بناء", slug="b1")
    prof = Profession.objects.create(category=cat, name="سباكة", slug="plumbing")
    city = City.objects.create(name="نواكشوط", slug="nouakchott")
    user = User.objects.create_user(
        "+22260000001", password="Pass12345!", name="مزوّد", mode=User.Mode.PROVIDER
    )
    return {"user": user, "prof": prof, "city": city, "cat": cat}


def make_image(name="pic.gif"):
    gif = (
        b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff"
        b"!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00"
        b"\x00\x02\x02D\x01\x00;"
    )
    return SimpleUploadedFile(name, gif, content_type="image/gif")


@pytest.mark.django_db
def test_profile_templates_render_and_links_present(client, provider_user):
    user = provider_user["user"]
    profile = ProviderProfile.objects.create(
        user=user,
        city=provider_user["city"],
        bio="خبير سباكة",
        verification_status=ProviderProfile.VerificationStatus.VERIFIED,
        starting_price=500,
    )
    profile.professions.add(provider_user["prof"])

    home_res = client.get(reverse("home"))
    assert home_res.status_code == 200
    assert reverse("profiles:detail", args=[profile.pk]) in home_res.content.decode()
    assert user.name in home_res.content.decode()

    search_res = client.get(reverse("profiles:search"))
    assert search_res.status_code == 200
    assert reverse("profiles:detail", args=[profile.pk]) in search_res.content.decode()

    detail_res = client.get(reverse("profiles:detail", args=[profile.pk]))
    assert detail_res.status_code == 200
    assert user.name in detail_res.content.decode()
    assert reverse("profiles:my_profile") not in detail_res.content.decode()

    client.force_login(user)
    owner_detail_res = client.get(reverse("profiles:detail", args=[profile.pk]))
    assert reverse("profiles:my_profile") in owner_detail_res.content.decode()

    my_res = client.get(reverse("profiles:my_profile"))
    assert my_res.status_code == 200
    assert reverse("profiles:detail", args=[profile.pk]) in my_res.content.decode()
    assert reverse("profiles:verification_submit") in my_res.content.decode()
    assert reverse("profiles:gallery_add") in my_res.content.decode()

    account_res = client.get(reverse("accounts:profile"))
    assert account_res.status_code == 200
    assert reverse("profiles:my_profile") in account_res.content.decode()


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
def test_gallery_add_and_delete_scoped_to_owner(client, provider_user):
    user = provider_user["user"]
    client.force_login(user)
    res = client.post(reverse("profiles:gallery_add"), {
        "image": make_image(),
        "description": "قبل وبعد",
    })
    assert res.status_code == 302
    item = GalleryItem.objects.get(provider=user.provider_profile)
    assert item.image.storage.exists(item.image.name)
    assert item.image.url.startswith("/media/profiles/gallery/")

    public_media = client.get(item.image.url)
    assert public_media.status_code == 200

    other = User.objects.create_user("+22260000004", password="Pass12345!", name="غيره")
    client.force_login(other)
    client.post(reverse("profiles:gallery_delete", args=[item.pk]))
    assert GalleryItem.objects.filter(pk=item.pk).exists()

    client.force_login(user)
    client.post(reverse("profiles:gallery_delete", args=[item.pk]))
    assert not GalleryItem.objects.filter(pk=item.pk).exists()
    assert not item.image.storage.exists(item.image.name)


@pytest.mark.django_db
def test_verified_provider_can_send_offer_only_when_verified(provider_user):
    from requests_offers.services import can_provider_offer, create_request

    client_user = User.objects.create_user("+22260000003", password="Pass12345!", name="زبون")
    profile = ProviderProfile.objects.create(user=provider_user["user"], city=provider_user["city"])
    profile.professions.add(provider_user["prof"])
    req = create_request(client=client_user, data={
        "title": "t",
        "description": "d",
        "profession": provider_user["prof"],
        "city": provider_user["city"],
    })
    ok, err = can_provider_offer(provider_user["user"], req)
    assert ok is False
    assert err

    profile.verification_status = ProviderProfile.VerificationStatus.VERIFIED
    profile.save(update_fields=["verification_status"])
    ok2, err2 = can_provider_offer(provider_user["user"], req)
    assert ok2 is True
    assert err2 is None


@pytest.mark.django_db
def test_verification_files_are_private(client, provider_user, isolated_media):
    user = provider_user["user"]
    client.force_login(user)
    id_bytes = b"SECRET-ID-CONTENT"
    diploma_bytes = b"SECRET-DIPLOMA-CONTENT"
    res = client.post(reverse("profiles:verification_submit"), {
        "id_document": SimpleUploadedFile("id.txt", id_bytes, content_type="text/plain"),
        "diploma_document": SimpleUploadedFile("diploma.txt", diploma_bytes, content_type="text/plain"),
    })
    assert res.status_code == 302

    p = ProviderProfile.objects.get(user=user)
    assert p.verification_status == ProviderProfile.VerificationStatus.PENDING
    assert p.id_document.name.startswith("profiles/verification/")
    assert p.diploma_document.name.startswith("profiles/verification/")

    id_url = p.id_document.url
    diploma_url = p.diploma_document.url
    assert id_url.startswith("/media/profiles/verification/")
    assert diploma_url.startswith("/media/profiles/verification/")

    # Stored inside media root on disk for this test
    assert Path(isolated_media, p.id_document.name).exists()

    # Owner can read both
    for url, expected in ((id_url, id_bytes), (diploma_url, diploma_bytes)):
        r = client.get(url)
        assert r.status_code == 200
        assert b"".join(r.streaming_content) == expected

    # Staff / admin can read both
    admin = User.objects.create_superuser("+22260000009", password="Pass12345!", name="Admin")
    client.force_login(admin)
    for url in (id_url, diploma_url):
        r = client.get(url)
        assert r.status_code == 200
        assert b"".join(r.streaming_content) not in (b"",)

    # Another authenticated user gets 404 on direct and obfuscated URLs
    other = User.objects.create_user("+22260000002", password="Pass12345!", name="آخر")
    client.force_login(other)
    for url in (id_url, diploma_url):
        for candidate in (
            url,
            url.replace("/media/", "/media//", 1),
            url.replace("/media/", "/media/./", 1),
            url.replace("/media/", "/media/fake/../", 1),
            url.replace("/media/", "/media/%2e%2e/media/", 1),
        ):
            r = client.get(candidate)
            assert r.status_code == 404
            body = getattr(r, "streaming_content", None)
            if body is not None:
                content = b"".join(body)
            else:
                content = r.content
            assert id_bytes not in content
            assert diploma_bytes not in content

    # Staff can still read via traversal-normalized URL because path normalizes to owned file
    client.force_login(admin)
    r_norm = client.get(id_url.replace("/media/", "/media/x/../", 1))
    assert r_norm.status_code == 200
    assert b"".join(r_norm.streaming_content) == id_bytes

    # Anonymous users cannot read
    client.logout()
    for url in (id_url, diploma_url):
        r = client.get(url)
        assert r.status_code in (302, 404)
        assert id_bytes not in r.content
        assert diploma_bytes not in r.content


@pytest.mark.django_db
def test_unowned_verification_path_returns_404(client, provider_user, isolated_media):
    user = provider_user["user"]
    victim_dir = Path(isolated_media) / "profiles" / "verification" / "ids"
    victim_dir.mkdir(parents=True, exist_ok=True)
    (victim_dir / "someone_else.pdf").write_bytes(b"OTHER-PERSON-ID")

    profile = ProviderProfile.objects.create(user=user, city=provider_user["city"])
    profile.professions.add(provider_user["prof"])

    other = User.objects.create_user("+22260000005", password="Pass12345!", name="طرف ثالث")
    client.force_login(other)
    r = client.get("/media/profiles/verification/ids/someone_else.pdf")
    assert r.status_code == 404
