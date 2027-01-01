from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import AlertLog, Branch, Company, Document, DocumentType, Employee, Membership, RenewalLog, today

User = get_user_model()


def make_user(username, company, role=Membership.Role.ADMIN):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="pass-12345!")
    Membership.objects.create(user=user, company=company, role=role)
    return user


class StatusTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Acme")
        self.cr = DocumentType.objects.get(name="Commercial Registration")

    def doc(self, days):
        return Document.objects.create(company=self.company, doc_type=self.cr, expiry_date=today() + timedelta(days=days))

    def test_status_boundaries(self):
        self.assertEqual(self.doc(-1).status, Document.Status.EXPIRED)
        self.assertEqual(self.doc(0).status, Document.Status.DUE_SOON)
        self.assertEqual(self.doc(30).status, Document.Status.DUE_SOON)
        self.assertEqual(self.doc(31).status, Document.Status.UPCOMING)
        self.assertEqual(self.doc(60).status, Document.Status.UPCOMING)
        self.assertEqual(self.doc(61).status, Document.Status.VALID)

    def test_summary_and_compliance_rate(self):
        for days in (-5, -1, 10, 45, 200):
            self.doc(days)
        s = Document.objects.for_company(self.company).summary()
        self.assertEqual((s["total"], s["expired"], s["due_soon"], s["upcoming"], s["valid"]), (5, 2, 1, 1, 1))
        self.assertEqual(s["compliance_rate"], 60.0)

    def test_queryset_filters_match_property(self):
        for days in (-3, 5, 40, 100):
            self.doc(days)
        qs = Document.objects.all()
        for status in Document.Status.values:
            self.assertTrue(all(d.status == status for d in qs.with_status(status)))


class AccessTests(TestCase):
    def setUp(self):
        self.a = Company.objects.create(name="Company A")
        self.b = Company.objects.create(name="Company B")
        self.user_a = make_user("alice", self.a)
        self.cr = DocumentType.objects.get(name="Commercial Registration")
        self.doc_b = Document.objects.create(company=self.b, doc_type=self.cr, expiry_date=today() + timedelta(days=10))

    def test_login_required(self):
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_cannot_see_other_company_documents(self):
        self.client.force_login(self.user_a)
        self.assertEqual(self.client.get(reverse("document_detail", args=[self.doc_b.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("document_list")), "Company B")
        csv = self.client.get(reverse("export_csv")).content.decode()
        self.assertEqual(len(csv.strip().splitlines()), 1)  # header only

    def test_viewer_cannot_edit(self):
        viewer = make_user("victor", self.a, Membership.Role.VIEWER)
        self.client.force_login(viewer)
        self.client.post(reverse("document_create"), {"doc_type": self.cr.pk, "expiry_date": "2030-01-01"})
        self.assertFalse(Document.objects.filter(company=self.a).exists())


class FlowTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Acme")
        self.user = make_user("admin", self.company)
        self.branch = Branch.objects.create(company=self.company, name="Dammam HQ", city="Dammam")
        self.employee = Employee.objects.create(company=self.company, branch=self.branch, full_name="Test Person")
        self.client.force_login(self.user)

    def test_register_creates_company_and_admin(self):
        self.client.logout()
        r = self.client.post(reverse("register"), {
            "first_name": "Sara", "username": "sara", "email": "sara@example.com", "company_name": "New Co",
            "password1": "Strong-pass-2027", "password2": "Strong-pass-2027"})
        self.assertRedirects(r, reverse("dashboard"))
        m = Membership.objects.get(user__username="sara")
        self.assertEqual((m.company.name, m.role), ("New Co", Membership.Role.ADMIN))

    def test_create_employee_document_requires_employee(self):
        iqama = DocumentType.objects.get(name="Iqama")
        r = self.client.post(reverse("document_create"), {"doc_type": iqama.pk, "expiry_date": "2030-01-01"})
        self.assertContains(r, "Choose the employee")
        r = self.client.post(reverse("document_create"), {"doc_type": iqama.pk, "employee": self.employee.pk,
                                                          "expiry_date": "2030-01-01"})
        doc = Document.objects.get()
        self.assertRedirects(r, doc.get_absolute_url())
        self.assertEqual(doc.branch, self.branch)  # inherited from the employee

    def test_renewal_is_logged(self):
        cr = DocumentType.objects.get(name="Commercial Registration")
        old = today() + timedelta(days=5)
        doc = Document.objects.create(company=self.company, doc_type=cr, expiry_date=old)
        new = old + timedelta(days=365)
        self.client.post(reverse("document_renew", args=[doc.pk]), {"new_expiry": new.isoformat(), "note": "Renewed online"})
        doc.refresh_from_db()
        self.assertEqual(doc.expiry_date, new)
        log = RenewalLog.objects.get()
        self.assertEqual((log.previous_expiry, log.new_expiry, log.renewed_late), (old, new, False))

    def test_renewal_must_extend_expiry(self):
        cr = DocumentType.objects.get(name="Commercial Registration")
        doc = Document.objects.create(company=self.company, doc_type=cr, expiry_date=today() + timedelta(days=5))
        self.client.post(reverse("document_renew", args=[doc.pk]), {"new_expiry": today().isoformat()})
        self.assertFalse(RenewalLog.objects.exists())

    def test_pages_render(self):
        for name in ("dashboard", "document_list", "alerts", "employee_list", "branch_list", "document_create"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AlertTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Acme")
        self.user = make_user("admin", self.company)
        cr = DocumentType.objects.get(name="Commercial Registration")
        self.doc = Document.objects.create(company=self.company, doc_type=cr, expiry_date=today() + timedelta(days=25),
                                           responsible=self.user)

    def test_alert_sent_once(self):
        call_command("send_expiry_alerts", verbosity=0)
        call_command("send_expiry_alerts", verbosity=0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("expires in 25 day(s)", mail.outbox[0].subject)
        # 30-day and 60-day thresholds are both marked, so no duplicate reminder later
        self.assertEqual(set(AlertLog.objects.values_list("threshold", flat=True)), {30, 60})

    def test_renewal_resets_alerts(self):
        call_command("send_expiry_alerts", verbosity=0)
        self.doc.expiry_date = today() + timedelta(days=5)
        self.doc.save()
        call_command("send_expiry_alerts", verbosity=0)
        self.assertEqual(len(mail.outbox), 2)


class DemoTests(TestCase):
    def test_seed_demo_and_demo_login(self):
        call_command("seed_demo", verbosity=0)
        self.assertGreater(Document.objects.count(), 40)
        self.assertFalse(Document.objects.filter(issue_date__gt=today()).exists())
        r = self.client.post(reverse("demo_login"))
        self.assertRedirects(r, reverse("dashboard"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        call_command("seed_demo", "--reset", verbosity=0)  # idempotent rebuild
        self.assertEqual(Company.objects.filter(name__contains="Demo").count(), 1)
