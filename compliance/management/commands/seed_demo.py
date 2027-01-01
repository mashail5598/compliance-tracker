"""Create a read-only demo workspace with fictional data, so visitors can try the app."""
import random

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile
from compliance.doc_types import DOCUMENT_TYPES
from compliance.models import (Branch, Company, Document, DocumentType, Employee, Membership,
                               RenewalLog, today)
from compliance.views import DEMO_USERNAME

DEMO_COMPANY = "Al Sahel Logistics (Demo)"

BRANCHES = [("Dammam HQ", "Dammam"), ("Khobar Warehouse", "Khobar"), ("Jubail Site", "Jubail")]

# Fictional people
EMPLOYEES = [
    ("Abdullah Al-Qahtani", "Operations Manager", "Saudi", True, 0),
    ("Sara Al-Dossary", "HR Specialist", "Saudi", True, 0),
    ("Khalid Al-Shehri", "Accountant", "Saudi", True, 0),
    ("Reem Al-Mutairi", "Procurement Officer", "Saudi", True, 0),
    ("Rajesh Kumar", "Logistics Coordinator", "India", False, 0),
    ("Omar Haddad", "Civil Engineer", "Jordan", False, 0),
    ("Mohammed Al-Zahrani", "Warehouse Supervisor", "Saudi", True, 1),
    ("Joseph Santos", "Forklift Operator", "Philippines", False, 1),
    ("Imran Hussain", "Driver", "Pakistan", False, 1),
    ("Ahmed Farouk", "Inventory Controller", "Egypt", False, 1),
    ("Lama Al-Ghamdi", "Customer Service", "Saudi", True, 1),
    ("Bilal Akhtar", "Driver", "Pakistan", False, 1),
    ("Turki Al-Harbi", "Site Manager", "Saudi", True, 2),
    ("Arun Nair", "Safety Officer", "India", False, 2),
    ("Yousef Al-Anazi", "Maintenance Technician", "Saudi", True, 2),
    ("Ramil Cruz", "Electrician", "Philippines", False, 2),
    ("Tariq Mahmoud", "Mechanical Engineer", "Sudan", False, 2),
    ("Faris Al-Subaie", "Driver", "Saudi", True, 2),
]

COMPANY_DOCS_HQ = ["Commercial Registration", "Chamber of Commerce Membership", "GOSI Certificate",
                   "Zakat Certificate", "Saudization Certificate"]
COMPANY_DOCS_EACH_BRANCH = ["Municipal License", "Civil Defense Certificate"]
VALIDITY = {"Commercial Registration": 5 * 365, "Chamber of Commerce Membership": 365, "GOSI Certificate": 90,
            "Zakat Certificate": 365, "Saudization Certificate": 90, "Municipal License": 365,
            "Civil Defense Certificate": 365, "Environmental Permit": 3 * 365, "Iqama": 365,
            "Work Permit": 365, "Medical Insurance": 365, "Driving License": 5 * 365,
            "Professional Accreditation": 2 * 365}


