from django.contrib import admin
from django.urls import include, path
from directory import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("healthz/", views.health_check, name="health_check"),
    path("", views.explore, name="explore"),
    path("help/", views.help_page, name="help"),
    path("today/", views.today, name="today"),
    path("timetable/upload/", views.timetable_upload, name="timetable_upload"),
    path("timetables/", views.timetable_directory, name="timetable_directory"),
    path("suggest/", views.suggest_place, name="suggest_place"),
    path("suggest/<int:pk>/confirm/", views.confirm_suggestion, name="confirm_suggestion"),
    path("confirm-suggestion/", views.confirm_matching_suggestion, name="confirm_matching_suggestion"),
    path("accounts/signup/", views.signup, name="signup"),
    path("accounts/", include("django.contrib.auth.urls")),
]
