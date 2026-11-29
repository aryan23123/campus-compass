from django.contrib import admin, messages
from django.utils import timezone
from .models import (
    Campus, CampusMembership, CommunityClass, CommunityClassRevision, DirectoryCategory,
    DirectoryEntry, DirectorySubmission, ReviewSettings, ScheduleGroup, ScheduleVersion,
    SubmissionConfirmation, TimetableClaim, TimetableReport, University,
)


@admin.register(DirectorySubmission)
class DirectorySubmissionAdmin(admin.ModelAdmin):
    list_display = ("kind", "campus", "category", "field_name", "status", "matching_confirmations", "created_at")
    list_filter = ("status", "kind", "campus", "category")
    search_fields = ("field_value", "reporter__username", "area", "listing__label")
    readonly_fields = tuple(field.name for field in DirectorySubmission._meta.fields)
    actions = ("approve_selected", "reject_selected", "request_evidence_selected")

    @admin.display(description="Matching confirmations (review guide)")
    def matching_confirmations(self, obj):
        return f"{obj.confirmations_count} / {ReviewSettings.get_solo().local_listing_threshold}"

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("campus", "category", "reporter", "listing")
        if request.user.is_superuser:
            return qs
        campus_ids = CampusMembership.objects.filter(
            user=request.user, is_moderator=True
        ).values_list("campus_id", flat=True)
        return qs.filter(campus_id__in=campus_ids)

    def has_module_permission(self, request):
        return request.user.is_superuser or CampusMembership.objects.filter(
            user=request.user, is_moderator=True
        ).exists()

    def has_view_permission(self, request, obj=None):
        if not request.user.is_staff:
            return False
        if request.user.is_superuser:
            return True
        if obj is None:
            return CampusMembership.objects.filter(user=request.user, is_moderator=True).exists()
        return CampusMembership.objects.filter(user=request.user, campus=obj.campus, is_moderator=True).exists()

    def has_change_permission(self, request, obj=None):
        if not request.user.is_staff:
            return False
        if request.user.is_superuser:
            return True
        if obj is None:
            return CampusMembership.objects.filter(user=request.user, is_moderator=True).exists()
        return CampusMembership.objects.filter(user=request.user, campus=obj.campus, is_moderator=True).exists()

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Approve selected suggestions")
    def approve_selected(self, request, queryset):
        approved = 0
        needs_evidence = 0
        for submission in queryset:
            if submission.status not in (DirectorySubmission.Status.PENDING, DirectorySubmission.Status.EVIDENCE):
                continue
            if not submission.can_be_approved() or (
                submission.kind == DirectorySubmission.Kind.NEW
                and submission.field_name != "label"
            ):
                submission.status = DirectorySubmission.Status.EVIDENCE
                submission.review_change = "Approval blocked: official evidence, provider opt-in, or a supported field is required."
                submission.reviewer = request.user
                submission.reviewed_at = timezone.now()
                submission.save(update_fields=["status", "review_change", "reviewer", "reviewed_at"])
                needs_evidence += 1
                continue
            entry = submission.listing
            if submission.kind == DirectorySubmission.Kind.NEW:
                entry = DirectoryEntry.objects.create(
                    campus=submission.campus, category=submission.category,
                    slug=f"community-{submission.pk}", label=submission.field_value[:180],
                    area=submission.area, status=DirectoryEntry.Status.PUBLISHED,
                    phone_public_opt_in=submission.public_phone_opt_in,
                    phone_requires_opt_in=submission.category.slug not in {
                        "emergency", "healthcare", "campus-services", "student-support",
                    },
                )
            elif entry is None:
                submission.status = DirectorySubmission.Status.EVIDENCE
                submission.review_change = "Approval blocked: the original listing no longer exists."
                submission.reviewer = request.user
                submission.reviewed_at = timezone.now()
                submission.save(update_fields=["status", "review_change", "reviewer", "reviewed_at"])
                needs_evidence += 1
                continue
            if submission.kind == DirectorySubmission.Kind.FLAG:
                entry.status = DirectoryEntry.Status.PENDING
                entry.last_reviewed_at = timezone.localdate()
                entry.moderator_edited = True
                entry.save(update_fields=["status", "last_reviewed_at", "moderator_edited"])
            else:
                setattr(entry, submission.field_name, submission.field_value)
                if submission.field_name == "phone":
                    entry.phone_public_opt_in = submission.public_phone_opt_in
                    entry.phone_requires_opt_in = submission.category.slug not in {
                        "emergency", "healthcare", "campus-services", "student-support",
                    }
                entry.area = submission.area or entry.area
                entry.status = DirectoryEntry.Status.PUBLISHED
                entry.last_reviewed_at = timezone.localdate()
                entry.source_url = submission.evidence_url or entry.source_url
                entry.verification_label = "Official source" if submission.evidence_url else "Student-confirmed"
                entry.moderator_edited = True
                entry.save()
            submission.status = DirectorySubmission.Status.APPROVED
            submission.reviewer = request.user
            submission.reviewed_at = timezone.now()
            submission.review_change = (
                f"Confirmed outdated and held {entry.label} for follow-up."
                if submission.kind == DirectorySubmission.Kind.FLAG
                else f"Approved {submission.field_name} on {entry.label}."
            )
            submission.save(update_fields=["status", "reviewer", "reviewed_at", "review_change"])
            approved += 1
        if approved:
            self.message_user(request, f"Approved {approved} suggestion(s).", messages.SUCCESS)
        if needs_evidence:
            self.message_user(request, f"{needs_evidence} suggestion(s) need evidence or a supported field before approval.", messages.WARNING)

    @admin.action(description="Reject selected suggestions")
    def reject_selected(self, request, queryset):
        count = queryset.update(
            status=DirectorySubmission.Status.REJECTED,
            reviewer=request.user, reviewed_at=timezone.now(), review_change="Rejected by campus moderator.",
        )
        self.message_user(request, f"Rejected {count} suggestion(s).", messages.INFO)

    @admin.action(description="Request more evidence")
    def request_evidence_selected(self, request, queryset):
        count = queryset.update(
            status=DirectorySubmission.Status.EVIDENCE,
            reviewer=request.user, reviewed_at=timezone.now(),
            review_change="Please add a public evidence URL or reviewer context.",
        )
        self.message_user(request, f"Requested evidence for {count} suggestion(s).", messages.INFO)


@admin.register(DirectoryEntry)
class DirectoryEntryAdmin(admin.ModelAdmin):
    list_display = ("label", "campus", "category", "status", "last_reviewed_at", "moderator_edited")
    list_filter = ("status", "campus", "category")
    search_fields = ("label", "details", "area")
    prepopulated_fields = {"slug": ("label",)}
    fieldsets = (
        (None, {"fields": ("campus", "category", "slug", "label", "area", "details", "phone", "phone_public_opt_in", "phone_requires_opt_in")}),
        ("Source and review", {"fields": ("source_url", "last_reviewed_at", "verified_hours", "verification_label", "status", "moderator_edited")}),
    )


@admin.register(CampusMembership)
class CampusMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "campus", "verified", "demo_membership", "is_moderator", "verification_method")
    list_filter = ("campus", "verified", "demo_membership", "is_moderator")
    search_fields = ("user__username", "user__email")


admin.site.register((University, Campus, DirectoryCategory, ReviewSettings, ScheduleGroup, ScheduleVersion))
admin.site.register((SubmissionConfirmation, TimetableReport, TimetableClaim, CommunityClass, CommunityClassRevision))
admin.site.site_header = "Campus Compass · Moderation"
admin.site.site_title = "Campus Compass Admin"
