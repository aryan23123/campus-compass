import hashlib
import re
from django.conf import settings
from django.core.validators import MinValueValidator
from django.core.validators import URLValidator
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class University(models.Model):
    name = models.CharField(max_length=180, unique=True)
    slug = models.SlugField(unique=True)
    primary_domain = models.CharField(max_length=180, blank=True)
    domain_verification_reliable = models.BooleanField(default=False)
    profile_is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Campus(models.Model):
    university = models.ForeignKey(University, on_delete=models.CASCADE, related_name="campuses")
    name = models.CharField(max_length=180)
    slug = models.SlugField(unique=True)
    city = models.CharField(max_length=100)
    region = models.CharField(max_length=100, blank=True)
    is_directory_ready = models.BooleanField(default=False)

    class Meta:
        ordering = ["university__name", "name"]
        constraints = [models.UniqueConstraint(fields=["university", "name"], name="unique_campus_name")]

    def __str__(self):
        return f"{self.name} — {self.university.name}"


class CampusMembership(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="campus_memberships")
    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="memberships")
    verified = models.BooleanField(default=False)
    demo_membership = models.BooleanField(default=False)
    is_moderator = models.BooleanField(default=False)
    verification_method = models.CharField(max_length=80, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "campus"], name="unique_user_campus_membership")]

    @property
    def eligible_to_vote(self):
        return (
            self.verified
            and not self.demo_membership
            and self.campus.university.domain_verification_reliable
            and self.campus.university.primary_domain
        )


class DirectoryCategory(models.Model):
    label = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(unique=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "label"]
        verbose_name_plural = "directory categories"

    def __str__(self):
        return self.label


class DirectoryEntry(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PUBLISHED = "published", "Published"

    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="directory_entries")
    category = models.ForeignKey(DirectoryCategory, on_delete=models.PROTECT, related_name="entries")
    slug = models.SlugField()
    label = models.CharField(max_length=180)
    area = models.CharField(max_length=120, blank=True)
    details = models.TextField(blank=True)
    phone = models.CharField(max_length=80, blank=True)
    source_url = models.URLField(blank=True)
    last_reviewed_at = models.DateField(null=True, blank=True)
    verified_hours = models.CharField(max_length=100, blank=True)
    verification_label = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    phone_public_opt_in = models.BooleanField(default=False)
    phone_requires_opt_in = models.BooleanField(default=False)
    moderator_edited = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["category__sort_order", "label"]
        constraints = [models.UniqueConstraint(fields=["campus", "slug"], name="unique_campus_entry_slug")]

    def __str__(self):
        return f"{self.label} — {self.campus}"

    @property
    def published_phone(self):
        if self.phone and (not self.phone_requires_opt_in or self.phone_public_opt_in):
            return self.phone
        return ""

    @property
    def phone_numbers(self):
        return [dial for _, dial in self.phone_links]

    @property
    def phone_links(self):
        if not self.published_phone:
            return []
        links = []
        for part in re.split(r"\s+(?:and|or)\s+|,\s*", self.published_phone):
            display = part.strip()
            dial = re.sub(r"[^\d+]", "", display)
            if re.fullmatch(r"\+?\d{3,20}", dial):
                links.append((display, dial))
        return links


class DirectorySubmission(models.Model):
    class Kind(models.TextChoices):
        NEW = "new", "Suggest a place"
        EDIT = "edit", "Propose an edit"
        FLAG = "flag", "Flag as outdated"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        EVIDENCE = "evidence", "Evidence requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="submissions")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="directory_submissions")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    listing = models.ForeignKey(DirectoryEntry, null=True, blank=True, on_delete=models.SET_NULL, related_name="submissions")
    category = models.ForeignKey(DirectoryCategory, on_delete=models.PROTECT)
    area = models.CharField(max_length=120, blank=True)
    field_name = models.CharField(max_length=40)
    field_value = models.TextField()
    evidence_url = models.URLField(blank=True)
    reviewer_note = models.TextField(blank=True)
    public_phone_opt_in = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_directory_submissions")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_change = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at"]

    @property
    def confirmations_count(self):
        return self.confirmations.count()

    def __str__(self):
        return f"{self.get_kind_display()}: {self.field_name} — {self.campus}"

    def can_be_approved(self):
        official_categories = {"emergency", "healthcare", "campus-services", "student-support"}
        if self.category.slug in official_categories and not self.evidence_url:
            return False
        if self.field_name == "phone" and self.category.slug not in official_categories and not self.public_phone_opt_in:
            return False
        if self.field_name == "source_url":
            try:
                URLValidator(schemes=["http", "https"])(self.field_value)
            except ValidationError:
                return False
        return self.field_name in {"label", "area", "details", "phone", "verified_hours", "source_url"}


