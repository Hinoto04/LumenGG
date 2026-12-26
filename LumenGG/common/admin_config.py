"""``django.contrib.admin`` 대신 등록하는 앱 설정. 기본 관리자 사이트를 ``LumenAdminSite``로 바꾼다."""
from django.contrib.admin.apps import AdminConfig


class LumenAdminConfig(AdminConfig):
    default_site = 'common.admin_site.LumenAdminSite'
