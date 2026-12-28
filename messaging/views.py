from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from django.utils.translation import gettext as _

from requests_offers.models import Mission
from .forms import MessageForm
from .models import Conversation
from .services import (
    get_conversation_messages,
    get_conversations_summary,
    get_or_create_conversation_for_mission,
    send_message,
    user_can_access_conversation,
)


@login_required
def conversation_list_view(request):
    conversations = get_conversations_summary(request.user)
    return render(request, "messaging/conversation_list.html", {"conversations": conversations})


@login_required
def conversation_detail_view(request, pk):
    conversation = get_object_or_404(
        Conversation.objects.select_related("request", "client", "provider__user"),
        pk=pk,
    )
    if not user_can_access_conversation(request.user, conversation):
        raise PermissionDenied

    if request.method == "POST":
        form = MessageForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                send_message(
                    sender=request.user,
                    conversation=conversation,
                    body=form.cleaned_data["body"],
                    image=form.cleaned_data.get("image"),
                )
            except ValidationError as e:
                messages.error(request, e.messages[0])
            else:
                messages.success(request, _("تم إرسال الرسالة."))
            return redirect("messaging:detail", pk=conversation.pk)
    else:
        form = MessageForm()

    chat_messages = get_conversation_messages(user=request.user, conversation=conversation)
    other_user = (
        conversation.provider.user
        if request.user.id == conversation.client_id
        else conversation.client
    )
    mission = Mission.objects.filter(request=conversation.request).first()
    return render(request, "messaging/conversation_detail.html", {
        "conversation": conversation,
        "chat_messages": chat_messages,
        "form": form,
        "other_user": other_user,
        "mission": mission,
    })


@login_required
def conversation_from_mission_view(request, mission_id):
    mission = get_object_or_404(
        Mission.objects.select_related("request", "client", "provider__user"),
        pk=mission_id,
    )
    conversation = get_or_create_conversation_for_mission(user=request.user, mission=mission)
    return redirect("messaging:detail", pk=conversation.pk)