class SubmissionConfirmation(models.Model):
    submission = models.ForeignKey(DirectorySubmission, on_delete=models.CASCADE, related_name="confirmations")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="directory_confirmations")
    confirmation_key = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["submission", "user"], name="one_confirmation_per_reporter"),
            models.UniqueConstraint(fields=["user", "confirmation_key"], name="one_confirmation_per_value"),
        ]


class ReviewSettings(models.Model):
    local_listing_threshold = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1)])
    timetable_threshold = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1)])
    singleton = models.PositiveSmallIntegerField(default=1, unique=True, editable=False)

    def save(self, *args, **kwargs):
        self.singleton = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(singleton=1)[0]


class ScheduleGroup(models.Model):
    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="schedule_groups")
    program = models.CharField(max_length=120)
    academic_term = models.CharField(max_length=80)
    section = models.CharField(max_length=80)
    active_version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campus", "program", "academic_term", "section"], name="unique_schedule_group")]
        ordering = ["campus__name", "program", "academic_term", "section"]

    def __str__(self):
        return f"{self.campus} · {self.program} · {self.academic_term} · {self.section}"


class ScheduleVersion(models.Model):
    group = models.ForeignKey(ScheduleGroup, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField(default=1)
    effective_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["group", "number"], name="unique_schedule_version")]
        ordering = ["-number"]


def normalize_course(value):
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def normalize_room(value):
    return re.sub(r"\s+", " ", (value or "").strip().upper())


def normalize_time(value):
    value = str(value or "").strip().upper().replace(".", ":")
    for fmt in ("%H:%M:%S", "%I:%M:%S%p", "%I:%M:%S %p", "%H:%M", "%I:%M%p", "%I:%M %p", "%H%M"):
        try:
            return timezone.datetime.strptime(value, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return value


def occurrence_fingerprint(course, weekday, start, end):
    canonical = "|".join((normalize_course(course), (weekday or "").strip().casefold(), normalize_time(start), normalize_time(end)))
    return hashlib.sha256(canonical.encode()).hexdigest()


def value_fingerprint(course, weekday, start, end, room, effective_date=""):
    canonical = "|".join((normalize_course(course), (weekday or "").strip().casefold(), normalize_time(start), normalize_time(end), normalize_room(room), str(effective_date or "")))
    return hashlib.sha256(canonical.encode()).hexdigest()


class PersonalClass(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="personal_classes")
    group = models.ForeignKey(ScheduleGroup, on_delete=models.CASCADE, related_name="personal_classes")
    course_code = models.CharField(max_length=40)
    weekday = models.CharField(max_length=12)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=80, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    occurrence_key = models.CharField(max_length=64)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["weekday", "start_time"]
        constraints = [models.UniqueConstraint(fields=["user", "group", "occurrence_key"], name="unique_personal_occurrence")]


class TimetableReport(models.Model):
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="timetable_reports")
    membership = models.ForeignKey(CampusMembership, null=True, blank=True, on_delete=models.SET_NULL)
    group = models.ForeignKey(ScheduleGroup, on_delete=models.CASCADE, related_name="reports")
    version = models.PositiveIntegerField(default=1)
    course_code = models.CharField(max_length=40)
    weekday = models.CharField(max_length=12)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=80, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    occurrence_key = models.CharField(max_length=64)
    value_key = models.CharField(max_length=64)
    image_fingerprint = models.CharField(max_length=64, blank=True)
    possible_duplicate = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]


class TimetableClaim(models.Model):
    report = models.ForeignKey(TimetableReport, on_delete=models.CASCADE, related_name="claims")
    group = models.ForeignKey(ScheduleGroup, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    version = models.PositiveIntegerField()
    occurrence_key = models.CharField(max_length=64)
    value_key = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["group", "user", "version", "occurrence_key"], name="one_timetable_vote_per_occurrence")]


class CommunityClass(models.Model):
    class Status(models.TextChoices):
        PUBLISHED = "published", "Published"
        DISPUTED = "disputed", "Disputed"

    group = models.ForeignKey(ScheduleGroup, on_delete=models.CASCADE, related_name="community_classes")
    version = models.PositiveIntegerField(default=1)
    course_code = models.CharField(max_length=40)
    weekday = models.CharField(max_length=12)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=80, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    occurrence_key = models.CharField(max_length=64)
    value_key = models.CharField(max_length=64)
    confirmations = models.PositiveSmallIntegerField(default=0)
    last_confirmed_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PUBLISHED)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["group", "version", "occurrence_key"], name="one_public_class_per_occurrence")]
        ordering = ["weekday", "start_time"]


class CommunityClassRevision(models.Model):
    community_class = models.ForeignKey(CommunityClass, on_delete=models.CASCADE, related_name="history")
    course_code = models.CharField(max_length=40)
    weekday = models.CharField(max_length=12)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=80, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    value_key = models.CharField(max_length=64)
    changed_at = models.DateTimeField(default=timezone.now)
