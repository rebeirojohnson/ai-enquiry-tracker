from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = False
ROOT_URLCONF = 'tracker.urls'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
INSTALLED_APPS = [
    'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'inbox',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': f'django.contrib.auth.password_validation.{validator}'}
    for validator in ('UserAttributeSimilarityValidator', 'MinimumLengthValidator',
                      'CommonPasswordValidator', 'NumericPasswordValidator')
]
USE_TZ = True
TIME_ZONE = 'UTC'
DATA_UPLOAD_MAX_MEMORY_SIZE = 32 * 1024
CSRF_FAILURE_VIEW = 'inbox.views.csrf_failure'
OPENAI_API_KEY = ''
OPENAI_MODEL = 'gpt-4o-mini'
