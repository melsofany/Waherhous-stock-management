from django.db import migrations, models
import django.db.models.deletion

from ._adopt import ensure_models


def adopt_corrections(apps, schema_editor):
    # The document gains the link to the addition it corrects only where the
    # column is missing; the new document types are only choices, not columns.
    ensure_models(schema_editor, ("StockDocument",))


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0021_document_edited_action"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
        migrations.AddField(
            model_name="stockdocument",
            name="corrects",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="corrections",
                to="stock_manager.stockdocument",
            ),
        ),
        migrations.AlterField(
            model_name="stockdocument",
            name="doc_type",
            field=models.CharField(
                choices=[
                    ("po_receipt", "Purchase order receipt"),
                    ("project_transfer_in", "Transfer in from another project"),
                    ("site_return", "Return from site to warehouse"),
                    ("site_issue", "Issue to site"),
                    ("project_transfer_out", "Transfer out to another project"),
                    ("supplier_return", "Rejected / returned to supplier"),
                    ("correction_in", "Correction of an addition: more received"),
                    ("correction_out", "Correction of an addition: less received"),
                ],
                max_length=32,
            ),
        ),
            ],
            database_operations=[
                migrations.RunPython(adopt_corrections, migrations.RunPython.noop),
            ],
        ),
    ]
