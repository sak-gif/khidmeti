import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from accounts.models import User
from catalog.models import Category, City, Profession
from messaging.models import Conversation, Message
from messaging.services import (
    get_conversations_summary,
    get_or_create_conversation,
    get_or_create_conversation_for_mission,
    send_message,
    unread_messages_count,
)
from notifications.models import Notification
from profiles.models import ProviderProfile
from requests_offers.services import accept_offer, create_offer, create_request

GIF_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff"
    b"!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00"
    b"\x00\x02\x02D\x01\x00;"
)


def make_gif(name="msg.gif"):
    return SimpleUploadedFile(name, GIF_BYTES, content_type="image/gif")


@pytest.fixture(autouse=True)
def isolated_media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.MEDIA_URL = "/media/"
    settings.DEBUG = True
    return tmp_path


@pytest.fixture
def base_data(db):
    cat = Category.objects.create(name="بناء", slug="msg-cat")
    prof = Profession.objects.create(category=cat, name="كهرباء", slug="msg-elec")
    city = City.objects.create(name="نواكشوط", slug="msg-city")
    client = User.objects.create_user("+22252000001", password="Pass12345!", name="زبون رسائل")
    prov_user = User.objects.create_user("+22252000002", password="Pass12345!", name="مزوّد رسائل", mode=User.Mode.PROVIDER)
    provider = ProviderProfile.objects.create(
        user=prov_user, city=city, verification_status=ProviderProfile.VerificationStatus.VERIFIED
    )
    provider.professions.add(prof)
    outsider = User.objects.create_user("+22252000003", password="Pass12345!", name="غريب")
    return {
        "cat": cat, "prof": prof, "city": city, "client": client,
        "prov_user": prov_user, "provider": provider, "outsider": outsider,
    }


def make_accepted(data):
    req = create_request(client=data["client"], data={
        "title": "إصلاح قاطع كهرباء", "description": "المنزل يحتاج كهربائي", "profession": data["prof"], "city": data["city"],
    })
    offer = create_offer(user=data["prov_user"], req=req, price=3000, duration_days=1)
    mission = accept_offer(client=data["client"], offer=offer)
    return req, offer, mission


@pytest.mark.django_db
def test_conversation_requires_accepted_offer(base_data):
    req = create_request(client=base_data["client"], data={
        "title": "طلب مفتوح", "description": "وصف", "profession": base_data["prof"],
    })
    create_offer(user=base_data["prov_user"], req=req, price=1000)

    with pytest.raises(ValidationError):
        get_or_create_conversation(user=base_data["client"], request_obj=req, provider=base_data["provider"])
    assert Conversation.objects.count() == 0


