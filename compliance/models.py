
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

# Days before expiry that count as "due soon" and "upcoming"
DUE_SOON_DAYS = 30
UPCOMING_DAYS = 60


def today():
    return timezone.localdate()


class Company(models.Model):
    name = models.CharField(max_length=150)
    cr_number = models.CharField("Commercial Registration no.", max_length=30, blank=True)
    city = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "companies"

    def __str__(self):
        return self.name


class Membership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        MANAGER = "manager", "Compliance manager"
        VIEWER = "viewer", "Viewer (read-only)"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MANAGER)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "company"], name="unique_membership")]

    def __str__(self):
        return f"{self.user} @ {self.company} ({self.role})"

    @property
    def can_edit(self):
        return self.role in (self.Role.ADMIN, self.Role.MANAGER)


class Branch(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="branches")
    name = models.CharField(max_length=100)
    city = models.CharField(max_length=80)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "branches"

    def __str__(self):
        return self.name


class Employee(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="employees")
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True, related_name="employees")
    full_name = models.CharField(max_length=150)
    employee_no = models.CharField("Employee no.", max_length=20, blank=True)
    job_title = models.CharField(max_length=100, blank=True)
    nationality = models.CharField(max_length=60, blank=True)
    is_saudi = models.BooleanField("Saudi national", default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name


class DocumentType(models.Model):
    """A kind of permit or certificate, e.g. Commercial Registration or Iqama."""

    class Scope(models.TextChoices):
        COMPANY = "company", "Company / branch"
        EMPLOYEE = "employee", "Employee"

    name = models.CharField(max_length=100, unique=True)
    name_ar = models.CharField("Arabic name", max_length=100, blank=True)
    scope = models.CharField(max_length=10, choices=Scope.choices)
    authority = models.CharField("Issuing authority", max_length=100, blank=True)

    class Meta:
        ordering = ["scope", "name"]

    def __str__(self):
        return self.name


class DocumentQuerySet(models.QuerySet):
    def for_company(self, company):
        return self.filter(company=company)

    def expired(self):
        return self.filter(expiry_date__lt=today())

    def due_soon(self):
        t = today()
        return self.filter(expiry_date__gte=t, expiry_date__lte=t + timezone.timedelta(days=DUE_SOON_DAYS))

    def upcoming(self):
        t = today()
        return self.filter(
            expiry_date__gt=t + timezone.timedelta(days=DUE_SOON_DAYS),
            expiry_date__lte=t + timezone.timedelta(days=UPCOMING_DAYS),
        )

    def valid(self):
        return self.filter(expiry_date__gt=today() + timezone.timedelta(days=UPCOMING_DAYS))

    def with_status(self, status):
        return {
            Document.Status.EXPIRED: self.expired,
            Document.Status.DUE_SOON: self.due_soon,
            Document.Status.UPCOMING: self.upcoming,
            Document.Status.VALID: self.valid,
        }.get(status, self.all)()

    def summary(self):
        """Counts per status plus the compliance rate (share of documents not expired)."""
        t = today()
        soon = t + timezone.timedelta(days=DUE_SOON_DAYS)
        upcoming = t + timezone.timedelta(days=UPCOMING_DAYS)
        data = self.aggregate(
            total=models.Count("id"),
            expired=models.Count("id", filter=Q(expiry_date__lt=t)),
            due_soon=models.Count("id", filter=Q(expiry_date__gte=t, expiry_date__lte=soon)),
            upcoming=models.Count("id", filter=Q(expiry_date__gt=soon, expiry_date__lte=upcoming)),
            valid=models.Count("id", filter=Q(expiry_date__gt=upcoming)),
        )
        data["compliance_rate"] = (
            round(100 * (data["total"] - data["expired"]) / data["total"], 1) if data["total"] else None
        )
        return data


class Document(models.Model):
    class Status(models.TextChoices):
        EXPIRED = "expired", "Expired"
        DUE_SOON = "due_soon", f"Due in {DUE_SOON_DAYS} days"
        UPCOMING = "upcoming", f"Due in {UPCOMING_DAYS} days"
        VALID = "valid", "Valid"

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="documents")
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents")
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, null=True, blank=True, related_name="documents",
        help_text="Only for employee documents such as Iqama or work permit.",
    )
    doc_type = models.ForeignKey(DocumentType, on_delete=models.PROTECT, related_name="documents",
                                 verbose_name="Document type")
    number = models.CharField("Document no.", max_length=60, blank=True)
    issue_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField()
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="responsible_documents")
    attachment = models.FileField(upload_to="documents/%Y/", blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = DocumentQuerySet.as_manager()

    class Meta:
        ordering = ["expiry_date"]
        indexes = [models.Index(fields=["company", "expiry_date"])]

    def __str__(self):
        owner = self.employee or self.branch or self.company
        return f"{self.doc_type} – {owner}"

    def get_absolute_url(self):
        return reverse("document_detail", args=[self.pk])

    @property
    def days_left(self):
        return (self.expiry_date - today()).days

    @property
    def status(self):
        days = self.days_left
        if days < 0:
            return self.Status.EXPIRED
        if days <= DUE_SOON_DAYS:
            return self.Status.DUE_SOON
        if days <= UPCOMING_DAYS:
            return self.Status.UPCOMING
        return self.Status.VALID

    @property
    def status_label(self):
        return self.Status(self.status).label

    @property
    def holder(self):
        return self.employee.full_name if self.employee else (self.branch.name if self.branch else self.company.name)


class RenewalLog(models.Model):
    """Audit trail: every renewal keeps the old and new expiry dates."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="renewals")
    previous_expiry = models.DateField()
    new_expiry = models.DateField()
    renewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    renewed_at = models.DateTimeField(default=timezone.now)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-renewed_at"]

    def __str__(self):
        return f"{self.document} renewed to {self.new_expiry}"

    @property
    def renewed_late(self):
        return self.renewed_at.date() > self.previous_expiry


class AlertLog(models.Model):
    """Prevents the same reminder from being emailed twice."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="alerts")
    threshold = models.IntegerField(help_text="Days before expiry (negative = overdue notice)")
    expiry_date = models.DateField()
    sent_at = models.DateTimeField(auto_now_add=True)
    recipients = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["document", "threshold", "expiry_date"], name="unique_alert"),
        ]