class Command(BaseCommand):
    help = "Create (or with --reset, rebuild) the demo workspace used by the 'Try the demo' button."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete and rebuild the demo data")

    @transaction.atomic
    def handle(self, *args, reset=False, **options):
        for name, name_ar, scope, authority in DOCUMENT_TYPES:
            DocumentType.objects.update_or_create(
                name=name, defaults={"name_ar": name_ar, "scope": scope, "authority": authority})

        existing = Company.objects.filter(name=DEMO_COMPANY).first()
        if existing and not reset:
            self.stdout.write("Demo workspace already exists (use --reset to rebuild).")
            return
        if existing:
            existing.delete()

        rng = random.Random(2026)
        User = get_user_model()
        t = today()
        types = {d.name: d for d in DocumentType.objects.all()}

        company = Company.objects.create(name=DEMO_COMPANY, cr_number="CR-DEMO-2050", city="Dammam")

        demo, _ = User.objects.get_or_create(username=DEMO_USERNAME, defaults={
            "email": "demo@example.com", "first_name": "Demo", "last_name": "Visitor"})
        demo.set_unusable_password()  # only reachable through the demo button
        demo.save()
        Profile.objects.get_or_create(user=demo)
        Membership.objects.update_or_create(user=demo, company=company,
                                            defaults={"role": Membership.Role.VIEWER})

        staff = []
        for username, first, last, email in [
            ("noura.demo", "Noura", "Al-Harbi", "noura.demo@example.com"),
            ("faisal.demo", "Faisal", "Al-Otaibi", "faisal.demo@example.com"),
        ]:
            u, _ = User.objects.get_or_create(username=username, defaults={
                "email": email, "first_name": first, "last_name": last})
            u.set_unusable_password()
            u.save()
            Membership.objects.update_or_create(user=u, company=company,
                                                defaults={"role": Membership.Role.MANAGER})
            staff.append(u)
        compliance_mgr, hr = staff

        branches = [Branch.objects.create(company=company, name=n, city=c) for n, c in BRANCHES]

        def expiry_for():
            r = rng.random()
            if r < 0.09:
                return t - timezone.timedelta(days=rng.randint(3, 75))      # expired
            if r < 0.22:
                return t + timezone.timedelta(days=rng.randint(0, 30))      # due soon
            if r < 0.33:
                return t + timezone.timedelta(days=rng.randint(31, 60))     # upcoming
            return t + timezone.timedelta(days=rng.randint(61, 420))        # valid

        docs = []

        def add(doc_type, branch, employee=None, responsible=None):
            validity = VALIDITY.get(doc_type, 365)
            exp = expiry_for()
            if exp > t + timezone.timedelta(days=validity):  # never issued in the future
                exp = t + timezone.timedelta(days=rng.randint(validity // 3, validity))
            prefix = "".join(w[0] for w in doc_type.split())[:3].upper()
            docs.append(Document.objects.create(
                company=company, branch=branch, employee=employee, doc_type=types[doc_type],
                number=f"{prefix}-{rng.randint(10000, 99999)}",
                issue_date=exp - timezone.timedelta(days=validity), expiry_date=exp,
                responsible=responsible))

        for name in COMPANY_DOCS_HQ:
            add(name, branches[0], responsible=compliance_mgr)
        for b in branches:
            for name in COMPANY_DOCS_EACH_BRANCH:
                add(name, b, responsible=compliance_mgr)
        add("Environmental Permit", branches[2], responsible=compliance_mgr)

        for i, (full_name, title, nationality, is_saudi, b) in enumerate(EMPLOYEES, start=1):
            emp = Employee.objects.create(
                company=company, branch=branches[b], full_name=full_name, employee_no=f"EMP-{1000 + i}",
                job_title=title, nationality=nationality, is_saudi=is_saudi)
            add("Medical Insurance", branches[b], emp, hr)
            if not is_saudi:
                add("Iqama", branches[b], emp, hr)
                add("Work Permit", branches[b], emp, hr)
            if title == "Driver":
                add("Driving License", branches[b], emp, hr)
            if "Engineer" in title:
                add("Professional Accreditation", branches[b], emp, hr)

        # Renewal history: most renewals happen on time, some are late
        for doc in docs:
            if rng.random() < 0.6:
                validity = VALIDITY.get(doc.doc_type.name, 365)
                previous = doc.expiry_date - timezone.timedelta(days=validity)
                offset = rng.randint(-45, -2) if rng.random() < 0.82 else rng.randint(3, 25)
                renewed_at = timezone.make_aware(timezone.datetime.combine(
                    previous + timezone.timedelta(days=offset), timezone.datetime.min.time()))
                if renewed_at.date() <= t:
                    RenewalLog.objects.create(document=doc, previous_expiry=previous, new_expiry=doc.expiry_date,
                                              renewed_by=doc.responsible, renewed_at=renewed_at)

        self.stdout.write(self.style.SUCCESS(
            f"Demo workspace ready: {len(branches)} branches, {len(EMPLOYEES)} employees, {len(docs)} documents."))
