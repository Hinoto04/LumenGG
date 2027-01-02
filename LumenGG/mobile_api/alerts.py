"""앱의 대회 알림: 푸시 기기 등록과 지금 띄울 알림 목록."""
import re

from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from common.language import normalize_language
from tournament.live_status import LiveStatus, live_tournaments

from . import fcm
from .models import PushDevice

MAX_DEVICES = 10


def _token(request):
    token = request.data.get('token') if isinstance(request.data, dict) else None
    if not isinstance(token, str) or not re.fullmatch(r'[\w:.\-]{20,1000}', token, re.ASCII):
        raise ValidationError('기기 정보를 확인해주세요.')
    return token


@api_view(['POST'])
def register_device(request):
    """이 기기로 대회 알림을 보낸다. 다른 계정이 쓰던 기기면 지금 계정으로 옮긴다."""
    token = _token(request)
    PushDevice.objects.update_or_create(token_hash=PushDevice.hash_token(token), defaults={
        'token': token, 'user': request.user, 'language': normalize_language(request.data.get('language') or 'ko'),
    })
    kept = PushDevice.objects.filter(user=request.user).order_by('-updated_at', '-id').values_list('id', flat=True)[:MAX_DEVICES]
    PushDevice.objects.filter(user=request.user).exclude(id__in=list(kept)).delete()
    return Response({'ok': True, 'push': fcm.configured()})


@api_view(['POST'])
@permission_classes([AllowAny])
def remove_device(request):
    """알림을 끄거나 로그아웃한 기기. 토큰은 그 기기만 알므로 로그인이 풀린 뒤에도 지울 수 있다."""
    PushDevice.objects.filter(token_hash=PushDevice.hash_token(_token(request))).delete()
    return Response({'ok': True})


@api_view(['GET'])
def live(request):
    """내가 참가하거나 주최한 진행 중인 대회의 알림 내용. 앱을 열 때 놓친 푸시를 메운다."""
    language = normalize_language(request.query_params.get('language') or 'ko')
    rows = [LiveStatus(tournament).payload(request.user.id, language) for tournament in live_tournaments(request.user)]
    return Response({'notifications': [row for row in rows if row], 'push': fcm.configured()})
