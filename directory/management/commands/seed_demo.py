from pathlib import Path
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from PIL import Image, ImageDraw, ImageFont
from directory.models import Campus, CampusMembership


class Command(BaseCommand):
    help = "Create clearly fictional local-only student accounts and timetable screenshots."

    def handle(self, *args, **options):
        campus = Campus.objects.filter(slug="lpu-phagwara").first()
        if not campus:
            raise CommandError("Run `python manage.py seed_campus` first.")
        users = []
        for username in ("demo-student-1", "demo-student-2", "demo-student-3"):
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"email": f"{username}@example.test"},
            )
            if created:
                user.set_password("CompassDemo2026!")
                user.save(update_fields=["password"])
            CampusMembership.objects.get_or_create(
                user=user, campus=campus,
                defaults={
                    "verified": True, "demo_membership": True,
                    "verification_method": "Local demo fixture; never eligible for community votes",
                },
            )
            users.append(username)
        self._screenshots()
        self.stdout.write(self.style.SUCCESS(
            "Demo accounts ready: " + ", ".join(users) + ". Demo memberships are explicitly ineligible for shared votes."
        ))

    def _screenshots(self):
        directory = Path("fixtures")
        directory.mkdir(exist_ok=True)
        full = directory / "demo_lpu_cse_timetable.png"
        cropped = directory / "demo_lpu_cse_timetable_crop.png"
        if full.exists() and cropped.exists():
            return
        image = Image.new("RGB", (1480, 760), "#fffdf7")
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=42)
        small = ImageFont.load_default(size=28)
        draw.text((75, 58), "SYNTHETIC DEMO TIMETABLE — NOT AN OFFICIAL SCHEDULE", fill="#42634d", font=small)
        draw.text((75, 133), "B.Tech CSE · Section 1 · 2026-27 Semester 1", fill="#213f30", font=font)
        draw.line((75, 215, 1395, 215), fill="#a5bba4", width=4)
        draw.text((85, 270), "MONDAY  |  CSE101  |  09:00 AM - 10:00 AM  |  AB2-201", fill="#172d25", font=font)
        draw.line((75, 355, 1395, 355), fill="#e1e7de", width=3)
        draw.text((85, 420), "TUESDAY  |  MTH102  |  10:00 AM - 11:00 AM  |  AB2-104", fill="#172d25", font=font)
        draw.text((85, 650), "Fictional testing data only", fill="#7c8b7d", font=small)
        image.save(full, format="PNG")
        image.crop((65, 245, 1410, 500)).save(cropped, format="PNG")
