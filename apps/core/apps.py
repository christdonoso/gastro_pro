from django.apps import AppConfig


class Config(AppConfig):
    name = 'apps.core'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from django.utils.autoreload import autoreload_started
        autoreload_started.connect(watch_static, dispatch_uid='watch_static')


def watch_static(sender, **kwargs):
    """En desarrollo, cambiar JS o CSS reinicia runserver y renueva la versión de los archivos."""
    from django.conf import settings
    for pattern in ('**/*.js', '**/*.css'):
        sender.watch_dir(settings.BASE_DIR / 'static', pattern)
