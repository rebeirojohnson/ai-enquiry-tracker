import os

from .common import *


def csv_env(name, default=''):
    return [item.strip() for item in os.getenv(name, default).split(',') if item.strip()]


SECRET_KEY = os.environ['DJANGO_SECRET_KEY']
ALLOWED_HOSTS = csv_env('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1')
CSRF_TRUSTED_ORIGINS = csv_env('DJANGO_CSRF_TRUSTED_ORIGINS')
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE = os.getenv('DJANGO_SECURE_COOKIES') == 'true'
CSRF_COOKIE_HTTPONLY = True
# API is only reachable through the web container, which overwrites this header.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY', '')
OPENAI_MODEL = os.getenv('OPENAI_MODEL', 'gpt-4o-mini')

sslmode = os.getenv('POSTGRES_SSLMODE', 'verify-full')
options = {'sslmode': sslmode, 'connect_timeout': 5, 'application_name': 'ai-enquiry-tracker'}
if sslmode in ('verify-ca', 'verify-full'):
    options['sslrootcert'] = os.getenv('POSTGRES_SSLROOTCERT', 'system')

DATABASES = {'default': {
    'ENGINE': 'django.db.backends.postgresql',
    'NAME': os.environ['POSTGRES_DB'],
    'USER': os.environ['POSTGRES_USER'],
    'PASSWORD': os.environ['POSTGRES_PASSWORD'],
    'HOST': os.environ['POSTGRES_HOST'],
    'PORT': os.getenv('POSTGRES_PORT', '5432'),
    'OPTIONS': options,
}}
