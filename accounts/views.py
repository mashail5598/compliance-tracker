from django.contrib import messages
from django.contrib.auth import login
from django.db import transaction
from django.shortcuts import redirect, render

from compliance.models import Company, Membership

from .forms import RegisterForm
from .models import Profile


def register_view(request):
    """Create a user together with their company workspace."""
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            Profile.objects.create(user=user)
            company = Company.objects.create(name=form.cleaned_data["company_name"])
            Membership.objects.create(user=user, company=company, role=Membership.Role.ADMIN)
        login(request, user)
        messages.success(request, f"Welcome! Your workspace for {company.name} is ready.")
        return redirect("dashboard")
    return render(request, "accounts/register.html", {"form": form})
