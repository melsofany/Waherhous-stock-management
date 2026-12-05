import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from ._adopt import ensure_models


def adopt_amendment(apps, schema_editor):
    # Two new tables: created where they are absent, so a database built by
    # --run-syncdb deploys like any other.
    ensure_models(schema_editor, ("AdditionAmendment", "AdditionAmendmentLine"))


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0025_custody_national_id"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
            migrations.AlterField(
                model_name='auditevent',
                name='action',
                field=models.CharField(choices=[('login', 'Signed in'), ('login_failed', 'Sign-in refused'), ('logout', 'Signed out'), ('password_changed', 'Password changed'), ('document_created', 'Document created'), ('document_edited', 'Document edited'), ('document_approved', 'Document approved'), ('document_rejected', 'Document rejected'), ('document_permit', 'Company voucher recorded'), ('document_oracle_posted', 'Issue permit posted to Oracle'), ('amendment_requested', 'Change to an addition requested'), ('amendment_approved', 'Change to an addition approved'), ('amendment_rejected', 'Change to an addition refused'), ('sheet_created', 'Spending sheet created'), ('sheet_changed', 'Spending sheet changed'), ('voucher_recorded', 'Issue voucher number recorded'), ('voucher_cleared', 'Issue voucher number cleared'), ('voucher_oracle_posted', 'Issue voucher posted to Oracle'), ('item_created', 'Item created'), ('item_updated', 'Item changed'), ('item_deleted', 'Item deleted'), ('item_grouped', 'Oracle codes grouped under an internal code'), ('item_ungrouped', 'Oracle code moved to another internal code'), ('custody_handed', 'Custody handed over'), ('custody_returned', 'Custody returned'), ('transfer_sent', 'Transfer requested'), ('transfer_completed', 'Transfer dispatched'), ('data_imported', 'Spreadsheet imported'), ('data_exported', 'Spreadsheet exported'), ('user_created', 'User created'), ('user_updated', 'User changed'), ('user_deactivated', 'User deactivated'), ('settings_changed', 'Settings changed'), ('release_published', 'App release published'), ('user_unlocked', 'Lockout cleared'), ('user_reset', 'Password reset on deploy'), ('phone_changed', 'Sign-in phone changed'), ('phone_requested', 'Phone change requested'), ('phone_request_decided', 'Phone change decided'), ('mobile_device_cleared', 'Phone unbound from the app')], max_length=32),
            ),
            migrations.CreateModel(
                name='AdditionAmendment',
                fields=[
                    ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                    ('reason', models.CharField(max_length=500)),
                    ('status', models.CharField(choices=[('pending', 'Waiting for approval'), ('approved', 'Approved'), ('rejected', 'Refused')], default='pending', max_length=16)),
                    ('requested_at', models.DateTimeField(auto_now_add=True)),
                    ('decided_at', models.DateTimeField(blank=True, null=True)),
                    ('decision_note', models.CharField(blank=True, default='', max_length=200)),
                    ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='decided_amendments', to=settings.AUTH_USER_MODEL)),
                    ('document', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='amendments', to='stock_manager.stockdocument')),
                    ('requested_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='requested_amendments', to=settings.AUTH_USER_MODEL)),
                ],
                options={
                    'verbose_name': 'Change to an addition',
                    'verbose_name_plural': 'Changes to additions',
                    'ordering': ('-requested_at', '-id'),
                },
            ),
            migrations.CreateModel(
                name='AdditionAmendmentLine',
                fields=[
                    ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                    ('sku', models.CharField(max_length=100)),
                    ('quantity', models.IntegerField(validators=[django.core.validators.MinValueValidator(0)])),
                    ('description', models.CharField(blank=True, default='', max_length=250)),
                    ('arabic_name', models.CharField(blank=True, default='', max_length=250)),
                    ('unit', models.CharField(blank=True, default='', max_length=20)),
                    ('amendment', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lines', to='stock_manager.additionamendment')),
                    ('line', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='amendment_lines', to='stock_manager.stockdocumentline')),
                ],
                options={
                    'verbose_name': 'Line of a change',
                    'verbose_name_plural': 'Lines of a change',
                    'ordering': ('id',),
                },
            ),
            ],
            database_operations=[
                migrations.RunPython(adopt_amendment, migrations.RunPython.noop)
            ],
        ),
    ]
