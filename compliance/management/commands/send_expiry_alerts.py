from django.core.mail import send_mail
from django.core.management.base import BaseCommand

from compliance.models import AlertLog, Document, Membership

THRESHOLDS = [7, 30, 60]  # days before expiry
OVERDUE = -1


class Command(BaseCommand):
    help = "Email reminders for documents that expire in 60, 30 or 7 days, or that are overdue. Run it daily."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would be sent without sending")

    def handle(self, *args, dry_run=False, **options):
        sent = 0
        docs = Document.objects.select_related("company", "doc_type", "employee", "branch", "responsible")
        for doc in docs.filter(expiry_date__isnull=False):
            days = doc.days_left
            if days < 0:
                key = OVERDUE
            else:
                crossed = [t for t in THRESHOLDS if days <= t]
                if not crossed:
                    continue
                key = min(crossed)
            if AlertLog.objects.filter(document=doc, threshold=key, expiry_date=doc.expiry_date).exists():
                continue

            recipients = self.recipients(doc)
            if not recipients:
                continue
            subject, body = self.message(doc, days)
            if dry_run:
                self.stdout.write(f"[dry-run] {subject} -> {', '.join(recipients)}")
                continue
            send_mail(subject, body, None, recipients)
            # Log this threshold and every larger one, so a missed day never triggers a flood of emails
            for t in [key] + [x for x in THRESHOLDS if key != OVERDUE and x > key]:
                AlertLog.objects.get_or_create(document=doc, threshold=t, expiry_date=doc.expiry_date,
                                               defaults={"recipients": ", ".join(recipients)})
            sent += 1
        self.stdout.write(self.style.SUCCESS(f"{sent} alert(s) sent."))

    @staticmethod
    def recipients(doc):
        if doc.responsible and doc.responsible.email:
            return [doc.responsible.email]
        admins = Membership.objects.filter(company=doc.company, role=Membership.Role.ADMIN).select_related("user")
        return [m.user.email for m in admins if m.user.email]

    @staticmethod
    def message(doc, days):
        when = f"expired {-days} day(s) ago" if days < 0 else ("expires today" if days == 0 else f"expires in {days} day(s)")
        subject = f"[{doc.company}] {doc.doc_type} for {doc.holder} {when}"
        body = (
            f"{doc.doc_type} ({doc.doc_type.name_ar})\n"
            f"Holder: {doc.holder}\n"
            f"Document no.: {doc.number or '-'}\n"
            f"Expiry date: {doc.expiry_date:%d %b %Y}\n"
            f"Issuing authority: {doc.doc_type.authority}\n\n"
            "Please start the renewal and record the new expiry date in the Compliance Tracker."
        )
        return subject, body
