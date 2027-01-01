from django import forms
from django.contrib.auth import get_user_model

from .models import Branch, Document, DocumentType, Employee


class DateInput(forms.DateInput):
    input_type = "date"


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["doc_type", "branch", "employee", "number", "issue_date", "expiry_date",
                  "responsible", "attachment", "notes"]
        widgets = {"issue_date": DateInput(), "expiry_date": DateInput(), "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        self.fields["branch"].queryset = Branch.objects.filter(company=company)
        self.fields["employee"].queryset = Employee.objects.filter(company=company, is_active=True)
        self.fields["responsible"].queryset = get_user_model().objects.filter(memberships__company=company)
        self.fields["doc_type"].queryset = DocumentType.objects.all()

    def clean(self):
        data = super().clean()
        doc_type, employee = data.get("doc_type"), data.get("employee")
        issue, expiry = data.get("issue_date"), data.get("expiry_date")
        if doc_type and doc_type.scope == DocumentType.Scope.EMPLOYEE and not employee:
            self.add_error("employee", "Choose the employee this document belongs to.")
        if doc_type and doc_type.scope == DocumentType.Scope.COMPANY and employee:
            self.add_error("employee", "Company documents should not be linked to an employee.")
        if issue and expiry and expiry <= issue:
            self.add_error("expiry_date", "Expiry date must be after the issue date.")
        if employee and not data.get("branch"):
            data["branch"] = employee.branch
        return data


class RenewForm(forms.Form):
    new_expiry = forms.DateField(label="New expiry date", widget=DateInput())
    number = forms.CharField(label="New document no. (optional)", max_length=60, required=False)
    note = forms.CharField(max_length=255, required=False)

    def __init__(self, *args, document, **kwargs):
        super().__init__(*args, **kwargs)
        self.document = document

    def clean_new_expiry(self):
        value = self.cleaned_data["new_expiry"]
        if value <= self.document.expiry_date:
            raise forms.ValidationError("The new expiry date must be later than the current one.")
        return value


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ["full_name", "employee_no", "job_title", "branch", "nationality", "is_saudi", "is_active"]

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = Branch.objects.filter(company=company)


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "city"]
