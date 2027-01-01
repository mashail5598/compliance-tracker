from django.contrib import admin

from .models import AlertLog, Branch, Company, Document, DocumentType, Employee, Membership, RenewalLog


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "cr_number", "city", "created_at")
    inlines = [MembershipInline]


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "company")
    list_filter = ("company",)


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("full_name", "employee_no", "branch", "is_saudi", "is_active", "company")
    list_filter = ("company", "is_saudi", "is_active")
    search_fields = ("full_name", "employee_no")


@admin.register(DocumentType)
class DocumentTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "name_ar", "scope", "authority")
    list_filter = ("scope",)


class RenewalInline(admin.TabularInline):
    model = RenewalLog
    extra = 0


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("doc_type", "holder", "number", "expiry_date", "status_label", "company")
    list_filter = ("company", "doc_type__scope", "doc_type")
    search_fields = ("number", "employee__full_name")
    date_hierarchy = "expiry_date"
    inlines = [RenewalInline]


admin.site.register(AlertLog)
admin.site.site_header = "Compliance Tracker admin"
