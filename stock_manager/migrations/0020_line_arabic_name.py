from django.db import migrations, models

from ._adopt import ensure_models


def adopt_line_arabic_name(apps, schema_editor):
    # The document line gains arabic_name only where it is missing.
    ensure_models(schema_editor, ("StockDocumentLine",))


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0019_item_units"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="stockdocumentline",
                    name="arabic_name",
                    field=models.CharField(
                        blank=True, db_default="", default="", max_length=250
                    ),
                ),
            ],
            database_operations=[
                migrations.RunPython(adopt_line_arabic_name, migrations.RunPython.noop),
            ],
        ),
    ]
