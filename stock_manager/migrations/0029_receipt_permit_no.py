"""The receipt permit number on an addition by purchase order (رقم إذن الاستلام).

The column is *adopted*: the live database was built by ``--run-syncdb``, so a
plain ``AddField`` would fail with "duplicate column" on a database that already
has it. ``ensure_models`` adds only what is absent, and the recorded state stays
exactly what the models describe.
"""

from django.db import migrations, models

from ._adopt import ensure_models


def adopt_receipt_permit(apps, schema_editor):
    ensure_models(schema_editor, ("StockDocument",))


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0028_issue_paper_fields"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="stockdocument",
                    name="receipt_permit_no",
                    field=models.CharField(blank=True, default="", max_length=80),
                ),
            ],
            database_operations=[
                migrations.RunPython(adopt_receipt_permit, migrations.RunPython.noop)
            ],
        ),
    ]
