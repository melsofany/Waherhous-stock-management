import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from ._adopt import ensure_models

# Item first: the handover row points at it. The live database was built by
# --run-syncdb, so the column and the two tables are created only where absent.
NEW_MODELS = ("Item", "CustodyHandover", "CustodyReturn")


def adopt_custody_schema(apps, schema_editor):
    ensure_models(schema_editor, NEW_MODELS)


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0022_document_corrections"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="item",
                    name="is_custody",
                    field=models.BooleanField(db_default=False, default=False),
                ),
                migrations.CreateModel(
                    name="CustodyHandover",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("quantity", models.IntegerField(validators=[django.core.validators.MinValueValidator(1)])),
                        ("returned_quantity", models.IntegerField(default=0, validators=[django.core.validators.MinValueValidator(0)])),
                        ("holder_name", models.CharField(max_length=150)),
                        ("handed_at", models.DateField()),
                        ("note", models.CharField(blank=True, default="", max_length=250)),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                        ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_custody_handovers", to=settings.AUTH_USER_MODEL)),
                        ("document", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="custody_handovers", to="stock_manager.stockdocument")),
                        ("item", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="custody_handovers", to="stock_manager.item")),
                        ("site", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="custody_handovers", to=settings.AUTH_USER_MODEL)),
                    ],
                    options={
                        "verbose_name": "Custody handover",
                        "verbose_name_plural": "Custody handovers",
                        "ordering": ("-handed_at", "-id"),
                    },
                ),
                migrations.CreateModel(
                    name="CustodyReturn",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("quantity", models.IntegerField(validators=[django.core.validators.MinValueValidator(1)])),
                        ("returned_at", models.DateField()),
                        ("note", models.CharField(blank=True, default="", max_length=250)),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                        ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_custody_returns", to=settings.AUTH_USER_MODEL)),
                        ("document", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="custody_returns", to="stock_manager.stockdocument")),
                        ("handover", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="returns", to="stock_manager.custodyhandover")),
                    ],
                    options={
                        "verbose_name": "Custody return",
                        "verbose_name_plural": "Custody returns",
                        "ordering": ("-returned_at", "-id"),
                    },
                ),
            ],
            database_operations=[
                migrations.RunPython(adopt_custody_schema, migrations.RunPython.noop)
            ],
        ),
    ]
