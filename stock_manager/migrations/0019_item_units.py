from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.db.models.deletion

from ._adopt import ensure_models


def adopt_item_units(apps, schema_editor):
    # The Item table gains oracle_unit only where it is missing; ItemUnit is created only where absent.
    ensure_models(schema_editor, ("Item", "ItemUnit"))


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0018_spending_sheets"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="item",
                    name="oracle_unit",
                    field=models.CharField(blank=True, db_default="", default="", max_length=20),
                ),
                migrations.CreateModel(
                    name="ItemUnit",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("name", models.CharField(max_length=20)),
                        ("base_per_unit", models.PositiveIntegerField(validators=[MinValueValidator(1)])),
                        (
                            "item",
                            models.ForeignKey(
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="units",
                                to="stock_manager.item",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Item unit",
                        "verbose_name_plural": "Item units",
                        "constraints": [
                            models.UniqueConstraint(fields=("item", "name"), name="unique_unit_per_item"),
                        ],
                    },
                ),
            ],
            database_operations=[
                migrations.RunPython(adopt_item_units, migrations.RunPython.noop),
            ],
        ),
    ]
