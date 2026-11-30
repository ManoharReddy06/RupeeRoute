import os
import tempfile
from django.apps import apps
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.core.management.color import no_style
from django.db import connections, transaction
from expenses.models import (
    LoanRecord,
    Notification,
    PersonalExpense,
    SharedExpense,
    SharingGroup,
    SharingGroupMembership,
    UserProfile,
)


class Command(BaseCommand):
    help = 'One-time data migration from SOURCE_DATABASE_URL into the default database when target is empty.'

    def handle(self, *args, **options):
        if 'source' not in connections.databases:
            self.stdout.write('No SOURCE_DATABASE_URL set; skipping source DB import.')
            return

        default_cfg = connections.databases.get('default', {})
        source_cfg = connections.databases.get('source', {})
        if (
            default_cfg.get('ENGINE') == source_cfg.get('ENGINE')
            and default_cfg.get('HOST') == source_cfg.get('HOST')
            and default_cfg.get('NAME') == source_cfg.get('NAME')
        ):
            self.stdout.write('SOURCE_DATABASE_URL matches default database; skipping.')
            return

        has_non_admin_user = User.objects.using('default').exclude(username='admin').exists()
        has_app_data = (
            PersonalExpense.objects.using('default').exists()
            or SharingGroup.objects.using('default').exists()
            or LoanRecord.objects.using('default').exists()
            or Notification.objects.using('default').exists()
        )
        if has_non_admin_user or has_app_data:
            self.stdout.write('Target database already contains data; skipping source import.')
            return

        source_user_count = User.objects.using('source').count()
        if source_user_count == 0:
            self.stdout.write('Source database has no users; skipping source import.')
            return

        self.stdout.write(f'Migrating {source_user_count} user(s) and app data from SOURCE_DATABASE_URL...')
        with tempfile.NamedTemporaryFile(mode='w+', suffix='.json', delete=False, encoding='utf-8') as tmp:
            dump_path = tmp.name

        try:
            call_command(
                'dumpdata',
                'auth.group',
                'auth.user',
                'expenses',
                database='source',
                use_natural_foreign_keys=True,
                output=dump_path,
            )

            with transaction.atomic(using='default'):
                # Remove auto-seeded placeholder admin if target was only initialized with admin
                User.objects.using('default').filter(username='admin').delete()
                call_command('loaddata', dump_path, database='default')

                default_conn = connections['default']
                models_to_reset = [
                    Group,
                    User,
                    UserProfile,
                    PersonalExpense,
                    SharingGroup,
                    SharingGroupMembership,
                    SharedExpense,
                    LoanRecord,
                    Notification,
                    *apps.get_app_config('expenses').get_models(),
                ]
                seen = []
                for model in models_to_reset:
                    if model not in seen:
                        seen.append(model)
                sequence_sql = default_conn.ops.sequence_reset_sql(no_style(), seen)
                if sequence_sql:
                    with default_conn.cursor() as cursor:
                        for sql in sequence_sql:
                            cursor.execute(sql)
        finally:
            if os.path.exists(dump_path):
                os.remove(dump_path)

        migrated_users = User.objects.using('default').count()
        self.stdout.write(
            self.style.SUCCESS(f'Successfully migrated {migrated_users} user(s) and all expense data to default database.')
        )
