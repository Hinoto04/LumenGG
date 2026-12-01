"""계정별 시뮬레이터 설정(대전 메뉴). 로그인한 플레이어만 쓸 수 있다.

앱 WebView처럼 로그인 없이 좌석 토큰으로 들어온 플레이어는, 대전을 시작할 때 세션 문서에 남긴
자리 계정(``seat_users``)의 설정을 쓴다. 자리 계정도 없으면(비로그인으로 시작한 대전) 쓸 수 없다.

- ``auto_activate``: 자동 발동 기술. 임의 효과 하나만 발동 선택에 떴을 때 이 이름의 카드는
  묻지 않고 "발동"을 고른다(클라이언트 ``play/src/autoActivate.ts``). 강제 효과는 원래 스스로 발동한다.
"""

AUTO_ACTIVATE_LIMIT = 100
NAME_LIMIT = 60


def normalize_auto_activate(value):
    """줄바꿈으로 이은 문자열이나 목록 → 앞뒤 공백을 지우고 빈 줄·중복을 뺀 이름 목록."""
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, (list, tuple)):
        raise ValueError('자동 발동 기술 목록이 올바르지 않습니다.')
    names = []
    for item in value:
        name = str(item or '').strip()[:NAME_LIMIT]
        if name and name not in names:
            names.append(name)
    if len(names) > AUTO_ACTIVATE_LIMIT:
        raise ValueError(f'자동 발동 기술은 {AUTO_ACTIVATE_LIMIT}개까지 적을 수 있습니다.')
    return names


def settings_view(row):
    data = (row.settings if row else None) or {}
    return {'auto_activate': list(data.get('auto_activate') or [])}


def load_settings(user):
    from .models import SimulatorPlayerSettings

    return settings_view(SimulatorPlayerSettings.objects.filter(user=user).first())


def save_settings(user, update):
    """``update``에 있는 항목만 바꾼다. 바꾼 뒤의 설정을 돌려준다."""
    from .models import SimulatorPlayerSettings

    if not isinstance(update, dict):
        raise ValueError('설정 형식이 올바르지 않습니다.')
    row, _ = SimulatorPlayerSettings.objects.get_or_create(user=user)
    data = dict(row.settings or {})
    if 'auto_activate' in update:
        data['auto_activate'] = normalize_auto_activate(update['auto_activate'])
    row.settings = data
    row.save()
    return settings_view(row)
