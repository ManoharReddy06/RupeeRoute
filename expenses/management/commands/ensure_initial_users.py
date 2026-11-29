from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from expenses.models import UserProfile


class Command(BaseCommand):
    help = 'Creates the default demo/admin user only when the database has no users yet.'

    def handle(self, *args, **options):
        if User.objects.exists():
            self.stdout.write('Users already exist; skipping initial demo user creation.')
            return

        admin_user = User.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='admin123',
        )
        UserProfile.objects.get_or_create(user=admin_user, defaults={'is_profile_setup': False})
        self.stdout.write(self.style.SUCCESS('Created initial demo superuser (admin).'))
