from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import Campus, DirectoryCategory, DirectorySubmission, ScheduleGroup


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in ("username", "password1", "password2"):
            self.fields[field_name].help_text = ""


class DirectorySubmissionForm(forms.ModelForm):
    class Meta:
        model = DirectorySubmission
        fields = (
            "campus", "kind", "listing", "category", "area", "field_name",
            "field_value", "evidence_url", "reviewer_note", "public_phone_opt_in",
        )
        widgets = {
            "field_value": forms.Textarea(attrs={"rows": 3}),
            "reviewer_note": forms.Textarea(attrs={"rows": 3, "placeholder": "Private note for moderators only"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["listing"].required = False
        self.fields["listing"].queryset = self.fields["listing"].queryset.filter(
            status="published"
        ).select_related("campus")
        self.fields["campus"].queryset = Campus.objects.select_related("university").all()
        self.fields["category"].queryset = DirectoryCategory.objects.all()
        self.fields["evidence_url"].required = False
        self.fields["reviewer_note"].required = False

    def clean(self):
        cleaned = super().clean()
        listing, category, campus = cleaned.get("listing"), cleaned.get("category"), cleaned.get("campus")
        if listing and campus and listing.campus_id != campus.pk:
            self.add_error("listing", "Choose a listing from the selected campus.")
        if listing and category and listing.category_id != category.pk:
            self.add_error("category", "A listing edit must keep the listing's current category.")
        return cleaned


class SuggestionConfirmationForm(forms.Form):
    campus = forms.ModelChoiceField(queryset=Campus.objects.none())
    category = forms.ModelChoiceField(queryset=DirectoryCategory.objects.all())
    field_name = forms.ChoiceField(choices=[
        ("label", "Place name"), ("area", "Area"), ("details", "Details"),
        ("phone", "Phone number"), ("verified_hours", "Hours"),
        ("source_url", "Source URL"),
    ])
    field_value = forms.CharField(max_length=1800, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.select_related("university").all()


class TimetableUploadForm(forms.Form):
    screenshot = forms.ImageField()
    campus = forms.ModelChoiceField(queryset=Campus.objects.none())
    program = forms.CharField(max_length=120, initial="B.Tech CSE")
    academic_term = forms.CharField(max_length=80, initial="2026-27 Semester 1")
    section = forms.CharField(max_length=80)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.select_related("university").all()

    def clean_screenshot(self):
        image = self.cleaned_data["screenshot"]
        if image.size > 8 * 1024 * 1024:
            raise forms.ValidationError("Choose an image smaller than 8 MB.")
        return image


class ScheduleGroupForm(forms.Form):
    campus = forms.ModelChoiceField(queryset=Campus.objects.none())
    program = forms.CharField(max_length=120)
    academic_term = forms.CharField(max_length=80)
    section = forms.CharField(max_length=80)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.select_related("university").all()


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class TimetableRowForm(forms.Form):
    course_code = forms.CharField(max_length=40)
    weekday = forms.ChoiceField(choices=[(day, day) for day in WEEKDAYS])
    start_time = forms.TimeField(input_formats=["%H:%M", "%I:%M %p"])
    end_time = forms.TimeField(input_formats=["%H:%M", "%I:%M %p"])
    room = forms.CharField(max_length=80, required=False)
    effective_date = forms.DateField(required=False, input_formats=["%Y-%m-%d"])

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_time"), cleaned.get("end_time")
        if start and end and end <= start:
            self.add_error("end_time", "End time must be after start time.")
        if cleaned.get("course_code") and not cleaned["course_code"].strip():
            self.add_error("course_code", "Enter a course code.")
        return cleaned
