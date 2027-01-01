import csv
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import BranchForm, DocumentForm, EmployeeForm, RenewForm
from .models import (DUE_SOON_DAYS, UPCOMING_DAYS, Branch, Document, DocumentType, Employee,
                     RenewalLog, today)

DEMO_USERNAME = "demo"


# --------------------------------------------------
# Access helpers: every view only sees the user's own company
# --------------------------------------------------
def company_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        membership = request.user.memberships.select_related("company").first()
        if membership is None:
            messages.error(request, "Your account is not linked to a company yet.")
            return redirect("home")
        request.membership = membership
        request._membership_cache = membership
        request.company = membership.company
        return view(request, *args, **kwargs)
    return wrapper


def editor_required(view):
    @company_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.membership.can_edit:
            messages.warning(request, "This account is read-only. Create your own workspace to add or edit data.")
            return redirect(request.META.get("HTTP_REFERER") or "dashboard")
        return view(request, *args, **kwargs)
    return wrapper


def company_documents(request):
    return Document.objects.for_company(request.company).select_related("doc_type", "branch", "employee", "responsible")


# --------------------------------------------------
# Public pages
# --------------------------------------------------
def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "compliance/home.html")


@require_POST
def demo_login(request):
    user = get_user_model().objects.filter(username=DEMO_USERNAME).first()
    if user is None:
        messages.error(request, "The demo workspace is not set up yet. Run: python manage.py seed_demo")
        return redirect("home")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("dashboard")


# --------------------------------------------------
# Dashboard
# --------------------------------------------------
@company_required
def dashboard(request):
    docs = Document.objects.for_company(request.company)
    t = today()
    soon = t + timezone.timedelta(days=DUE_SOON_DAYS)
    upcoming = t + timezone.timedelta(days=UPCOMING_DAYS)

    summary = docs.summary()

    branches = (
        Branch.objects.filter(company=request.company)
        .annotate(
            total=Count("documents"),
            expired=Count("documents", filter=Q(documents__expiry_date__lt=t)),
            due_soon=Count("documents", filter=Q(documents__expiry_date__gte=t, documents__expiry_date__lte=soon)),
        )
        .order_by("name")
    )
    for b in branches:
        b.rate = round(100 * (b.total - b.expired) / b.total, 1) if b.total else None

    risk_by_type = (
        DocumentType.objects.filter(documents__company=request.company)
        .annotate(
            expired=Count("documents", filter=Q(documents__expiry_date__lt=t)),
            due_soon=Count("documents", filter=Q(documents__expiry_date__gte=t, documents__expiry_date__lte=soon)),
        )
        .filter(Q(expired__gt=0) | Q(due_soon__gt=0))
        .order_by("-expired", "-due_soon")[:6]
    )

    # Expiries per month for the next 12 months (renewal workload)
    horizon = t + timezone.timedelta(days=365)
    monthly = (
        docs.filter(expiry_date__gte=t, expiry_date__lt=horizon)
        .annotate(month=TruncMonth("expiry_date"))
        .values("month")
        .annotate(n=Count("id"))
        .order_by("month")
    )
    counts = {row["month"].strftime("%Y-%m"): row["n"] for row in monthly}
    months, values = [], []
    y, m = t.year, t.month
    for _ in range(12):
        key = f"{y}-{m:02d}"
        months.append(timezone.datetime(y, m, 1).strftime("%b %y"))
        values.append(counts.get(key, 0))
        m += 1
        if m > 12:
            y, m = y + 1, 1

    renewals = RenewalLog.objects.filter(document__company=request.company)
    renewal_total = renewals.count()
    on_time = sum(1 for r in renewals.only("renewed_at", "previous_expiry") if not r.renewed_late)
    employees = Employee.objects.filter(company=request.company, is_active=True)
    emp_total = employees.count()

    context = {
        "summary": summary,
        "branches": branches,
        "risk_by_type": risk_by_type,
        "chart_months": months,
        "chart_values": values,
        "upcoming_list": company_documents(request).filter(expiry_date__gte=t, expiry_date__lte=upcoming)[:8],
        "overdue_list": company_documents(request).filter(expiry_date__lt=t).order_by("expiry_date")[:8],
        "on_time_rate": round(100 * on_time / renewal_total, 1) if renewal_total else None,
        "renewal_total": renewal_total,
        "saudization": round(100 * employees.filter(is_saudi=True).count() / emp_total, 1) if emp_total else None,
        "emp_total": emp_total,
        "due_soon_days": DUE_SOON_DAYS,
        "upcoming_days": UPCOMING_DAYS,
    }
    return render(request, "compliance/dashboard.html", context)


