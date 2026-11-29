from .models import DirectoryEntry


def campus_context(request):
    entries = DirectoryEntry.objects.filter(
        status=DirectoryEntry.Status.PUBLISHED,
        campus__slug="lpu-phagwara",
    ).select_related("campus", "campus__university", "category")
    return {
        "prominent_emergency": entries.filter(slug="national-emergency-112").first(),
        "prominent_health": entries.filter(slug="lpu-health-centre-helpline").first(),
    }
