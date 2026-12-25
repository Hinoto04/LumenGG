# 대전 세션 백업과 삭제

대전 세션(`LumenSimulatorSession`)은 마지막 행동 1시간 뒤 만료된다. 문서 하나가 1MB를 넘어 그대로 두면 하루 80MB쯤 쌓인다
(2026-12-25 운영 DB: 만료된 세션 2,991개, 3.2GB). 만료된 세션을 압축해 구글 드라이브에 올리고, 올라간 것이 확인된 세션만 지운다.

- 코드: `battlelog/session_archive.py`, 명령 `archive_simulator_sessions`·`restore_simulator_session`
- 크기: 약 22분의 1로 줄어든다. 쌓인 세션 전체가 약 140MB, 그 뒤로는 하루 4MB쯤이다(운영 세션 60개로 잰 값).

## 지우는 조건

1. 만료되고 48시간 동안 움직이지 않은 세션만 고른다(`--older-than-hours`).
2. 미해결 제보가 가리키는 세션과 끝나지 않은 대회의 세션은 남긴다.
3. 파일을 다시 풀어 내용을 확인하고, 드라이브가 계산한 MD5가 원본과 같아야 지운다. 하나라도 어긋나면 그 파일의 세션은
   지우지 않고 명령이 실패한다. 다시 돌리면 남은 것부터 이어진다.
4. 백업하는 사이에 움직인 세션은 지우지 않는다.

지운 세션의 "진행 중" 전적은 "중단"으로 닫히고, 쌓인 장면은 리플레이로 압축된다. 끝난 게임의 전적과 리플레이는 그대로다.
지운 대전의 주소는 더 열리지 않는다.

`cleanup_battle_sessions`는 만료된 세션을 **백업 없이** 지우므로, 백업을 쓰는 서버에서는 예약하지 않는다.

## 실행

```bash
cd /home/ubuntu/LumenGG/LumenGG
../.venv/bin/python manage.py archive_simulator_sessions                                     # 세기만 한다
../.venv/bin/python manage.py archive_simulator_sessions --remote gdrive:LumenGG/sessions --apply --keep --limit 20   # 백업만 시험
../.venv/bin/python manage.py archive_simulator_sessions --remote gdrive:LumenGG/sessions --apply                     # 백업하고 지운다
```

처음 한 번 많이 지운 뒤에는 `OPTIMIZE TABLE battlelog_lumensimulatorsession, battlelog_simulatorreplayframe;`을 해야 디스크 공간이
돌아온다(표가 잠기므로 사람이 없을 때 한다).

매일 돌리기(`ubuntu` 계정의 `crontab -e`, 한 줄):

```cron
10 5 * * * cd /home/ubuntu/LumenGG/LumenGG && flock -n /tmp/lumen-session-archive.lock nice -n19 ionice -c3 ../.venv/bin/python manage.py archive_simulator_sessions --remote gdrive:LumenGG/sessions --apply >> logs/session_archive.log 2>&1
```

## 구글 드라이브 연결(처음 한 번)

서버에 rclone을 설치하고(우분투 22.04의 apt 판은 오래되어 [공식 배포판](https://rclone.org/downloads/)을 쓴다) 계정을 연결한다.

1. rclone이 함께 쓰는 기본 클라이언트 ID는 [2026년에 중단될 예정](https://rclone.org/drive/)이므로 직접 만든다.
   Google Cloud Console에서 Google Drive API를 켜고, OAuth 동의 화면(외부)을 만든 뒤 "데스크톱 앱" 클라이언트를 만든다.
   동의 화면은 **앱 게시**까지 눌러야 한다. "테스트" 상태로 두면 연결이 일주일 만에 끊긴다.
2. PC에서 아래를 실행하고, 나온 `http://127.0.0.1:53682/auth?...` 주소를 PC 브라우저로 열어 로그인한다.

   ```bash
   ssh -t -L 53682:localhost:53682 192.168.0.32 "rclone config create gdrive drive scope=drive.file client_id=아이디 client_secret=비밀번호"
   ```

`drive.file` 권한은 rclone이 만든 파일만 볼 수 있다. 드라이브의 다른 파일에는 접근하지 못한다.
백업에는 플레이어 이름과 계정 번호가 들어 있으므로 폴더를 공유하지 않는다.

## 되살리기

드라이브에서 파일을 내려받아 서버에서 실행한다. 같은 번호로 되살아나고 전적·제보·대회 연결도 다시 이어진다.

```bash
../.venv/bin/python manage.py restore_simulator_session 파일.jsonl.xz             # 들어 있는 세션 목록
../.venv/bin/python manage.py restore_simulator_session 파일.jsonl.xz --id 1234   # 하나를 되살린다
```

만료된 세션이라 다음 백업 때 다시 지워진다. 오래 볼 세션은 미해결 제보에 연결해 둔다.
