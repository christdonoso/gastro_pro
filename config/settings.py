"""Configuración. Todo lo que cambia entre equipos vive en el archivo .env (ver README)."""
import hashlib
import os
import secrets
import socket
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / '.env'
if not ENV_FILE.exists():
    ENV_FILE.write_text(f'SECRET_KEY={secrets.token_urlsafe(50)}\nDEBUG=1\n')
    ENV_FILE.chmod(0o600)
load_dotenv(ENV_FILE)

SECRET_KEY = os.environ['SECRET_KEY']
DEBUG = os.environ.get('DEBUG', '0') == '1'


def local_ip():
    """IP de este equipo en la red local, para que tablets y celulares puedan entrar."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(('10.255.255.255', 1))  # UDP: no envía datos, solo resuelve la interfaz
        return probe.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        probe.close()


ALLOWED_HOSTS = [h for h in os.environ.get('ALLOWED_HOSTS', '').split(',') if h]
if DEBUG:
    ALLOWED_HOSTS += ['localhost', '127.0.0.1', '.local', local_ip()]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',') if o]

INSTALLED_APPS = [
    'django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes',
    'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles',
    'apps.core', 'apps.menu', 'apps.stock', 'apps.salon', 'apps.sales',
    'apps.purchasing', 'apps.team', 'apps.crm', 'apps.finance',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.gzip.GZipMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'], 'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
    ]},
}]
# WAL permite leer mientras se escribe; IMMEDIATE evita bloqueos cruzados entre garzones.
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': BASE_DIR / os.environ.get('DB_FILE', 'db.sqlite3'),
    'OPTIONS': {
        'timeout': 15, 'transaction_mode': 'IMMEDIATE',
        'init_command': 'PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA cache_size=-16000;',
    },
}}
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
]
LANGUAGE_CODE = 'es-cl'
TIME_ZONE = 'America/Santiago'
USE_I18N = USE_TZ = True


def static_version(folder):
    """Huella de JS y CSS. Va en la URL para que el navegador nunca mezcle módulos de dos versiones."""
    digest = hashlib.sha256()
    for file in sorted(p for p in folder.rglob('*') if p.suffix in ('.js', '.css')):
        digest.update(str(file.relative_to(folder)).encode() + file.read_bytes())
    return digest.hexdigest()[:10]


VERSION = static_version(BASE_DIR / 'static')
STATIC_URL, STATICFILES_DIRS, STATIC_ROOT = f'/static/{VERSION}/', [BASE_DIR / 'static'], BASE_DIR / 'staticfiles' / VERSION
MEDIA_URL, MEDIA_ROOT = '/media/', BASE_DIR / 'media'
LOGIN_URL, LOGIN_REDIRECT_URL, LOGOUT_REDIRECT_URL = '/entrar/', '/', '/entrar/'
SESSION_COOKIE_AGE = 60 * 60 * 14  # un turno largo
SESSION_COOKIE_HTTPONLY = True
if not DEBUG and os.environ.get('HTTPS', '1') == '1':
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
if 'test' in sys.argv:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']  # solo acelera las pruebas
