import hashlib
import shutil
from datetime import date, time
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase
from django.utils.formats import date_format
from PIL import Image

from .admin import DirectorySubmissionAdmin
from .models import (
    Campus, CampusMembership, CommunityClass, DirectoryCategory, DirectoryEntry,
    DirectorySubmission, PersonalClass, ScheduleGroup, SubmissionConfirmation,
    TimetableClaim, TimetableReport, University,
)
from .timetable import extract_timetable, save_confirmed_rows


class CampusDirectoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_campus", verbosity=0)

    def setUp(self):
        self.lpu = Campus.objects.get(slug="lpu-phagwara")
        self.cu = Campus.objects.get(slug="cu-gharuan")
        self.food = DirectoryCategory.objects.get(slug="food")
        self.healthcare = DirectoryCategory.objects.get(slug="healthcare")

    def test_health_endpoint_checks_database_and_returns_json(self):
        response = self.client.get("/healthz/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_auth_pages_keep_branding_registration_and_login_working(self):
        login_page = self.client.get("/accounts/login/")
        self.assertContains(login_page, "Campus Compass")
        self.assertContains(login_page, "data-password-toggle")
        self.assertContains(login_page, "Create an account")

        signup_page = self.client.get("/accounts/signup/")
        self.assertContains(signup_page, "Campus Compass")
        self.assertContains(signup_page, "data-password-toggle")
        self.assertContains(signup_page, "Already have an account?")
        for help_text in (
            "Your password can’t be too similar",
            "Your password must contain at least 8 characters.",
            "Your password can’t be a commonly used password.",
            "Your password can’t be entirely numeric.",
            "Required. 150 characters or fewer.",
            "Enter the same password as before, for verification.",
        ):
            self.assertNotContains(signup_page, help_text)

        invalid_signup = self.client.post("/accounts/signup/", {
            "username": "invalid-student",
            "email": "invalid-student@example.test",
            "password1": "short",
            "password2": "short",
        })
        self.assertEqual(invalid_signup.status_code, 200)
        self.assertContains(invalid_signup, "This password is too short.")
        self.assertNotContains(invalid_signup, "id_password1_helptext")

        credentials = {
            "username": "compass-student",
            "email": "compass-student@example.test",
            "password1": "M8!vR4#qZ2@xP6",
            "password2": "M8!vR4#qZ2@xP6",
        }
        signup_response = self.client.post("/accounts/signup/", credentials)
        self.assertRedirects(signup_response, "/today/", fetch_redirect_response=False)
        self.assertTrue(User.objects.filter(username=credentials["username"]).exists())
        self.assertEqual(self.client.get("/today/").status_code, 200)

        logout_response = self.client.post("/accounts/logout/")
        self.assertRedirects(logout_response, "/", fetch_redirect_response=False)
        login_response = self.client.post("/accounts/login/", {
            "username": credentials["username"],
            "password": credentials["password1"],
        })
        self.assertRedirects(login_response, "/today/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/today/").status_code, 200)

    def test_seed_is_repeatable_and_preserves_moderator_edits(self):
        self.assertEqual(University.objects.count(), 10)
        emergency = DirectoryEntry.objects.get(slug="national-emergency-112")
        emergency.label = "Moderator's corrected emergency label"
        emergency.phone = "112"
        emergency.moderator_edited = True
        emergency.save()
        call_command("seed_campus", verbosity=0)
        emergency.refresh_from_db()
        self.assertEqual(emergency.label, "Moderator's corrected emergency label")
        self.assertTrue(emergency.moderator_edited)
        self.assertEqual(DirectoryEntry.objects.filter(campus=self.lpu).count(), 9)

    def test_directory_filters_by_campus_and_never_renders_pending_values(self):
        public = DirectoryEntry.objects.create(
            campus=self.cu, category=self.food, slug="cu-cafe", label="CU Campus Cafe",
            status=DirectoryEntry.Status.PUBLISHED,
        )
        DirectoryEntry.objects.create(
            campus=self.lpu, category=self.food, slug="secret-pending",
            label="Secret pending contact 555-0101", phone="555-0101",
            status=DirectoryEntry.Status.PENDING,
        )
        lpu_page = self.client.get("/")
        self.assertContains(lpu_page, "National emergency response")
        self.assertNotContains(lpu_page, "CU Campus Cafe")
        self.assertNotContains(lpu_page, "Secret pending contact")
        cu_page = self.client.get("/", {"campus": self.cu.slug})
        self.assertContains(cu_page, "CU Campus Cafe")
        self.assertNotContains(cu_page, "National emergency response")
        self.assertNotContains(cu_page, "Secret pending contact")
        self.assertEqual(public.status, DirectoryEntry.Status.PUBLISHED)

    def test_help_has_immediate_official_contacts_without_relying_on_javascript(self):
        response = self.client.get("/help/")
        self.assertContains(response, "Call 112")
        self.assertContains(response, "Call Health Centre")
        self.assertContains(response, "01824-444066")
        self.assertContains(response, "National Anti-Ragging Helpline")
        self.assertContains(response, "https://ugc.gov.in/")

    def test_private_provider_phone_is_hidden_until_explicit_opt_in(self):
        housing = DirectoryCategory.objects.get(slug="off-campus-housing")
        entry = DirectoryEntry.objects.create(
            campus=self.lpu, category=housing, slug="private-landlord",
            label="Private room", phone="9876543210", phone_requires_opt_in=True,
            status=DirectoryEntry.Status.PUBLISHED,
        )
        self.assertEqual(entry.published_phone, "")
        entry.phone_public_opt_in = True
        entry.save()
        self.assertEqual(entry.published_phone, "9876543210")

    def test_confirmation_is_unique_per_student_and_matching_field_value(self):
        reporter = User.objects.create_user("reporter", password="test-pass-12345")
        suggestion = DirectorySubmission.objects.create(
            campus=self.lpu, reporter=reporter, kind=DirectorySubmission.Kind.EDIT,
            listing=DirectoryEntry.objects.get(slug="lpu-health-centre-helpline"),
            category=self.healthcare, area="Health Centre", field_name="phone",
            field_value="01824-501227", evidence_url="https://www.lpu.in/student-services/healthcare.php/",
        )
        student = User.objects.create_user(
            "verified", password="test-pass-12345", email="verified@example.test"
        )
        CampusMembership.objects.create(user=student, campus=self.lpu, verified=True)
        self.client.force_login(student)
        payload = {
            "campus": self.lpu.pk, "category": self.healthcare.pk,
            "field_name": "phone", "field_value": "01824-501227",
        }
        first = self.client.post("/confirm-suggestion/", payload)
        second = self.client.post("/confirm-suggestion/", payload)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(suggestion.confirmations.count(), 1)
        self.assertEqual(SubmissionConfirmation.objects.count(), 1)
        self.assertEqual(suggestion.status, DirectorySubmission.Status.PENDING)

    def test_three_matching_directory_reports_remain_reviewer_evidence(self):
        reporter = User.objects.create_user("place-reporter", password="test-pass-12345")
        suggestion = DirectorySubmission.objects.create(
            campus=self.lpu, reporter=reporter, kind=DirectorySubmission.Kind.NEW,
            category=self.food, area="Student Centre", field_name="label",
            field_value="Maple courtyard cafe",
        )
        for index in range(3):
            user = User.objects.create_user(f"confirm-{index}", password="test-pass-12345")
            CampusMembership.objects.create(user=user, campus=self.lpu, verified=True)
            self.client.force_login(user)
            self.client.post("/confirm-suggestion/", {
                "campus": self.lpu.pk, "category": self.food.pk,
                "field_name": "label", "field_value": "Maple courtyard cafe",
            })
        self.assertEqual(suggestion.confirmations.count(), 3)
        self.assertEqual(suggestion.status, DirectorySubmission.Status.PENDING)
        self.assertFalse(DirectoryEntry.objects.filter(label="Maple courtyard cafe").exists())

    def test_unauthorized_user_cannot_access_review_queue_or_publish_contact(self):
        pending = DirectoryEntry.objects.create(
            campus=self.lpu, category=self.food, slug="private-pending",
            label="Pending only", phone="555-0199", status=DirectoryEntry.Status.PENDING,
        )
        user = User.objects.create_user("ordinary", password="test-pass-12345")
        self.client.force_login(user)
        response = self.client.get("/admin/directory/directorysubmission/")
        self.assertEqual(response.status_code, 302)
        pending.refresh_from_db()
        self.assertEqual(pending.status, DirectoryEntry.Status.PENDING)

    def test_approval_requires_official_evidence_and_updates_source_review_date(self):
        superuser = User.objects.create_superuser("moderator", "mod@example.test", "test-pass-12345")
        entry = DirectoryEntry.objects.get(slug="lpu-health-centre-helpline")
        submission = DirectorySubmission.objects.create(
            campus=self.lpu, reporter=superuser, kind=DirectorySubmission.Kind.EDIT,
            listing=entry, category=self.healthcare, field_name="phone",
            field_value="01824-500000", evidence_url="",
        )
        request = RequestFactory().post("/admin/directory/directorysubmission/")
        request.user = superuser
        request.session = self.client.session
        request._messages = FallbackStorage(request)
        model_admin = DirectorySubmissionAdmin(DirectorySubmission, admin.site)
        model_admin.approve_selected(request, DirectorySubmission.objects.filter(pk=submission.pk))
        submission.refresh_from_db()
        entry.refresh_from_db()
        self.assertEqual(submission.status, DirectorySubmission.Status.EVIDENCE)
        self.assertEqual(entry.phone, "01824-501227")

        submission.evidence_url = "https://www.lpu.in/student-services/healthcare.php/"
        submission.save(update_fields=["evidence_url"])
        model_admin.approve_selected(request, DirectorySubmission.objects.filter(pk=submission.pk))
        entry.refresh_from_db()
        self.assertEqual(entry.phone, "01824-500000")
        self.assertEqual(entry.source_url, submission.evidence_url)
        self.assertIsNotNone(entry.last_reviewed_at)
        public_page = self.client.get("/")
        self.assertContains(public_page, "01824-500000")
        self.assertContains(public_page, submission.evidence_url)
        self.assertContains(public_page, date_format(entry.last_reviewed_at, "M j, Y"))


class TimetableAgreementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_campus", verbosity=0)
        cls.campus = Campus.objects.get(slug="lpu-phagwara")
        cls.university = cls.campus.university
        cls.university.primary_domain = "students.example.edu"
        cls.university.domain_verification_reliable = True
        cls.university.save(update_fields=["primary_domain", "domain_verification_reliable"])

    def student(self, index, *, verified=True):
        user = User.objects.create_user(
            f"student-{index}", password="test-pass-12345",
            email=f"student{index}@students.example.edu",
        )
        if verified:
            CampusMembership.objects.create(
                user=user, campus=self.campus, verified=True,
                verification_method="test-only university domain",
            )
        return user

    @staticmethod
    def row(room="AB2 201", course="CSE101", weekday="Monday", start=time(9), end=time(10), effective=date(2026, 7, 1)):
        return {
            "course_code": course, "weekday": weekday,
            "start_time": start, "end_time": end, "room": room,
            "effective_date": effective,
        }

    def submit(self, user, rows=None, image_number=1, section="CSE-1"):
        return save_confirmed_rows(
            user=user, campus=self.campus, program="B.Tech CSE",
            academic_term="2026-27 Semester 1", section=section,
            rows=rows or [self.row()],
            image_fingerprint=f"{image_number:064x}",
        )

    def test_distinct_crops_and_normalized_rows_reach_three_vote_threshold(self):
        users = [self.student(i) for i in range(3)]
        self.submit(users[0], image_number=10)
        self.submit(users[1], [self.row(room="ab2   201", course="CSE-101", weekday="monday")], image_number=11)
        self.submit(users[2], [self.row(room=" AB2 201 ", course="cse 101", weekday="MONDAY")], image_number=12)
        published = CommunityClass.objects.get()
        self.assertEqual(published.confirmations, 3)
        self.assertEqual(published.course_code, "CSE101")
        self.assertEqual(published.room, "AB2 201")
        self.assertEqual(published.status, CommunityClass.Status.PUBLISHED)
        self.assertEqual(TimetableReport.objects.values("image_fingerprint").distinct().count(), 3)

    def test_repeated_upload_counts_once_and_fingerprint_is_flagged(self):
        user = self.student(1)
        self.submit(user, image_number=20)
        self.submit(user, image_number=20)
        self.assertEqual(TimetableClaim.objects.count(), 1)
        self.assertEqual(PersonalClass.objects.filter(user=user).count(), 1)
        self.assertEqual(TimetableReport.objects.filter(possible_duplicate=True).count(), 1)
        self.assertFalse(CommunityClass.objects.exists())

    def test_sections_are_isolated_and_unverified_students_keep_private_planner(self):
        users = [self.student(i) for i in range(4)]
        self.submit(users[0], image_number=31, section="CSE-A")
        self.submit(users[1], image_number=32, section="CSE-A")
        self.submit(users[2], image_number=33, section="CSE-B")
        self.assertFalse(CommunityClass.objects.exists())
        self.submit(users[3], image_number=34, section="CSE-A")
        public = CommunityClass.objects.get()
        self.assertEqual(public.group.section, "CSE-A")
        private_user = self.student(9, verified=False)
        result = self.submit(private_user, image_number=39, section="PRIVATE")
        self.assertFalse(result["eligible"])
        self.assertTrue(PersonalClass.objects.filter(user=private_user).exists())
        self.assertFalse(TimetableClaim.objects.filter(user=private_user).exists())

    def test_conflict_keeps_last_confirmed_row_until_replacement_threshold_then_preserves_history(self):
        users = [self.student(i) for i in range(6)]
        for index in range(3):
            self.submit(users[index], image_number=50 + index)
        published = CommunityClass.objects.get()
        for index in range(3, 5):
            self.submit(users[index], [self.row(room="AB2 305")], image_number=50 + index)
        published.refresh_from_db()
        self.assertEqual(published.status, CommunityClass.Status.DISPUTED)
        self.assertEqual(published.room, "AB2 201")
        self.assertTrue(self.client.get(
            "/timetables/", {"campus": self.campus.slug, "group": published.group_id}
        ).content.decode().find("AB2 201") >= 0)
        self.submit(users[5], [self.row(room="AB2 305")], image_number=55)
        published.refresh_from_db()
        self.assertEqual(published.status, CommunityClass.Status.PUBLISHED)
        self.assertEqual(published.room, "AB2 305")
        self.assertEqual(published.history.count(), 1)
        self.assertEqual(published.history.first().room, "AB2 201")

    def test_new_schedule_version_keeps_previous_published_version(self):
        users = [self.student(i) for i in range(3)]
        for index, user in enumerate(users):
            self.submit(user, image_number=60 + index)
        group = ScheduleGroup.objects.get()
        group.active_version = 2
        group.save(update_fields=["active_version"])
        for index, user in enumerate(users):
            self.submit(
                user, rows=[self.row(start=time(11), end=time(12), room="AB2 305")],
                image_number=70 + index,
            )
        self.assertEqual(CommunityClass.objects.filter(group=group).count(), 2)
        self.assertEqual(CommunityClass.objects.get(group=group, version=1).room, "AB2 201")
        self.assertEqual(CommunityClass.objects.get(group=group, version=2).room, "AB2 305")

    def test_upload_preview_saves_confirmed_rows_without_storing_screenshot(self):
        user = User.objects.create_user("private-planner", password="test-pass-12345")
        self.client.force_login(user)
        image_buffer = BytesIO()
        Image.new("RGB", (20, 20), "white").save(image_buffer, format="PNG")
        image = SimpleUploadedFile("fictional.png", image_buffer.getvalue(), content_type="image/png")
        with patch("directory.views.extract_timetable") as extract:
            extract.return_value = ([{
                "course_code": "CSE101", "weekday": "Monday",
                "start_time": "09:00", "end_time": "10:00",
                "room": "AB2-201", "effective_date": "2026-07-01",
            }], hashlib.sha256(b"preview-only").hexdigest(), "CSE101 Monday 09:00 AM - 10:00 AM AB2-201")
            preview = self.client.post("/timetable/upload/", {
                "stage": "extract", "screenshot": image, "campus": self.campus.pk,
                "program": "B.Tech CSE", "academic_term": "2026-27 Semester 1",
                "section": "CSE-1",
            })
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "REVIEW BEFORE SAVING")
        token = preview.context["token"]
        response = self.client.post("/timetable/upload/", {
            "stage": "confirm", "token": token, "campus_id": self.campus.pk,
            "program": "B.Tech CSE", "academic_term": "2026-27 Semester 1",
            "section": "CSE-1", "row_count": "1",
            "row_0_course_code": "CSE101", "row_0_weekday": "Monday",
            "row_0_start_time": "09:00", "row_0_end_time": "10:00",
            "row_0_room": "AB2-201", "row_0_effective_date": "2026-07-01",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PersonalClass.objects.filter(user=user).count(), 1)
        self.assertFalse(TimetableClaim.objects.exists())

    def test_local_ocr_reads_synthetic_screenshot_rows(self):
        if not shutil.which("tesseract"):
            self.skipTest("Tesseract is optional in CI; install it with `brew install tesseract`.")
        image_path = Path(__file__).resolve().parent.parent / "fixtures" / "demo_lpu_cse_timetable_crop.png"
        image = SimpleUploadedFile(
            image_path.name, image_path.read_bytes(), content_type="image/png",
        )
        rows, fingerprint, _ = extract_timetable(image)
        monday = next(row for row in rows if row["weekday"] == "Monday")
        self.assertEqual(monday["course_code"], "CSE101")
        self.assertEqual(monday["start_time"], "09:00")
        self.assertEqual(monday["end_time"], "10:00")
        self.assertEqual(monday["room"], "AB2-201")
        self.assertEqual(len(fingerprint), 64)
