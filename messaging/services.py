from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from notifications.models import Notification
from notifications.services import notify_user
from requests_offers.models import Mission, Offer
from .models import Conversation, Message

MAX_MESSAGE_LENGTH = 5000
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def user_can_access_conversation(user, conversation):
    from accounts.services import is_user_suspended

    if not user or not user.is_authenticated or not user.is_active or is_user_suspended(user):
        return False
    return user.id in (conversation.client_id, conversation.provider.user_id)


def _get_participant_role(user, request_obj, provider):
    if not user or not user.is_authenticated:
        raise PermissionDenied("auth required")
    if provider.user_id == user.id and request_obj.client_id != user.id:
        return "provider"
    if request_obj.client_id == user.id and provider.user_id != user.id:
        return "client"
    raise PermissionDenied("not conversation participant")


def get_or_create_conversation(*, user, request_obj, provider=None):
    if provider is None:
        accepted = (
            Offer.objects.filter(request=request_obj, status=Offer.Status.ACCEPTED)
            .select_related("provider")
            .first()
        )
        if not accepted:
            raise ValidationError(_("المحادثة متاحة بعد قبول أحد العروض."))
        provider = accepted.provider

    _get_participant_role(user, request_obj, provider)

    if not Offer.objects.filter(request=request_obj, provider=provider, status=Offer.Status.ACCEPTED).exists():
        raise ValidationError(_("المحادثة متاحة بعد قبول العرض."))

    client = request_obj.client
    try:
        with transaction.atomic():
            conversation, _created = Conversation.objects.get_or_create(
                request=request_obj,
                client=client,
                provider=provider,
            )
    except IntegrityError:
        conversation = Conversation.objects.get(
            request=request_obj, client=client, provider=provider
        )
    return conversation


def get_or_create_conversation_for_mission(*, user, mission):
    if not user or not user.is_authenticated:
        raise PermissionDenied("auth required")
    if user.id not in (mission.client_id, mission.provider.user_id):
        raise PermissionDenied("not mission participant")
    conversation, _created = Conversation.objects.get_or_create(
        request=mission.request,
        client=mission.client,
        provider=mission.provider,
    )
    return conversation


def get_conversations_summary(user):
    qs = (
        Conversation.objects.filter(Q(client=user) | Q(provider__user=user))
        .select_related("request", "client", "provider__user")
        .order_by("-updated_at")
    )
    convs = list(qs[:100])
    conv_ids = [c.pk for c in convs]
    unread_rows = (
        Message.objects.filter(conversation_id__in=conv_ids, is_read=False)
        .exclude(sender=user)
        .values("conversation_id")
        .annotate(n=Count("id"))
    )
    unread_map = {r["conversation_id"]: r["n"] for r in unread_rows}
    last_messages = {}
    for c in convs:
        c.unread_count = unread_map.get(c.pk, 0)
        last_messages[c.pk] = c.messages.order_by("-created_at").first()
        c.last_message = last_messages[c.pk]
    return convs


def get_conversation_messages(*, user, conversation):
    if not user_can_access_conversation(user, conversation):
        raise PermissionDenied("not conversation participant")
    mark_conversation_read(user=user, conversation=conversation)
    return (
        conversation.messages.select_related("sender")
        .order_by("created_at", "pk")
    )


def mark_conversation_read(*, user, conversation):
    if not user_can_access_conversation(user, conversation):
        raise PermissionDenied("not conversation participant")
    return (
        Message.objects.filter(conversation=conversation, is_read=False)
        .exclude(sender=user)
        .update(is_read=True, read_at=timezone.now())
    )


def send_message(*, sender, conversation, body="", image=None):
    if not user_can_access_conversation(sender, conversation):
        raise PermissionDenied("not conversation participant")
    body = (body or "").strip()
    if len(body) > MAX_MESSAGE_LENGTH:
        raise ValidationError(_("الرسالة طويلة جداً (الحد الأقصى 5000 حرف)."))
    if image is not None:
        from khidmeti.images import prepare_raster_upload

        if getattr(image, "size", 0) > MAX_IMAGE_BYTES:
            raise ValidationError(_("حجم الصورة كبير جداً (الحد الأقصى 5 ميجابايت)."))
        image = prepare_raster_upload(image, max_side=1600, quality=82)
    if not body and image is None:
        raise ValidationError(_("اكتب نص الرسالة أو أرفق صورة."))

    now = timezone.now()
    with transaction.atomic():
        message = Message.objects.create(
            conversation=conversation,
            sender=sender,
            body=body,
            image=image,
        )
        Conversation.objects.filter(pk=conversation.pk).update(updated_at=now)

    recipient = (
        conversation.provider.user
        if sender.id == conversation.client_id
        else conversation.client
    )
    preview = body[:140] if body else str(_("أرسل صورة"))
    notify_user(
        user=recipient,
        kind=Notification.Kind.NEW_MESSAGE,
        title=str(_("رسالة جديدة من %(name)s")) % {"name": sender.name},
        body=preview,
        url=reverse("messaging:detail", args=[conversation.pk]),
    )
    return message


def unread_messages_count(user):
    if not user or not user.is_authenticated:
        return 0
    return (
        Message.objects.filter(
            Q(conversation__client=user) | Q(conversation__provider__user=user),
            is_read=False,
        )
        .exclude(sender=user)
        .count()
    )


def user_can_view_message_image(user, path):
    from accounts.services import is_user_suspended
    from profiles.services import normalize_media_path

    if not user or not user.is_authenticated or not user.is_active or is_user_suspended(user):
        return False
    path = normalize_media_path(path or "")
    if not path.startswith("messages/images/"):
        return False
    messages = Message.objects.filter(image=path).select_related(
        "conversation", "conversation__client", "conversation__provider__user"
    )
    if user.is_staff or user.is_superuser:
        return messages.exists()
    return any(user_can_access_conversation(user, m.conversation) for m in messages)


def get_mission_messages_for_staff(*, user, mission):
    from accounts.services import ensure_staff_user

    ensure_staff_user(user)
    return list(
        Message.objects.filter(
            conversation__request_id=mission.request_id,
            conversation__client_id=mission.client_id,
        )
        .select_related("sender")
        .order_by("created_at")[:300]
    )