# --------------------------------------------------
# Documents
# --------------------------------------------------
def filtered_documents(request):
    docs = company_documents(request)
    q = request.GET.get("q", "").strip()
    if q:
        docs = docs.filter(
            Q(number__icontains=q) | Q(doc_type__name__icontains=q) | Q(employee__full_name__icontains=q)
            | Q(branch__name__icontains=q) | Q(notes__icontains=q)
        )
    if request.GET.get("branch"):
        docs = docs.filter(branch_id=request.GET["branch"])
    if request.GET.get("type"):
        docs = docs.filter(doc_type_id=request.GET["type"])
    if request.GET.get("scope") in DocumentType.Scope.values:
        docs = docs.filter(doc_type__scope=request.GET["scope"])
    if request.GET.get("status") in Document.Status.values:
        docs = docs.with_status(request.GET["status"])
    return docs


@company_required
def document_list(request):
    docs = filtered_documents(request)
    page = Paginator(docs, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    context = {
        "page": page,
        "total": docs.count(),
        "branches": Branch.objects.filter(company=request.company),
        "types": DocumentType.objects.filter(documents__company=request.company).distinct(),
        "statuses": Document.Status.choices,
        "scopes": DocumentType.Scope.choices,
        "querystring": params.urlencode(),
    }
    return render(request, "compliance/document_list.html", context)


@company_required
def document_detail(request, pk):
    doc = get_object_or_404(company_documents(request), pk=pk)
    return render(request, "compliance/document_detail.html", {
        "doc": doc,
        "renewals": doc.renewals.select_related("renewed_by"),
        "renew_form": RenewForm(document=doc),
    })


@editor_required
def document_create(request):
    form = DocumentForm(request.POST or None, request.FILES or None, company=request.company,
                        initial={"responsible": request.user})
    if request.method == "POST" and form.is_valid():
        doc = form.save(commit=False)
        doc.company = request.company
        doc.save()
        messages.success(request, f"{doc.doc_type} added.")
        return redirect(doc)
    return render(request, "compliance/document_form.html", {"form": form, "title": "Add document"})


@editor_required
def document_update(request, pk):
    doc = get_object_or_404(Document, pk=pk, company=request.company)
    form = DocumentForm(request.POST or None, request.FILES or None, instance=doc, company=request.company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Document updated.")
        return redirect(doc)
    return render(request, "compliance/document_form.html", {"form": form, "title": f"Edit {doc.doc_type}", "doc": doc})


@require_POST
@editor_required
def document_renew(request, pk):
    doc = get_object_or_404(Document, pk=pk, company=request.company)
    form = RenewForm(request.POST, document=doc)
    if form.is_valid():
        with transaction.atomic():
            RenewalLog.objects.create(document=doc, previous_expiry=doc.expiry_date,
                                      new_expiry=form.cleaned_data["new_expiry"], renewed_by=request.user,
                                      note=form.cleaned_data["note"])
            doc.expiry_date = form.cleaned_data["new_expiry"]
            if form.cleaned_data["number"]:
                doc.number = form.cleaned_data["number"]
            doc.issue_date = today()
            doc.save()
        messages.success(request, f"Renewed until {doc.expiry_date:%d %b %Y}.")
        return redirect(doc)
    return render(request, "compliance/document_detail.html", {
        "doc": doc, "renewals": doc.renewals.all(), "renew_form": form,
    })


@require_POST
@editor_required
def document_delete(request, pk):
    doc = get_object_or_404(Document, pk=pk, company=request.company)
    if request.membership.role != request.membership.Role.ADMIN:
        return HttpResponseForbidden("Only admins can delete documents.")
    doc.delete()
    messages.success(request, "Document deleted.")
    return redirect("document_list")


@company_required
def export_csv(request):
    """Flat file for Power BI or Excel. Respects the filters on the documents page."""
    docs = filtered_documents(request).annotate(last_renewed=Max("renewals__renewed_at"))
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="compliance_documents_{today():%Y%m%d}.csv"'
    response.write("\ufeff")  # BOM so Excel opens Arabic text correctly
    writer = csv.writer(response)
    writer.writerow(["document_id", "document_type", "document_type_ar", "scope", "authority", "holder",
                     "branch", "city", "employee_no", "document_no", "issue_date", "expiry_date",
                     "days_left", "status", "responsible", "last_renewed"])
    for d in docs:
        writer.writerow([
            d.pk, d.doc_type.name, d.doc_type.name_ar, d.doc_type.scope, d.doc_type.authority, d.holder,
            d.branch.name if d.branch else "", d.branch.city if d.branch else "",
            d.employee.employee_no if d.employee else "", d.number,
            d.issue_date or "", d.expiry_date, d.days_left, d.status_label,
            d.responsible.get_full_name() or d.responsible.username if d.responsible else "",
            d.last_renewed.date() if d.last_renewed else "",
        ])
    return response


# --------------------------------------------------
# Alerts
# --------------------------------------------------
@company_required
def alerts(request):
    docs = company_documents(request)
    return render(request, "compliance/alerts.html", {
        "expired": docs.expired().order_by("expiry_date"),
        "due_soon": docs.due_soon(),
        "upcoming": docs.upcoming(),
        "due_soon_days": DUE_SOON_DAYS,
        "upcoming_days": UPCOMING_DAYS,
    })


# --------------------------------------------------
# Employees and branches
# --------------------------------------------------
@company_required
def employee_list(request):
    t = today()
    employees = (
        Employee.objects.filter(company=request.company)
        .select_related("branch")
        .annotate(
            doc_count=Count("documents"),
            expired=Count("documents", filter=Q(documents__expiry_date__lt=t)),
            due_soon=Count("documents", filter=Q(documents__expiry_date__gte=t,
                                                 documents__expiry_date__lte=t + timezone.timedelta(days=DUE_SOON_DAYS))),
        )
    )
    return render(request, "compliance/employee_list.html", {"employees": employees})


@editor_required
def employee_create(request):
    form = EmployeeForm(request.POST or None, company=request.company)
    if request.method == "POST" and form.is_valid():
        emp = form.save(commit=False)
        emp.company = request.company
        emp.save()
        messages.success(request, f"{emp.full_name} added.")
        return redirect("employee_list")
    return render(request, "compliance/simple_form.html", {"form": form, "title": "Add employee",
                                                            "back": "employee_list"})


@company_required
def branch_list(request):
    if request.method == "POST":
        if not request.membership.can_edit:
            messages.warning(request, "This account is read-only.")
            return redirect("branch_list")
        form = BranchForm(request.POST)
        if form.is_valid():
            branch = form.save(commit=False)
            branch.company = request.company
            branch.save()
            messages.success(request, f"Branch {branch.name} added.")
            return redirect("branch_list")
    else:
        form = BranchForm()
    branches = Branch.objects.filter(company=request.company).annotate(
        doc_count=Count("documents", distinct=True), emp_count=Count("employees", distinct=True))
    return render(request, "compliance/branch_list.html", {"branches": branches, "form": form})
