"""닉네임: 화면에 보이는 이름. 로그인에 쓰는 아이디(``User.username``)와 따로 둔다.

- ``UserData.nickname``에 저장하고, 정하지 않았으면(None) 아이디를 보여 준다. 읽을 때는 언제나 ``user.nickname``을 쓴다
  (``common.models``). 여러 사람을 한꺼번에 보여 주는 조회는 ``select_related('author__data')``처럼 함께 읽는다.
- 대소문자와 관계없이 다른 사람의 닉네임, 그리고 **아이디**와 겹칠 수 없다. 닉네임을 정하지 않은 사람은 아이디로 보이기 때문이다.
- 쓸 수 있는 글자는 아이디와 같고 가운데 공백만 더 허용한다. 꺾쇠·따옴표(HTML)와 괄호(대전 이름 뒤에 붙는 캐릭터)를 막는다.
"""

import re
import unicodedata

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Coalesce

NICKNAME_MAX_LENGTH = 20
ALLOWED = re.compile(r'[\w.@+-]+(?: [\w.@+-]+)*')
# 글자로 분류되지만 화면에는 보이지 않는 한글 채움 문자(NFKC를 거친 뒤의 값)
INVISIBLE = re.compile('[\u115f\u1160]')


class NicknameError(ValueError):
    """화면에 그대로 보일 메시지(한국어 원문)."""


def clean_nickname(value, *, user=None, username=''):
    """저장할 닉네임. 비어 있거나 자기 아이디와 같으면 None(아이디로 표시)이다.

    ``user``: 이미 있는 계정. 가입할 때는 ``username``만 준다.
    """
    nickname = ' '.join(unicodedata.normalize('NFKC', str(value or '')).split())
    if not nickname or nickname == (user.username if user else username):
        return None
    if len(nickname) > NICKNAME_MAX_LENGTH:
        raise NicknameError('닉네임은 20자까지 쓸 수 있습니다.')
    if not ALLOWED.fullmatch(nickname) or INVISIBLE.search(nickname):
        raise NicknameError('닉네임에는 한글·영문·숫자와 공백, _ . - @ + 만 쓸 수 있습니다.')
    others = User.objects.exclude(pk=user.pk) if user and user.pk else User.objects.all()
    if others.filter(Q(username__iexact=nickname) | Q(data__nickname__iexact=nickname)).exists():
        raise NicknameError('이미 쓰고 있는 닉네임입니다.')
    return nickname


def check_username(username):
    """새 아이디가 다른 사람의 닉네임과 같으면 거절한다."""
    if User.objects.filter(data__nickname__iexact=username).exists():
        raise NicknameError('이미 쓰고 있는 이름입니다. 다른 아이디를 입력해주세요.')


def set_nickname(user, value):
    """닉네임을 바꾼다. 빈 값이면 아이디로 돌아간다."""
    from .models import UserData

    nickname = clean_nickname(value, user=user)
    try:
        with transaction.atomic():
            UserData.objects.update_or_create(user=user, defaults={'nickname': nickname})
    except IntegrityError:
        # 두 사람이 같은 닉네임을 동시에 저장했다(유일 제약).
        raise NicknameError('이미 쓰고 있는 닉네임입니다.') from None
    user.refresh_from_db()


def name_q(field, lookup, value):
    """``field``(예: ``'author'``)의 화면에 보이는 이름으로 찾는 조건. 닉네임을 정한 사람은 아이디로 찾을 수 없다.

    계정 자체를 찾을 때는 ``field``가 None이다.
    """
    prefix = f'{field}__' if field else ''
    return Q(**{f'{prefix}data__nickname__{lookup}': value}) | Q(
        **{f'{prefix}data__nickname__isnull': True, f'{prefix}username__{lookup}': value},
    )


def name_expression(field):
    """``values()``로 화면에 보이는 이름을 읽는 식."""
    return Coalesce(F(f'{field}__data__nickname'), F(f'{field}__username'))
