import datetime

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require

from . import services
from .followups import suggestions
from .models import AssistantSettings, Conversation, Message
from .render import answer_html


def _message(m, question=""):
    return {
        "id": m.pk,
        "role": m.role,
        "html": answer_html(m.content) if m.role == Message.Role.ASSISTANT else None,
        "text": m.content if m.role == Message.Role.USER else None,
        "feedback": m.feedback,
        "failed": m.failed,
        "suggestions": suggestions(m, question),
    }


def _remaining(user):
    config = AssistantSettings.current()
    return max(0, services.daily_limit(user, config) - services.asked_today(user))


@login_required
@require_GET
def conversation(request):
    """The user's latest conversation, so the panel reopens where they left off."""
    require(request.user, "assistant.use")
    latest = Conversation.objects.filter(user=request.user, role=roles.current_role(request)).first()
    history, question = [], ""
    if latest:
        for message in latest.messages.all():
            if message.role == Message.Role.USER:
                question = message.content
            history.append(_message(message, question))
    response = JsonResponse(
        {
            "conversation": latest.pk if latest else None,
            "messages": history,
            "remaining": _remaining(request.user),
        }
    )
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def ask(request):
    try:
        require(request.user, "assistant.use")
        conversation_id = request.POST.get("conversation")
        if conversation_id and not conversation_id.isdecimal():
            raise ActionNotAllowed("Start a new chat or reload the conversation.")
        current = Conversation.objects.filter(
            pk=conversation_id or None, user=request.user, role=roles.current_role(request)
        ).first()
        reply = services.ask(request.user, roles.current_role(request), request.POST.get("text", ""), current)
    except ActionNotAllowed as exc:
        return JsonResponse({"error": exc.reason, "remaining": _remaining(request.user)}, status=400)
    question = reply.conversation.messages.filter(role=Message.Role.USER).last()
    return JsonResponse(
        {
            "conversation": reply.conversation_id,
            "question": _message(question),
            "answer": _message(reply, question.content),
            "remaining": _remaining(request.user),
        }
    )


@login_required
@require_POST
def feedback(request, pk):
    message = get_object_or_404(Message, pk=pk, conversation__user=request.user, role=Message.Role.ASSISTANT)
    value = request.POST.get("value")
    message.feedback = {"1": 1, "-1": -1}.get(value, 0)
    message.save(update_fields=["feedback"])
    return JsonResponse({"feedback": message.feedback})


class SettingsForm(forms.ModelForm):
    class Meta:
        model = AssistantSettings
        fields = ["enabled", "student_daily_limit", "faculty_daily_limit"]
        labels = {
            "enabled": "Assistant switched on",
            "student_daily_limit": "Questions per student per day",
            "faculty_daily_limit": "Questions per faculty member per day",
        }
        widgets = {
            "student_daily_limit": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
            "faculty_daily_limit": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
        }


@login_required
def manage(request):
    """Admin: switch, limits, usage and answers marked unhelpful (D-08)."""
    require(request.user, "assistant.manage")
    config = AssistantSettings.current()
    form = SettingsForm(request.POST or None, instance=config)
    if request.method == "POST" and form.is_valid():
        old = {"enabled": config.enabled}
        form.save()
        record(request.user, "assistant.settings", config, old=old, new=form.cleaned_data)
        messages.success(request, "Assistant settings saved.")
        return redirect("assistant:manage")
    week = timezone.now() - datetime.timedelta(days=7)
    answers = Message.objects.filter(role=Message.Role.ASSISTANT, created_at__gte=week)
    usage = answers.aggregate(
        total=Count("id"),
        failed=Count("id", filter=Q(failed=True)),
        helpful=Count("id", filter=Q(feedback=1)),
        unhelpful=Count("id", filter=Q(feedback=-1)),
        tokens=Sum("tokens"),
    )
    usage["people"] = answers.values("conversation__user").distinct().count()
    unhelpful = []
    for answer in answers.filter(feedback=-1).select_related("conversation__user").order_by("-created_at")[:20]:
        question = answer.conversation.messages.filter(role=Message.Role.USER, created_at__lte=answer.created_at).last()
        unhelpful.append({"question": question, "answer": answer})
    return render(request, "assistant/manage.html", {"form": form, "usage": usage, "unhelpful": unhelpful})
