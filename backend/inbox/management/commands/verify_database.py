from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection


class Command(BaseCommand):
    help = 'Check PostgreSQL database, login role, and TLS before migrating.'

    def add_arguments(self, parser):
        parser.add_argument('--database-name', required=True)
        parser.add_argument('--role', required=True)
        parser.add_argument('--allow-insecure-dev', action='store_true')

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('Expected PostgreSQL.')
        strict = not options['allow_insecure_dev'] or options['database_name'] == 'ai-enquiry-db'
        if strict and connection.settings_dict['OPTIONS'].get('sslmode') != 'verify-full':
            raise CommandError('Expected sslmode=verify-full.')
        try:
            with connection.cursor() as cursor:
                cursor.execute('''
                    SELECT current_database(), current_user, session_user,
                           r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls OR r.rolreplication,
                           EXISTS (SELECT 1 FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl)
                    FROM pg_roles r WHERE r.rolname = current_user
                ''')
                database, active_role, login_role, privileged, tls = cursor.fetchone()
        except DatabaseError:
            raise CommandError('Database connection or verification failed. Check DNS, allowlist, role and TLS.') from None
        if database != options['database_name'] or active_role != options['role'] or login_role != active_role:
            raise CommandError('Database or login role does not match the expected target.')
        if privileged or (strict and not tls):
            raise CommandError('Role is too privileged or the connection is not using TLS.')
        self.stdout.write(self.style.SUCCESS('Database name, login role and configured TLS policy verified.'))
