from django.core.management.base import BaseCommand
from django.utils.text import slugify
from directory.models import Campus, DirectoryCategory, DirectoryEntry, University


UNIVERSITIES = [
    ("Lovely Professional University", "lpu", "LPU Phagwara", "lpu-phagwara", "Phagwara", "Punjab", True),
    ("Chandigarh University", "chandigarh-university", "CU Gharuan", "cu-gharuan", "Mohali", "Punjab", False),
    ("Chitkara University", "chitkara-university", "Chitkara Rajpura", "chitkara-rajpura", "Rajpura", "Punjab", False),
    ("Thapar Institute of Engineering and Technology", "thapar", "Thapar Patiala", "thapar-patiala", "Patiala", "Punjab", False),
    ("Panjab University", "panjab-university", "PU Chandigarh", "pu-chandigarh", "Chandigarh", "Chandigarh", False),
    ("Dr. B. R. Ambedkar National Institute of Technology Jalandhar", "nit-jalandhar", "NIT Jalandhar", "nit-jalandhar-campus", "Jalandhar", "Punjab", False),
    ("Indian Institute of Technology Ropar", "iit-ropar", "IIT Ropar", "iit-ropar-campus", "Rupnagar", "Punjab", False),
    ("Guru Nanak Dev University", "gndu", "GNDU Amritsar", "gndu-amritsar", "Amritsar", "Punjab", False),
    ("Punjabi University", "punjabi-university", "Punjabi University Patiala", "punjabi-university-patiala", "Patiala", "Punjab", False),
    ("Amity University Punjab", "amity-punjab", "Amity Mohali", "amity-mohali", "Mohali", "Punjab", False),
]

CATEGORIES = [
    ("Emergency", "emergency"),
    ("Healthcare", "healthcare"),
    ("Campus Services", "campus-services"),
    ("Student Support", "student-support"),
    ("Hostels", "hostels"),
    ("Off-Campus Housing", "off-campus-housing"),
    ("Transport", "transport"),
    ("Food", "food"),
    ("Essentials", "essentials"),
    ("Local Spots", "local-spots"),
    ("Wi-Fi", "wifi"),
]


class Command(BaseCommand):
    help = "Seed the 10 university profiles, campuses, categories, and official LPU contacts."

    def handle(self, *args, **options):
        for order, (label, slug, *_rest) in enumerate(CATEGORIES):
            DirectoryCategory.objects.get_or_create(
                slug=slug, defaults={"label": label, "sort_order": order}
            )
        campuses = {}
        for name, slug, campus_name, campus_slug, city, region, ready in UNIVERSITIES:
            university, _ = University.objects.get_or_create(
                slug=slug, defaults={"name": name, "profile_is_demo": slug != "lpu"}
            )
            campus, _ = Campus.objects.get_or_create(
                slug=campus_slug,
                defaults={
                    "university": university, "name": campus_name, "city": city,
                    "region": region, "is_directory_ready": ready,
                },
            )
            campuses[slug] = campus

        lpu = campuses["lpu"]
        official = [
            ("national-emergency-112", "National emergency response", "emergency", "112", "National emergency response system.", "https://www.mha.gov.in/emergency-response-support-system-erss", "24 hours", "National"),
            ("national-anti-ragging", "National Anti-Ragging Helpline, 24x7 toll-free", "student-support", "1800-180-5522", "24x7 toll-free helpline.", "https://ugc.gov.in/", "24x7", "Student Support"),
            ("lpu-health-centre-helpline", "LPU Uni Health Centre 24-hour helpline", "healthcare", "01824-501227", "24-hour medical helpline.", "https://www.lpu.in/student-services/healthcare.php/", "24 hours", "Health Centre"),
            ("lpu-hospital-reception-1", "LPU Hospital Reception 1", "healthcare", "01824-444079", "", "https://www.lpu.in/student-services/healthcare.php/", "", "Health Centre"),
            ("lpu-hospital-enquiry", "LPU Hospital Enquiry", "healthcare", "9878426880 and 9815364977", "", "https://www.lpu.in/student-services/healthcare.php/", "", "Health Centre"),
            ("lpu-male-ward", "LPU male ward", "healthcare", "01824-444066", "", "https://www.lpu.in/student-services/healthcare.php/", "", "Health Centre"),
            ("lpu-female-ward", "LPU female ward", "healthcare", "01824-444067", "", "https://www.lpu.in/student-services/healthcare.php/", "", "Health Centre"),
            ("lpu-laboratory", "LPU laboratory", "healthcare", "01824-444069", "", "https://www.lpu.in/student-services/healthcare.php/", "", "Health Centre"),
            ("lpu-student-wellbeing-nodal-officer", "LPU Nodal Officer for Student Well-Being, Crisis Response and Compliance", "student-support", "01824-520150", "", "https://www.lpu.in/student-grievance-redressal.php", "", "Student Support"),
        ]
        created = 0
        for slug, label, category_slug, phone, details, source, hours, area in official:
            _, was_created = DirectoryEntry.objects.get_or_create(
                campus=lpu, slug=slug,
                defaults={
                    "category": DirectoryCategory.objects.get(slug=category_slug),
                    "label": label, "phone": phone, "details": details,
                    "area": area,
                    "source_url": source, "verified_hours": hours,
                    "verification_label": "Official source",
                    "status": DirectoryEntry.Status.PUBLISHED,
                },
            )
            created += int(was_created)
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(UNIVERSITIES)} university profiles and {created} official directory entries (existing records preserved)."
        ))
