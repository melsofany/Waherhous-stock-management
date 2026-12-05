"""The paper an addition arrives on, and the pages attached to it.

The three columns and the attachment table are *adopted*: the live database was
built by ``--run-syncdb``, so a plain ``AddField`` would fail with "duplicate
column" on a database that already has them, and a plain ``CreateModel`` would
fail with "already exists". ``ensure_models`` creates only what is absent, and the
recorded state stays exactly what the models describe.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from ._adopt import ensure_models


def adopt_paper_fields(apps, schema_editor):
    ensure_models(schema_editor, ("StockDocument",))


def adopt_attachments(apps, schema_editor):
    ensure_models(schema_editor, ("DocumentAttachment",))


class Migration(migrations.Migration):

    dependencies = [
        ("stock_manager", "0026_addition_amendment"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # The permit dates and the keeper who handed the goods over: columns on
        # the document, added where they are missing.
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                            model_name='stockdocument',
                            name='handed_by',
                            field=models.CharField(blank=True, default='', max_length=120),
                        ),
                migrations.AddField(
                            model_name='stockdocument',
                            name='permit_date',
                            field=models.DateField(blank=True, null=True),
                        ),
                migrations.AddField(
                            model_name='stockdocument',
                            name='reference_date',
                            field=models.DateField(blank=True, null=True),
                        ),
                migrations.AlterField(
                            model_name='auditevent',
                            name='action',
                            field=models.CharField(choices=[('login', 'Signed in'), ('login_failed', 'Sign-in refused'), ('logout', 'Signed out'), ('password_changed', 'Password changed'), ('document_created', 'Document created'), ('document_edited', 'Document edited'), ('document_approved', 'Document approved'), ('document_rejected', 'Document rejected'), ('document_permit', 'Company voucher recorded'), ('document_oracle_posted', 'Issue permit posted to Oracle'), ('amendment_requested', 'Change to an addition requested'), ('amendment_approved', 'Change to an addition approved'), ('amendment_rejected', 'Change to an addition refused'), ('sheet_created', 'Spending sheet created'), ('sheet_changed', 'Spending sheet changed'), ('voucher_recorded', 'Issue voucher number recorded'), ('voucher_cleared', 'Issue voucher number cleared'), ('voucher_oracle_posted', 'Issue voucher posted to Oracle'), ('item_created', 'Item created'), ('item_updated', 'Item changed'), ('item_deleted', 'Item deleted'), ('item_grouped', 'Oracle codes grouped under an internal code'), ('item_ungrouped', 'Oracle code moved to another internal code'), ('custody_handed', 'Custody handed over'), ('custody_returned', 'Custody returned'), ('transfer_sent', 'Transfer requested'), ('transfer_completed', 'Transfer dispatched'), ('data_imported', 'Spreadsheet imported'), ('data_exported', 'Spreadsheet exported'), ('user_created', 'User created'), ('user_updated', 'User changed'), ('user_deactivated', 'User deactivated'), ('settings_changed', 'Settings changed'), ('release_published', 'App release published'), ('user_unlocked', 'Lockout cleared'), ('user_reset', 'Password reset on deploy'), ('phone_changed', 'Sign-in phone changed'), ('phone_requested', 'Phone change requested'), ('phone_request_decided', 'Phone change decided'), ('mobile_device_cleared', 'Phone unbound from the app'), ('attachment_added', 'Document attached'), ('attachment_removed', 'Document attachment removed')], max_length=32),
                        ),
            ],
            database_operations=[
                migrations.RunPython(adopt_paper_fields, migrations.RunPython.noop)
            ],
        ),
        # The pages: a table of their own, created where it is absent.
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                            name='DocumentAttachment',
                            fields=[
                                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                                ('name', models.CharField(max_length=160)),
                                ('content_type', models.CharField(max_length=80)),
                                ('size', models.PositiveIntegerField()),
                                ('file', models.BinaryField()),
                                ('uploaded_at', models.DateTimeField(auto_now_add=True)),
                                ('document', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='attachments', to='stock_manager.stockdocument')),
                                ('uploaded_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='uploaded_attachments', to=settings.AUTH_USER_MODEL)),
                            ],
                            options={
                                'verbose_name': 'Document attachment',
                                'verbose_name_plural': 'Document attachments',
                                'ordering': ('uploaded_at', 'id'),
                            },
                        ),
            ],
            database_operations=[
                migrations.RunPython(adopt_attachments, migrations.RunPython.noop)
            ],
        ),
    ]
