from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("demo/", views.demo_login, name="demo_login"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("documents/", views.document_list, name="document_list"),
    path("documents/new/", views.document_create, name="document_create"),
    path("documents/export.csv", views.export_csv, name="export_csv"),
    path("documents/<int:pk>/", views.document_detail, name="document_detail"),
    path("documents/<int:pk>/edit/", views.document_update, name="document_update"),
    path("documents/<int:pk>/renew/", views.document_renew, name="document_renew"),
    path("documents/<int:pk>/delete/", views.document_delete, name="document_delete"),
    path("alerts/", views.alerts, name="alerts"),
    path("employees/", views.employee_list, name="employee_list"),
    path("employees/new/", views.employee_create, name="employee_create"),
    path("branches/", views.branch_list, name="branch_list"),
]
