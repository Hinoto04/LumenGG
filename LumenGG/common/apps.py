from django.apps import AppConfig


class CommonConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'common'
    verbose_name = '회원·사이트'

    def ready(self):
        from . import signals  # noqa: F401