@pytest.mark.django_db
def test_text_and_image_messages_via_http_and_read_tracking(client, base_data):
    req, offer, mission = make_accepted(base_data)

    client.force_login(base_data["client"])
    r = client.get(reverse("messaging:from_mission", args=[mission.pk]))
    assert r.status_code == 302
    conv = Conversation.objects.get()
    assert r.url == reverse("messaging:detail", args=[conv.pk])

    # empty message rejected by form (re-renders page with form error)
    r = client.post(reverse("messaging:detail", args=[conv.pk]), data={"body": "   "})
    assert r.status_code == 200
    assert Message.objects.count() == 0

    r = client.post(reverse("messaging:detail", args=[conv.pk]), data={"body": "السلام عليكم، متى تصل؟"})
    assert r.status_code == 302
    msg = Message.objects.get()
    assert msg.body == "السلام عليكم، متى تصل؟" and msg.sender == base_data["client"] and not msg.is_read
    assert unread_messages_count(base_data["client"]) == 0
    assert unread_messages_count(base_data["prov_user"]) == 1
    notif = Notification.objects.filter(user=base_data["prov_user"], kind=Notification.Kind.NEW_MESSAGE).get()
    assert notif.url == reverse("messaging:detail", args=[conv.pk])
    assert base_data["client"].name in notif.title

    # provider sees header badge count in context
    client.force_login(base_data["prov_user"])
    r = client.get(reverse("home"))
    assert r.context["unread_messages_count"] == 1
    assert r.context["unread_notifications_count"] >= 1

    # provider opens conversation -> marks client messages read
    r = client.get(reverse("messaging:detail", args=[conv.pk]))
    assert r.status_code == 200
    msg.refresh_from_db()
    assert msg.is_read and msg.read_at is not None
    assert unread_messages_count(base_data["prov_user"]) == 0

    # provider sends image-only message
    r = client.post(
        reverse("messaging:detail", args=[conv.pk]),
        data={"body": "", "image": make_gif()},
    )
    assert r.status_code == 302
    img_msg = Message.objects.filter(sender=base_data["prov_user"]).get()
    assert img_msg.image and not img_msg.body

    # non-image file rejected by ImageField (re-renders form)
    bad = SimpleUploadedFile("note.txt", b"not an image", content_type="text/plain")
    r = client.post(reverse("messaging:detail", args=[conv.pk]), data={"image": bad})
    assert r.status_code == 200
    assert Message.objects.count() == 2

    # image URL accessible only to participants + staff
    url = img_msg.image.url
    assert url.startswith("/media/messages/images/")

    client.force_login(base_data["client"])
    r = client.get(url)
    assert r.status_code == 200
    assert b"".join(r.streaming_content) == GIF_BYTES

    client.force_login(base_data["prov_user"])
    assert client.get(url).status_code == 200

    admin = User.objects.create_superuser("+22252999999", password="Pass12345!", name="Admin")
    client.force_login(admin)
    assert client.get(url).status_code == 200

    client.force_login(base_data["outsider"])
    assert client.get(url).status_code == 404
    assert client.get(url.replace("/media/", "/media/foo/../", 1)).status_code == 404

    client.logout()
    assert client.get(url).status_code in (302, 404)


@pytest.mark.django_db
def test_message_service_validation_and_limits(base_data):
    req, offer, mission = make_accepted(base_data)
    conv = get_or_create_conversation_for_mission(user=base_data["client"], mission=mission)

    with pytest.raises(ValidationError):
        send_message(sender=base_data["client"], conversation=conv, body="  ")
    big = make_gif("big.gif")
    big.size = 6 * 1024 * 1024
    with pytest.raises(ValidationError):
        send_message(sender=base_data["client"], conversation=conv, image=big)
    with pytest.raises(ValidationError):
        send_message(sender=base_data["client"], conversation=conv, body="x" * 5001)
    assert Message.objects.count() == 0


@pytest.mark.django_db
def test_non_participants_denied_and_anonymous_redirected(client, base_data):
    req, offer, mission = make_accepted(base_data)
    conv = get_or_create_conversation_for_mission(user=base_data["client"], mission=mission)

    client.force_login(base_data["outsider"])
    assert client.get(reverse("messaging:list")).status_code == 200
    assert client.get(reverse("messaging:detail", args=[conv.pk])).status_code == 403
    assert client.post(reverse("messaging:detail", args=[conv.pk]), data={"body": "hack"}).status_code == 403
    assert client.get(reverse("messaging:from_mission", args=[mission.pk])).status_code == 403
    assert Message.objects.count() == 0

    with pytest.raises(PermissionDenied):
        send_message(sender=base_data["outsider"], conversation=conv, body="nope")
    with pytest.raises(PermissionDenied):
        get_or_create_conversation_for_mission(user=base_data["outsider"], mission=mission)

    client.logout()
    assert client.get(reverse("messaging:list")).status_code == 302
    assert client.get(reverse("messaging:detail", args=[conv.pk])).status_code == 302


@pytest.mark.django_db
def test_conversations_summary_unread_counts(base_data):
    req, offer, mission = make_accepted(base_data)
    conv = get_or_create_conversation(user=base_data["client"], request_obj=req)
    assert conv == get_or_create_conversation(user=base_data["prov_user"], request_obj=req)

    send_message(sender=base_data["prov_user"], conversation=conv, body="أول رسالة")
    send_message(sender=base_data["prov_user"], conversation=conv, body="ثاني رسالة")
    send_message(sender=base_data["client"], conversation=conv, body="رد الزبون")

    summary = get_conversations_summary(base_data["client"])
    assert len(summary) == 1
    assert summary[0].unread_count == 2
    assert summary[0].last_message.body == "رد الزبون"

    summary_prov = get_conversations_summary(base_data["prov_user"])
    assert summary_prov[0].unread_count == 1
