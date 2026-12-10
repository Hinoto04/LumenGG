"""AI 연구 대전(audit_simulator_ai)을 PyPy로 돌릴 때 쓰는 설정.

테스트 설정에서 대전에 필요 없고 PyPy에 설치되지 않는 것만 뺀다.

- ``daphne``(웹소켓 서버): PyPy에서 빌드되지 않는다.
- URL 설정: 관리 명령의 시스템 점검이 URL을 읽으면 화면 모듈이 Pillow를 불러오는데, Pillow는 PyPy용 휠이 없다.
  그래서 이 모듈 자체를 빈 URL 설정으로 쓴다.

``scripts/ai_research/profile_ab.py``가 PyPy로 대전을 돌릴 때 이 설정을 준다.
"""

from .test_settings import *  # noqa: F403

INSTALLED_APPS = [app for app in INSTALLED_APPS if app != 'daphne']  # noqa: F405
ROOT_URLCONF = __name__
urlpatterns = []
