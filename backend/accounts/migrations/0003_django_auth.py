"""Move sign-in from Supabase Auth to Django (system evolution E-09).

Accounts used to point at a Supabase user. They now point at a Django user. Old accounts
can't be carried over (their passwords live in Supabase), so this migration only runs on an
empty account table: delete the test data first. It refuses rather than deleting anything itself.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def require_no_accounts(apps, schema_editor):
    Account = apps.get_model("accounts", "Account")
    count = Account.objects.count()
    if count:
        raise RuntimeError(
            f"{count} account(s) still linked to Supabase Auth. Delete them and their data before this "
            "migration (see system_evolution.md, E-09): they can't sign in once Supabase Auth is gone."
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_seed_mmu_domain"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(require_no_accounts, migrations.RunPython.noop),
        migrations.RemoveField(model_name="account", name="supabase_user_id"),
        migrations.AddField(
            model_name="account",
            name="user",
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="kazi_account",
                to=settings.AUTH_USER_MODEL,
            ),
            preserve_default=False,
        ),
        migrations.CreateModel(
            name="EmailCode",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("purpose", models.CharField(choices=[("sign_up", "Confirm sign-up"), ("password_reset", "Reset password")], max_length=20)),
                ("code_hash", models.CharField(max_length=64)),
                ("expires_at", models.DateTimeField()),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("used_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="email_codes",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "indexes": [models.Index(fields=["user", "purpose", "created_at"], name="emailcode_user_purpose_idx")],
                "constraints": [
                    models.CheckConstraint(condition=models.Q(purpose__in=["sign_up", "password_reset"]), name="emailcode_purpose_valid")
                ],
            },
        ),
    ]
