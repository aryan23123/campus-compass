import re
import uuid
import hashlib
from datetime import datetime
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db import connection
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from .forms import DirectorySubmissionForm, SignUpForm, TimetableRowForm, TimetableUploadForm
from .models import (
    Campus, CampusMembership, CommunityClass, DirectoryCategory, DirectoryEntry,
    DirectorySubmission, PersonalClass, ScheduleGroup, SubmissionConfirmation,
)
from .timetable import OCRUnavailable, extract_timetable, save_confirmed_rows
from .timetable import MAX_TIMETABLE_ROWS

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def health_check(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"status": "ok"})


def explore(request):
    campuses = Campus.objects.select_related("university").all()
    campus = campuses.filter(slug=request.GET.get("campus", "lpu-phagwara")).first() or campuses.first()
    categories = DirectoryCategory.objects.all()
    entries = DirectoryEntry.objects.none()
    if campus:
        entries = DirectoryEntry.objects.filter(
            campus=campus, status=DirectoryEntry.Status.PUBLISHED
        ).select_related("category", "campus", "campus__university")
        category = request.GET.get("category", "")
        area = request.GET.get("area", "")
        if category and categories.filter(slug=category).exists():
            entries = entries.filter(category__slug=category)
        if area:
            if area == "nearby":
                entries = entries.filter(category__slug__in=("off-campus-housing", "transport", "food", "essentials", "local-spots"))
            else:
                entries = entries.filter(area__icontains=area)
    return render(request, "directory/explore.html", {
        "campuses": campuses, "campus": campus, "categories": categories,
        "entries": entries, "selected_category": request.GET.get("category", ""),
        "selected_area": request.GET.get("area", ""),
    })


def help_page(request):
    campus = Campus.objects.filter(slug="lpu-phagwara").first()
    entries = DirectoryEntry.objects.filter(
        campus=campus, status=DirectoryEntry.Status.PUBLISHED,
        category__slug__in=("emergency", "healthcare", "student-support"),
    ).select_related("category") if campus else DirectoryEntry.objects.none()
    return render(request, "directory/help.html", {"help_entries": entries, "campus": campus})


@login_required
def today(request):
    personal = list(PersonalClass.objects.filter(user=request.user).select_related("group", "group__campus"))
    today_name = timezone.localdate().strftime("%A")
    personal_today = [item for item in personal if item.weekday.casefold() == today_name.casefold()]
    personal_today.sort(key=lambda item: item.start_time)
    verified_campuses = CampusMembership.objects.filter(
        user=request.user, verified=True, demo_membership=False,
    ).values_list("campus_id", flat=True)
    active_groups = ScheduleGroup.objects.filter(campus_id__in=verified_campuses)
    community = CommunityClass.objects.filter(
        group__in=active_groups, weekday__iexact=today_name,
        version__in=[group.active_version for group in active_groups],
    ).select_related("group", "group__campus")
    by_occurrence = {(item.group_id, item.occurrence_key): item for item in community}
    classes = []
    for item in personal_today:
        confirmed = by_occurrence.get((item.group_id, item.occurrence_key))
        classes.append({"item": item, "source": "Community-confirmed" if confirmed and confirmed.status == CommunityClass.Status.PUBLISHED else "Personal", "status": confirmed.status if confirmed else ""})
    for item in community:
        if not any(
            row["item"].group_id == item.group_id and row["item"].occurrence_key == item.occurrence_key for row in classes
        ):
            classes.append({
                "item": item, "source": "Community-confirmed" if item.status == CommunityClass.Status.PUBLISHED else "Last confirmed",
                "status": item.status,
            })
        else:
            found = next((row for row in classes if row["item"].group_id == item.group_id and row["item"].occurrence_key == item.occurrence_key), None)
            if found and item.status == CommunityClass.Status.DISPUTED:
                found["status"] = item.status
    classes.sort(key=lambda row: row["item"].start_time)
    now = timezone.localtime().time()
    next_class = next((row for row in classes if row["item"].start_time >= now), None)
    return render(request, "directory/today.html", {
        "classes": classes, "next_class": next_class, "today_name": today_name,
        "now": now,
    })


