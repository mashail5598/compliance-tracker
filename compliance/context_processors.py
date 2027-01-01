from django.db.models import Q
from django.utils import timezone

from .models import DUE_SOON_DAYS, Document, today


def current_company(request):
    """Adds the user's company, role and open alert count to every template."""
    if not request.user.is_authenticated:
        return {}
    membership = getattr(request, "_membership_cache", None) or \
        request.user.memberships.select_related("company").first()
    if membership is None:
        return {"membership": None, "company": None}
    t = today()
    alert_count = Document.objects.filter(company=membership.company).filter(
        Q(expiry_date__lt=t) | Q(expiry_date__lte=t + timezone.timedelta(days=DUE_SOON_DAYS))
    ).count()
    return {"membership": membership, "company": membership.company, "alert_count": alert_count}
