from django.db import migrations

from compliance.doc_types import DOCUMENT_TYPES


def load(apps, schema_editor):
    DocumentType = apps.get_model("compliance", "DocumentType")
    for name, name_ar, scope, authority in DOCUMENT_TYPES:
        DocumentType.objects.update_or_create(
            name=name, defaults={"name_ar": name_ar, "scope": scope, "authority": authority})


class Migration(migrations.Migration):
    dependencies = [("compliance", "0001_initial")]
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