@login_required
def timetable_upload(request):
    if request.method != "POST":
        return render(request, "directory/timetable_upload.html", {"upload_form": TimetableUploadForm()})

    stage = request.POST.get("stage", "extract")
    if stage == "extract":
        form = TimetableUploadForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, "directory/timetable_upload.html", {"upload_form": form}, status=400)
        try:
            rows, image_fingerprint, raw_ocr = extract_timetable(form.cleaned_data["screenshot"])
        except OCRUnavailable as exc:
            form.add_error("screenshot", str(exc))
            return render(request, "directory/timetable_upload.html", {"upload_form": form}, status=503)
        except ValueError as exc:
            form.add_error("screenshot", str(exc))
            return render(request, "directory/timetable_upload.html", {"upload_form": form}, status=400)
        token = uuid.uuid4().hex
        pending = request.session.get("pending_ocr", {})
        current_time = timezone.now().timestamp()
        pending = {
            key: value for key, value in pending.items()
            if current_time - value["at"] <= 1800
        }
        pending[token] = {"fingerprint": image_fingerprint, "at": timezone.now().timestamp()}
        pending = dict(sorted(pending.items(), key=lambda item: item[1]["at"])[-5:])
        request.session["pending_ocr"] = pending
        campus = form.cleaned_data["campus"]
        return render(request, "directory/timetable_preview.html", {
            "rows": rows, "token": token, "campus": campus,
            "program": form.cleaned_data["program"],
            "academic_term": form.cleaned_data["academic_term"],
            "section": form.cleaned_data["section"],
            "ocr_excerpt": raw_ocr[:1200],
            "weekdays": WEEKDAYS,
        })

    if stage != "confirm":
        return HttpResponseBadRequest("Unknown timetable upload stage.")
    token = request.POST.get("token", "")
    pending = request.session.get("pending_ocr", {})
    payload = pending.get(token)
    if not payload or timezone.now().timestamp() - payload["at"] > 1800:
        return HttpResponseBadRequest("This extraction preview expired. Upload the image again.")
    campus = get_object_or_404(Campus, pk=request.POST.get("campus_id"))
    program = request.POST.get("program", "").strip()
    term = request.POST.get("academic_term", "").strip()
    section = request.POST.get("section", "").strip()
    if not (program and term and section) or len(program) > 120 or len(term) > 80 or len(section) > 80:
        return HttpResponseBadRequest("Campus, program, academic term, and section are required.")
    try:
        row_count = int(request.POST.get("row_count", "0"))
    except ValueError:
        return HttpResponseBadRequest("Invalid row count.")
    if row_count < 1 or row_count > MAX_TIMETABLE_ROWS:
        return HttpResponseBadRequest(f"Add between 1 and {MAX_TIMETABLE_ROWS} timetable rows.")
    rows = []
    errors = []
    for index in range(row_count):
        values = {name: request.POST.get(f"row_{index}_{name}", "") for name in (
            "course_code", "weekday", "start_time", "end_time", "room", "effective_date",
        )}
        row_form = TimetableRowForm(values)
        if row_form.is_valid():
            rows.append(row_form.cleaned_data)
        else:
            errors.append((index, row_form.errors))
    if errors:
        messages.error(request, "Fix the highlighted timetable fields and submit again.")
        return render(request, "directory/timetable_preview.html", {
            "rows": _preview_rows(request, row_count), "token": token, "campus": campus,
            "program": program, "academic_term": term, "section": section,
            "row_errors": dict(errors),
            "weekdays": WEEKDAYS,
        }, status=400)
    pending.pop(token, None)
    request.session["pending_ocr"] = pending
    result = save_confirmed_rows(
        user=request.user, campus=campus, program=program, academic_term=term,
        section=section, rows=rows, image_fingerprint=payload["fingerprint"],
    )
    if result["eligible"]:
        messages.success(request, f"Saved {result['saved']} class row(s) to your planner and submitted them for community agreement.")
    else:
        messages.success(request, f"Saved {result['saved']} class row(s) to your private planner. Shared campus verification is not configured for this campus.")
    if result["possible_duplicate"]:
        messages.warning(request, "This image fingerprint matches an earlier upload; it was flagged as a possible duplicate.")
    return redirect("today")


def _preview_rows(request, count):
    rows = []
    for index in range(count):
        rows.append({
            name: request.POST.get(f"row_{index}_{name}", "")
            for name in ("course_code", "weekday", "start_time", "end_time", "room", "effective_date")
        })
    return rows


