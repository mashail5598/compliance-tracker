from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    company_name = forms.CharField(max_length=150, label="Company name")

    class Meta:
        model = User
        fields = ("first_name", "username", "email", "company_name")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email
