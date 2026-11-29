import re
from datetime import datetime
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
import pytesseract

from .models import (
    CampusMembership, CommunityClass, CommunityClassRevision, PersonalClass,
    ReviewSettings, ScheduleGroup, ScheduleVersion, TimetableClaim,
    TimetableReport, normalize_course, normalize_room, occurrence_fingerprint,
    value_fingerprint,
)

DAYS = {day.lower(): day for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")}
MAX_TIMETABLE_ROWS = 60
TIME_PATTERN = r"(?:[01]?\d|2[0-3])[:.][0-5]\d(?:\s*[AP]M)?"
FIELD_SEPARATOR = r"(?:\s*\|\s*|\s+)"
ROW_PATTERN = re.compile(
    rf"(?P<course>[A-Z]{{2,6}}[- ]?\d{{2,4}}){FIELD_SEPARATOR}"
    rf"(?P<start>{TIME_PATTERN})\s*[-–]\s*(?P<end>{TIME_PATTERN})"
    rf"(?:{FIELD_SEPARATOR}(?P<room>[A-Z0-9][A-Z0-9 ./-]{{1,24}}))?",
    re.IGNORECASE,
)


class OCRUnavailable(Exception):
    pass


def extract_timetable(uploaded_image):
    """Run OCR directly from memory; the uploaded image is never written to disk."""
    import hashlib

    raw = uploaded_image.read()
    uploaded_image.seek(0)
    image_fingerprint = hashlib.sha256(raw).hexdigest()
    try:
        from io import BytesIO
        image = Image.open(BytesIO(raw))
        image.verify()
        image = Image.open(BytesIO(raw))
        if image.width * image.height > 30_000_000:
            raise ValueError("That image is too large to process. Resize it and upload again.")
        image = image.convert("RGB")
        image.thumbnail((2600, 2600))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("That image could not be read. Please upload a PNG or JPEG timetable.") from exc
    try:
        text = pytesseract.image_to_string(image)
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRUnavailable("Tesseract is not installed. Install it with `brew install tesseract`, then restart the server.") from exc

    current_day = ""
    effective_date = ""
    rows = []
    for line in text.splitlines():
        day_match = re.search(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", line, re.I)
        if day_match:
            current_day = DAYS[day_match.group(1).lower()]
        date_match = re.search(
            r"\b(?:effective(?:\s+date)?|valid\s+from|from)\s*[:\-]?\s*"
            r"(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})", line, re.I,
        )
        if date_match:
            effective_date = _normalize_date(date_match.group(1))
        match = ROW_PATTERN.search(line.upper())
        if not match:
            continue
        row_day = current_day
        prefix = line[:match.start()]
        day_in_prefix = re.search(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", prefix, re.I)
        if day_in_prefix:
            row_day = DAYS[day_in_prefix.group(1).lower()]
        if not row_day:
            continue
        rows.append({
            "course_code": normalize_course(match.group("course")),
            "weekday": row_day,
            "start_time": _to_24_hour(match.group("start")),
            "end_time": _to_24_hour(match.group("end")),
            "room": normalize_room(match.group("room") or ""),
            "effective_date": effective_date,
        })
    if not rows:
        rows = [{
            "course_code": "", "weekday": "Monday", "start_time": "",
            "end_time": "", "room": "", "effective_date": effective_date,
        }]
    if len(rows) > MAX_TIMETABLE_ROWS:
        raise ValueError(f"More than {MAX_TIMETABLE_ROWS} class rows were detected. Upload a smaller timetable image.")
    return rows, image_fingerprint, text


def _to_24_hour(value):
    cleaned = re.sub(r"\s+", "", value.upper()).replace(".", ":")
    for fmt in ("%H:%M", "%I:%M%p"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return ""


def _normalize_date(value):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def eligible_membership(user, campus):
    membership = CampusMembership.objects.select_related("campus__university").filter(
        user=user, campus=campus, verified=True, demo_membership=False,
    ).first()
    if not membership:
        return None
    university = membership.campus.university
    if not university.domain_verification_reliable or not university.primary_domain:
        return None
    email_domain = (user.email or "").rsplit("@", 1)[-1].lower()
    if email_domain != university.primary_domain.lower():
        return None
    return membership


@transaction.atomic
def save_confirmed_rows(*, user, campus, program, academic_term, section, rows, image_fingerprint):
    group, _ = ScheduleGroup.objects.get_or_create(
        campus=campus, program=program.strip(), academic_term=academic_term.strip(), section=section.strip()
    )
    version = group.active_version
    ScheduleVersion.objects.get_or_create(group=group, number=version)
    membership = eligible_membership(user, campus)
    saved = 0
    shared = 0
    duplicates = TimetableReport.objects.filter(image_fingerprint=image_fingerprint).exists()
    for row in rows:
        course = normalize_course(row["course_code"])
        weekday = row["weekday"].strip().title()
        start = row["start_time"]
        end = row["end_time"]
        room = normalize_room(row.get("room", ""))
        effective = row.get("effective_date") or None
        occurrence_key = occurrence_fingerprint(course, weekday, start, end)
        value_key = value_fingerprint(course, weekday, start, end, room, effective)
        PersonalClass.objects.update_or_create(
            user=user, group=group, occurrence_key=occurrence_key,
            defaults={
                "course_code": course, "weekday": weekday, "start_time": start,
                "end_time": end, "room": room, "effective_date": effective,
                "updated_at": timezone.now(),
            },
        )
        report = TimetableReport.objects.create(
            uploader=user, membership=membership, group=group, version=version,
            course_code=course, weekday=weekday, start_time=start, end_time=end,
            room=room, effective_date=effective, occurrence_key=occurrence_key,
            value_key=value_key, image_fingerprint=image_fingerprint,
            possible_duplicate=duplicates,
        )
        saved += 1
        if not membership:
            continue

        try:
            claim, created = TimetableClaim.objects.get_or_create(
                group=group, user=user, version=version, occurrence_key=occurrence_key,
                defaults={"report": report, "value_key": value_key},
            )
        except IntegrityError:
            claim = TimetableClaim.objects.get(
                group=group, user=user, version=version, occurrence_key=occurrence_key
            )
            created = False
        if not created:
            continue

        count = TimetableClaim.objects.filter(
            group=group, version=version, occurrence_key=occurrence_key, value_key=value_key,
        ).count()
        current = CommunityClass.objects.select_for_update().filter(
            group=group, version=version, occurrence_key=occurrence_key
        ).first()
        if current is None:
            if count >= ReviewSettings.get_solo().timetable_threshold:
                CommunityClass.objects.create(
                    group=group, version=version, course_code=course, weekday=weekday,
                    start_time=start, end_time=end, room=room, effective_date=effective,
                    occurrence_key=occurrence_key, value_key=value_key, confirmations=count,
                    last_confirmed_at=timezone.now(),
                )
                shared += 1
            continue
        if current.value_key == value_key:
            current.confirmations = count
            current.last_confirmed_at = timezone.now()
            current.save(update_fields=["confirmations", "last_confirmed_at"])
            shared += 1
            continue

        current.status = CommunityClass.Status.DISPUTED
        current.save(update_fields=["status"])
        competing_count = TimetableClaim.objects.filter(
            group=group, version=version, occurrence_key=occurrence_key, value_key=value_key,
        ).count()
        if competing_count >= ReviewSettings.get_solo().timetable_threshold:
            CommunityClassRevision.objects.create(
                community_class=current, course_code=current.course_code,
                weekday=current.weekday, start_time=current.start_time,
                end_time=current.end_time, room=current.room,
                effective_date=current.effective_date, value_key=current.value_key,
            )
            current.course_code = course
            current.weekday = weekday
            current.start_time = start
            current.end_time = end
            current.room = room
            current.effective_date = effective
            current.value_key = value_key
            current.confirmations = competing_count
            current.status = CommunityClass.Status.PUBLISHED
            current.last_confirmed_at = timezone.now()
            current.save()
            shared += 1
    return {"saved": saved, "shared": shared, "eligible": bool(membership), "possible_duplicate": duplicates}