def timetable_directory(request):
    campuses = Campus.objects.select_related("university").all()
    campus = campuses.filter(slug=request.GET.get("campus", "lpu-phagwara")).first() or campuses.first()
    groups = ScheduleGroup.objects.filter(campus=campus) if campus else ScheduleGroup.objects.none()
    requested_group = request.GET.get("group", "")
    selected_group = groups.filter(pk=requested_group).first() if requested_group.isdigit() else None
    selected_group = selected_group or groups.first()
    version = selected_group.active_version if selected_group else 1
    requested_version = request.GET.get("version")
    if selected_group and requested_version and requested_version.isdigit():
        if selected_group.versions.filter(number=int(requested_version)).exists():
            version = int(requested_version)
    classes = CommunityClass.objects.none()
    versions = []
    if selected_group:
        versions = selected_group.versions.all()
        classes = CommunityClass.objects.filter(
            group=selected_group, version=version,
        ).order_by("weekday", "start_time")
    return render(request, "directory/timetables.html", {
        "campuses": campuses, "campus": campus, "groups": groups,
        "selected_group": selected_group, "versions": versions,
        "selected_version": version, "classes": classes,
    })


def signup(request):
    if request.user.is_authenticated:
        return redirect("today")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("today")
    return render(request, "registration/signup.html", {"form": form})


@login_required
def suggest_place(request):
    form = DirectorySubmissionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        submission = form.save(commit=False)
        submission.reporter = request.user
        if submission.listing and submission.listing.campus_id != submission.campus_id:
            form.add_error("listing", "Choose a listing from the selected campus.")
        else:
            submission.save()
            messages.success(request, "Suggestion sent to campus moderators for review.")
            return redirect("explore")
    return render(request, "directory/suggest.html", {"form": form})


@login_required
@require_POST
def confirm_suggestion(request, pk):
    submission = get_object_or_404(DirectorySubmission, pk=pk, status=DirectorySubmission.Status.PENDING)
    membership = CampusMembership.objects.filter(
        user=request.user, campus=submission.campus, verified=True, demo_membership=False,
    ).first()
    if not membership:
        messages.error(request, "Only verified students from this campus can confirm a suggestion.")
        return redirect("explore")
    canonical = "|".join((
        str(submission.campus_id), str(submission.category_id),
        submission.field_name.strip().casefold(),
        " ".join(submission.field_value.split()).casefold(),
    ))
    confirmation_key = hashlib.sha256(canonical.encode()).hexdigest()
    try:
        with transaction.atomic():
            SubmissionConfirmation.objects.create(
                submission=submission, user=request.user, confirmation_key=confirmation_key,
            )
    except IntegrityError:
        messages.info(request, "Your confirmation was already recorded.")
    else:
        messages.success(request, "Your confirmation was added as evidence for the moderator.")
    return redirect("explore")


@login_required
def confirm_matching_suggestion(request):
    from .forms import SuggestionConfirmationForm

    form = SuggestionConfirmationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        membership = CampusMembership.objects.filter(
            user=request.user, campus=data["campus"], verified=True, demo_membership=False,
        ).first()
        if not membership:
            form.add_error(None, "Only verified students from this campus can add matching confirmations.")
        else:
            value = " ".join(data["field_value"].split())
            match = DirectorySubmission.objects.filter(
                campus=data["campus"], category=data["category"],
                field_name=data["field_name"], field_value__iexact=value,
                status=DirectorySubmission.Status.PENDING,
            ).order_by("created_at").first()
            if not match:
                messages.info(request, "No matching pending suggestion was found. You can send a new suggestion instead.")
                return redirect("suggest_place")
            canonical = "|".join((
                str(data["campus"].pk), str(data["category"].pk),
                data["field_name"].strip().casefold(), value.casefold(),
            ))
            key = hashlib.sha256(canonical.encode()).hexdigest()
            try:
                with transaction.atomic():
                    SubmissionConfirmation.objects.create(
                        submission=match, user=request.user, confirmation_key=key,
                    )
            except IntegrityError:
                messages.info(request, "Your confirmation for this proposed value was already recorded.")
            else:
                messages.success(request, "Your matching report was sent to campus moderators as review evidence.")
            return redirect("explore")
    return render(request, "directory/confirm_suggestion.html", {"form": form})
