# 대회 알림 (앱)

참가자와 주최자가 앱을 열지 않고도 대회 진행을 알림으로 본다. 안드로이드 전용이고, 1.12.0 다음 앱 버전부터 들어간다.

## 보이는 것

대회마다 알림이 두 개다.

- **진행 상황**(소리 없음, 계속 떠 있음): 라운드, 내 테이블과 상대, 남은 시간, 남은 매치 수와 테이블 목록(최대 8개), 온라인 대회면 내 경기의 게임 번호와 세트 점수.
  남은 시간은 휴대폰이 직접 센다. 밀어서 지우면 다음 소식이 올 때까지 다시 뜨지 않는다.
  Android 16부터는 맨 위에 고정되고 상태 표시줄에 남은 시간이 나온다. 그 모양은 본문이 세 줄까지라, 남은 매치가 많으면 펼쳐서 전부 볼 수 있는 보통 알림으로 뜬다.
- **소식**(소리): 라운드 시작(내 경기·부전승), 온라인 대회의 2게임 이후 시작, 라운드 종료, 대회 종료. 같은 소식은 한 번만 울리고 15분 뒤 사라진다.
  대회 종료 소식은 푸시로만 온다.

버튼: 참가자는 "대전 입장"(온라인) 또는 "경기 계산기"(오프라인), 주최자는 "라운드 보기", 라운드가 끝나면 "다음 라운드 시작"(운영 탭이 열린다).

받는 사람은 참가 중인 사람과 대회를 만든 사람이다. 스태프에게는 보내지 않는다. 마지막 라운드가 끝난 지 12시간이 지난 대회는 띄우지 않는다.
라운드 시간이 끝나는 순간의 소리 알림은 없다(카운트다운이 음수로 넘어간다).

## 흐름

1. 대회·라운드·매치가 저장된다(웹, 앱, 계산기, 시뮬레이터, 관리자 화면) → `mobile_api/signals.py`
2. 커밋 뒤 1초 동안 모아 스레드에서 보낸다 → `mobile_api/push.py`, `mobile_api/fcm.py`
3. 내용은 `tournament/live_status.py`가 사람·언어마다 만든다(값은 모두 문자열)
4. 앱의 `mobile/modules/tournament-alerts`(Kotlin)가 꺼져 있어도 받아서 알림을 고친다
5. 앱을 열면 `GET /tournaments/live`로 다시 맞춘다(`mobile/src/tournament-alerts.tsx`). 푸시를 쓸 수 없으면 앱을 보는 동안 30초마다 묻는다

버튼은 `lumendb:///tournament/<id>?enter=<매치>` 또는 `?section=rounds|operator|standings`로 연다.
시스템이 앱을 끝낸 뒤에 눌러도 그 화면이 열리도록 `mobile/plugins/with-relaunch-links.js`가 MainActivity에 `setIntent`를 넣는다.

| API (`/api/mobile/v1`) | 내용 |
|---|---|
| `GET /tournaments/live?language=` | 지금 띄울 알림 목록과 푸시 사용 여부(`push`) |
| `POST /push/devices` `{token, language}` | 기기 등록(계정당 최근 10대) |
| `POST /push/devices/remove` `{token}` | 기기 해제(로그인 없이도 된다) |

## Firebase 설정 (한 번만)

설정하지 않아도 앱과 서버는 정상으로 돌지만, **앱이 꺼져 있을 때는 알림이 오지 않는다.**

1. [Firebase 콘솔](https://console.firebase.google.com)에서 프로젝트를 만든다(무료 요금제로 충분하고, 애널리틱스는 필요 없다).
2. Android 앱을 추가한다. 패키지 이름은 `kr.hinoto.lumen`.
3. `google-services.json`을 받아 `mobile/google-services.json`에 둔다. 커밋되지 않는다.
4. 프로젝트 설정 → 서비스 계정 → "새 비공개 키 생성"으로 받은 JSON을 라이브 서버의 저장소 밖에 두고, 서비스 계정만 읽을 수 있게 한다.
   **이 파일은 비밀 키다. 저장소나 대화에 올리지 않는다.**
5. 라이브 서버 `SECRET_KEYS.py`에 경로를 적는다: `FCM_SERVICE_ACCOUNT_FILE = '/home/ubuntu/…/lumen-fcm.json'`
   로컬의 `SECRET_KEYS.py`에는 적지 않는다(개발 중에 실제 참가자에게 알림이 갈 수 있다).
6. `migrate mobile_api 0002` 뒤 서비스를 재시작하고, 앱을 새로 빌드해 올린다.
7. Play Console의 데이터 보안 양식에 "기기 또는 기타 ID"(알림용, 선택)를 더한다.

테스트: `manage.py test mobile_api.test_alerts --settings=LumenGG.test_settings`
