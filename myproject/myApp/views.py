import calendar
import json
import re
from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .forms import AccessCheckForm, LockForm, MeetingForm, NFCCardForm, SignUpForm, VisitorForm
from .models import AccessLog, Lock, Meeting, NFCCard

UKRAINIAN_MONTHS = [
    "",
    "січень",
    "лютий",
    "березень",
    "квітень",
    "травень",
    "червень",
    "липень",
    "серпень",
    "вересень",
    "жовтень",
    "листопад",
    "грудень",
]

ACCESS_REASON_LABELS = {
    AccessLog.REASON_ACCESS_GRANTED: "Доступ дозволено",
    AccessLog.REASON_CARD_NOT_FOUND: "Картку не знайдено",
    AccessLog.REASON_CARD_INACTIVE: "Картка неактивна",
    AccessLog.REASON_LOCK_NOT_FOUND: "Замок не знайдено",
    AccessLog.REASON_LOCK_INACTIVE: "Замок неактивний",
    AccessLog.REASON_PERMISSION_NOT_FOUND: "Немає активної зустрічі для цієї картки та замка",
    AccessLog.REASON_PERMISSION_EXPIRED: "Час доступу вже минув",
    AccessLog.REASON_SYSTEM_ERROR: "Системна помилка",
}


def normalize_uid(uid):
    return re.sub(r"[^0-9A-Fa-f]", "", uid or "").upper()


def uid_lookup_values(uid):
    normalized_uid = normalize_uid(uid)
    values = [normalized_uid]
    without_leading_zeroes = normalized_uid.lstrip("0")
    if without_leading_zeroes and without_leading_zeroes not in values:
        values.append(without_leading_zeroes)
    return values


def _normalize_requested_at(requested_at):
    if requested_at is None:
        return timezone.localtime()
    if timezone.is_naive(requested_at):
        return timezone.make_aware(requested_at, timezone.get_current_timezone())
    return timezone.localtime(requested_at)


def evaluate_access(uid, device_id, requested_at=None, raw_request=None):
    requested_at = _normalize_requested_at(requested_at)
    raw_request = raw_request or {}
    normalized_uid = normalize_uid(uid)

    card = NFCCard.objects.select_related("owner").filter(uid__in=uid_lookup_values(uid)).first()
    lock = Lock.objects.filter(device_id=device_id).first()

    log_data = {
        "uid": normalized_uid,
        "card": card,
        "lock": lock,
        "raw_request": raw_request,
        "card_found": bool(card),
    }

    if not card:
        reason = AccessLog.REASON_CARD_NOT_FOUND
        result = AccessLog.RESULT_DENIED
    elif not card.is_active:
        reason = AccessLog.REASON_CARD_INACTIVE
        result = AccessLog.RESULT_DENIED
    elif not lock:
        reason = AccessLog.REASON_LOCK_NOT_FOUND
        result = AccessLog.RESULT_DENIED
    elif not lock.is_active:
        reason = AccessLog.REASON_LOCK_INACTIVE
        result = AccessLog.RESULT_DENIED
    else:
        meeting = (
            Meeting.objects.select_related("attendee", "lock", "card")
            .filter(
                card=card,
                lock=lock,
                status=Meeting.STATUS_SCHEDULED,
                starts_at__lte=requested_at,
                ends_at__gte=requested_at,
            )
            .first()
        )

        if meeting:
            reason = AccessLog.REASON_ACCESS_GRANTED
            result = AccessLog.RESULT_ALLOWED
        else:
            has_past_window = Meeting.objects.filter(
                card=card,
                lock=lock,
                status=Meeting.STATUS_SCHEDULED,
                ends_at__lt=requested_at,
            ).exists()
            reason = (
                AccessLog.REASON_PERMISSION_EXPIRED
                if has_past_window
                else AccessLog.REASON_PERMISSION_NOT_FOUND
            )
            result = AccessLog.RESULT_DENIED

    access_log = AccessLog.objects.create(result=result, reason=reason, **log_data)

    return {
        "allowed": result == AccessLog.RESULT_ALLOWED,
        "reason": reason,
        "reason_label": ACCESS_REASON_LABELS.get(reason, reason),
        "requested_at": requested_at,
        "card": card,
        "lock": lock,
        "log": access_log,
    }


def _build_month_grid(selected_date):
    month_calendar = calendar.Calendar(firstweekday=0)
    month_start = selected_date.replace(day=1)
    if month_start.month == 12:
        next_month = month_start.replace(year=month_start.year + 1, month=1, day=1)
    else:
        next_month = month_start.replace(month=month_start.month + 1, day=1)

    month_start_dt = timezone.make_aware(datetime.combine(month_start, time.min))
    next_month_dt = timezone.make_aware(datetime.combine(next_month, time.min))

    meetings = (
        Meeting.objects.filter(starts_at__gte=month_start_dt, starts_at__lt=next_month_dt)
        .values_list("starts_at", flat=True)
    )
    meetings_per_day = {}
    for dt in meetings:
        local_date = timezone.localtime(dt).date()
        meetings_per_day[local_date] = meetings_per_day.get(local_date, 0) + 1

    weeks = []
    today = timezone.localdate()
    for week in month_calendar.monthdatescalendar(selected_date.year, selected_date.month):
        weeks.append(
            [
                {
                    "date": day,
                    "day": day.day,
                    "in_month": day.month == selected_date.month,
                    "is_today": day == today,
                    "is_selected": day == selected_date,
                    "meetings_count": meetings_per_day.get(day, 0),
                }
                for day in week
            ]
        )

    return {
        "label": f"{UKRAINIAN_MONTHS[month_start.month]} {month_start.year}",
        "prev_month": (month_start - timedelta(days=1)).replace(day=1),
        "next_month": next_month,
        "weeks": weeks,
    }


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    form = SignUpForm()
    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Акаунт створено. Можна працювати з панеллю.")
            return redirect("dashboard")

    return render(request, "myApp/signup.html", {"form": form})


