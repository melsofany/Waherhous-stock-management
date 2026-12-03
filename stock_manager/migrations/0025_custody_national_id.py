from django.db import migrations, models

from ._adopt import ensure_models


def adopt_national_id(apps, schema_editor):
    # The live database was built by --run-syncdb, so the column is added only
    # where it is missing; rows booked before it existed keep an empty value.
    ensure_models(schema_editor, ("CustodyHandover",))


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0024_custody_types"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="custodyhandover",
                    name="national_id",
                    field=models.CharField(blank=True, default="", max_length=14),
                ),
            ],
            database_operations=[
                migrations.RunPython(adopt_national_id, migrations.RunPython.noop)
            ],
        ),
    ]
