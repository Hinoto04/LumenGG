"""Firebase Cloud Messaging(HTTP v1) 전송. 서비스 계정 파일이 없으면 꺼져 있다."""
import json
import logging
import threading
import time
from functools import lru_cache

import jwt
import requests
from django.conf import settings

logger = logging.getLogger(__name__)

SCOPE = 'https://www.googleapis.com/auth/firebase.messaging'
TIMEOUT = 10

_guard = threading.Lock()
_access = {'token': '', 'until': 0}


@lru_cache(maxsize=1)
def _account():
    path = getattr(settings, 'FCM_SERVICE_ACCOUNT_FILE', '')
    if not path:
        return None
    try:
        with open(path, encoding='utf-8') as source:
            account = json.load(source)
        return {key: account[key] for key in ('project_id', 'client_email', 'private_key', 'token_uri')}
    except (OSError, ValueError, KeyError):
        logger.exception('Cannot read the FCM service account file')
        return None


def configured():
    return _account() is not None


def _access_token():
    account = _account()
    with _guard:
        now = int(time.time())
        if _access['until'] > now + 60:
            return _access['token']
        assertion = jwt.encode({
            'iss': account['client_email'], 'scope': SCOPE, 'aud': account['token_uri'], 'iat': now, 'exp': now + 3600,
        }, account['private_key'], algorithm='RS256')
        response = requests.post(account['token_uri'], data={
            'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': assertion,
        }, timeout=TIMEOUT)
        response.raise_for_status()
        data = response.json()
        _access.update(token=data['access_token'], until=now + int(data.get('expires_in', 3600)))
        return _access['token']


def send(token, data, *, urgent=False, collapse_key=''):
    """data 메시지 하나를 보낸다. 더는 쓰지 않는 토큰이면 False(지워도 된다)."""
    message = {
        'token': token, 'data': data,
        # 꺼져 있던 휴대폰에는 대회마다 마지막 상태만 전한다.
        'android': {'priority': 'high' if urgent else 'normal', 'ttl': '3600s', 'collapse_key': collapse_key},
    }
    response = requests.post(
        f"https://fcm.googleapis.com/v1/projects/{_account()['project_id']}/messages:send",
        json={'message': message}, headers={'Authorization': f'Bearer {_access_token()}'}, timeout=TIMEOUT,
    )
    if response.status_code == 404:
        return False
    if not response.ok:
        logger.warning('FCM send failed: %s %s', response.status_code, response.text[:300])
    return True