@login_required
def dashboard(request):
    selected_date_raw = request.GET.get("date")
    if selected_date_raw:
        try:
            selected_date = datetime.strptime(selected_date_raw, "%Y-%m-%d").date()
        except ValueError:
            selected_date = timezone.localdate()
    else:
        selected_date = timezone.localdate()

    visitor_form = VisitorForm(prefix="visitor")
    card_form = NFCCardForm(prefix="card")
    lock_form = LockForm(prefix="lock")
    meeting_form = MeetingForm(prefix="meeting")
    access_form = AccessCheckForm(prefix="access")
    access_result = None

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "create_visitor":
            visitor_form = VisitorForm(request.POST, prefix="visitor")
            if visitor_form.is_valid():
                visitor_form.save()
                messages.success(request, "Користувача додано.")
                return redirect(f"/?date={selected_date.isoformat()}")

        elif action == "create_card":
            card_form = NFCCardForm(request.POST, prefix="card")
            if card_form.is_valid():
                card_form.save()
                messages.success(request, "NFC-картку збережено.")
                return redirect(f"/?date={selected_date.isoformat()}")

        elif action == "create_lock":
            lock_form = LockForm(request.POST, prefix="lock")
            if lock_form.is_valid():
                lock_form.save()
                messages.success(request, "Кабінет додано.")
                return redirect(f"/?date={selected_date.isoformat()}")

        elif action == "create_meeting":
            meeting_form = MeetingForm(request.POST, prefix="meeting")
            if meeting_form.is_valid():
                meeting = meeting_form.save(commit=False)
                meeting.created_by = request.user
                meeting.save()
                messages.success(request, "Зустріч заплановано.")
                return redirect(f"/?date={timezone.localtime(meeting.starts_at).date().isoformat()}")

        elif action == "check_access":
            access_form = AccessCheckForm(request.POST, prefix="access")
            if access_form.is_valid():
                access_result = evaluate_access(
                    uid=access_form.cleaned_data["uid"],
                    device_id=access_form.cleaned_data["device_id"],
                    requested_at=access_form.cleaned_data.get("requested_at"),
                    raw_request={"source": "dashboard_form"},
                )
                if access_result["allowed"]:
                    messages.success(request, "Доступ дозволено.")
                else:
                    messages.error(request, "Доступ заборонено.")

    day_start = timezone.make_aware(datetime.combine(selected_date, time.min))
    day_end = timezone.make_aware(datetime.combine(selected_date, time.max))

    day_meetings = (
        Meeting.objects.select_related("attendee", "card", "lock")
        .filter(starts_at__gte=day_start, starts_at__lte=day_end)
        .order_by("starts_at")
    )
    upcoming_meetings = (
        Meeting.objects.select_related("attendee", "card", "lock")
        .filter(ends_at__gte=timezone.now(), status=Meeting.STATUS_SCHEDULED)
        .order_by("starts_at")[:8]
    )

    users = (
        NFCCard.objects.select_related("owner")
        .exclude(owner=None)
        .order_by("owner__email", "uid")
    )
    locks = Lock.objects.order_by("name")
    month_grid = _build_month_grid(selected_date)

    context = {
        "visitor_form": visitor_form,
        "card_form": card_form,
        "lock_form": lock_form,
        "meeting_form": meeting_form,
        "access_form": access_form,
        "access_result": access_result,
        "selected_date": selected_date,
        "day_meetings": day_meetings,
        "upcoming_meetings": upcoming_meetings,
        "users_with_cards": users,
        "locks": locks,
        "month_grid": month_grid,
        "stats": {
            "users_count": NFCCard.objects.exclude(owner=None).values("owner").distinct().count(),
            "cards_count": NFCCard.objects.count(),
            "locks_count": Lock.objects.count(),
            "meetings_count": Meeting.objects.count(),
        },
    }
    return render(request, "myApp/dashboard.html", context)


@csrf_exempt
def access_api(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Use POST."}, status=405)

    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"detail": "Invalid JSON."}, status=400)

    requested_at_raw = payload.get("requested_at")
    requested_at = None
    if requested_at_raw:
        try:
            requested_at = datetime.fromisoformat(requested_at_raw)
        except ValueError:
            return JsonResponse({"detail": "Invalid requested_at format."}, status=400)

    uid = payload.get("uid")
    device_id = payload.get("device_id")
    if not uid or not device_id:
        return JsonResponse({"detail": "uid and device_id are required."}, status=400)

    result = evaluate_access(
        uid=uid,
        device_id=device_id,
        requested_at=requested_at,
        raw_request=payload,
    )
    return JsonResponse(
        {
            "allowed": result["allowed"],
            "reason": result["reason"],
            "reason_label": result["reason_label"],
            "requested_at": result["requested_at"].isoformat(),
            "unlock_ms": 3000 if result["allowed"] else 0,
            "card": result["card"].uid if result["card"] else None,
            "lock": result["lock"].device_id if result["lock"] else None,
        }
    )
