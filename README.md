# Campus Compass

A Django campus directory and private timetable planner. The first directory-ready campus is LPU Phagwara. SQLite is the local database; screenshots are OCR-processed in memory and are never saved to media storage.

## Local setup (macOS)

```sh
cd "Campus Compass"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
brew install tesseract
python manage.py migrate
python manage.py seed_campus
python manage.py seed_demo
python manage.py runserver
```

Open `http://127.0.0.1:8000/` to access the locally running application.

For a local demo, run `python manage.py seed_demo` to create sample accounts. Do not run the demo seeding command on a public deployment.

These are local-only fixtures; demo memberships are explicitly ineligible for shared timetable votes. The generated synthetic examples are `fixtures/demo_lpu_cse_timetable.png` and `fixtures/demo_lpu_cse_timetable_crop.png`.

To run checks and tests:

```sh
python manage.py check
python manage.py test
```

To review submissions, create a staff account with `python manage.py createsuperuser`, then open `/admin/`. A campus moderator must also have an `is_moderator` membership for the campus. The admin review queue supports approve, reject, and request-evidence actions. Official-contact changes need a public source URL; community phone numbers require explicit opt-in. Pending directory entries and reports are never included on public pages.

## Timetables and verification policy

The uploader extracts likely course code, weekday, times, room, and effective date with local Tesseract. It displays editable values before saving. Screenshots remain in request memory only; a SHA-256 image fingerprint is retained for duplicate warnings, along with confirmed schedule fields. No uploaded image is retained. Install OCR on macOS with `brew install tesseract`; if it is missing, the upload page reports the install command rather than silently skipping extraction.

Each user can cast one shared claim for a course occurrence per schedule group and version. Course, room, weekday, and time values are normalized; schedule groups include university/campus, program, term, and section. Distinct image hashes are recorded as a signal, not as proof of unique identity. Repeated uploads cannot add another vote. A conflict marks the public row disputed while leaving the last confirmed row visible; a replacement reaching the configured threshold updates the row and records its previous values in history. Configure the local threshold in **Review settings** in Django Admin.

Shared voting is intentionally disabled for all seeded universities. Enable it only when the institution has a reliable student-identifying email domain: set the university's `primary_domain` and `domain_verification_reliable`, then verify the matching student's campus membership in Admin. An `example.test` demo address or demo membership can never vote. Any account may use its own private planner.

The dataset includes ten university profiles because no earlier project plan or implementation existed in the attached empty workspace. LPU is fully seeded with the supplied official public contacts; the other nine are starter profiles, not verified directories. `seed_campus` creates missing records only, so repeat runs preserve moderator edits and status changes.

## One-minute demo

1. Run the setup above, then sign in as `demo-student-1`.
2. Explore LPU Phagwara: click the illustrated Health Centre landmark, search “ward”, and expand a listing. The illustration is explicitly a schematic, not a navigation map.
3. Open **Help** and call out national 112, LPU's 24-hour helpline, and the Healthcare department contacts. These are server-rendered and available without JavaScript.
4. Open **My timetable**, upload `fixtures/demo_lpu_cse_timetable.png`, change a weekday to today, correct a row in the preview, then save. It appears in **Today** as personal.
5. Upload the same full image once more to see the duplicate-fingerprint warning. The differently cropped example is for OCR/agreement tests; demo membership remains private and cannot add shared confirmations.

## Next milestone

Today remains timetable-only. Semester notes, faculty publishing, and a student-approved parent dashboard are intentionally not included.
