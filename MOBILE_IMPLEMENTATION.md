# Mobile backend rollout and API

## Deployment order

1. Back up the existing MySQL/MariaDB database using the hosting provider's
   snapshot/backup procedure. Check that the backup can be restored. No production
   migrations or deployments are executed by the implementation task.
2. Install `LumenGG/requirements.txt` and apply migrations during the normal
   deployment window. The deck migration assigns distinct UUIDs to existing
   rows. Collection duplicates are archived in `CollectedDuplicateArchive`
   before retaining the largest original PK and adding the uniqueness constraint.
3. Generate the first catalog once, then start the publisher, HTTP/ASGI servers,
   Redis and event flusher. Keep the existing TLS reverse proxy in front of Nginx.
4. Check the manifest/file endpoints, log in from a preview build, and share a
   calculator between a web viewer and the app. Distribute internal builds before
   store release.

```powershell
cd LumenGG
../.venv/Scripts/python.exe -m pip install -r requirements.txt
../.venv/Scripts/python.exe manage.py migrate
../.venv/Scripts/python.exe manage.py publish_mobile_catalog
# For Docker deployment (a Docker engine is required):
docker compose build
docker compose run --rm server python manage.py migrate
docker compose run --rm server python manage.py collectstatic --noinput
docker compose run --rm server python manage.py publish_mobile_catalog
docker compose up -d
```

Use either host-managed processes or Docker, not both publishers. Existing
database credentials remain in the untracked `SECRET_KEYS.py`. Containers share
the catalog volume and mount existing media under the configured Linux media
path; adapt the host media mount to the existing deployment's source directory.
Docker exposes Redis only within the compose network. Nginx routes `/ws/` to
Daphne and HTTP to Gunicorn. External HTTPS termination remains a deployment
prerequisite; do not use plain HTTP for production account credentials.
On Linux, ensure the existing media/static bind mounts are readable/writable by
the container application UID (10001). Secrets and generated catalogs/media are
excluded from the image build context and supplied as runtime mounts.

## Catalog publishing and recovery

`publish_mobile_catalog --watch` scans every 60 seconds with a shared-volume
process lock. Each scan clears process-local translation caches and reads public
tables in a consistent transaction (repeatable read on MySQL). It validates
references, exports an immutable SQLite snapshot, then atomically updates the
active release row. No content change means no release. Publisher failures keep
the prior release and emit `mobile_catalog_publication_failed` logs.

Images on the existing media volume are hashed when size/mtime changes. For
approved image hosts, remote sources use conditional HTTP and content hashes.
Only configured image hosts are fetched; redirects and oversized/non-image
responses fail publication rather than silently publishing stale images.
Published images have immutable hash-based URLs. Preserve release files and
image files when restoring the publisher volume.

Environment settings:

- `LUMENGG_MOBILE_CATALOG_ROOT`: persistent writable catalog directory.
- `LUMENGG_MOBILE_FETCH_IMAGES`: defaults to true; false is for isolated tests.
- `LUMENGG_REDIS_URL`: shared Channels Redis URL.
- `LUMENGG_BATTLELOG_REDIS_URL`: calculator event-buffer Redis URL.

For a rollback, stop the publisher first (otherwise it republishes the current
source), reactivate a previously validated version, correct source data, then
restart the publisher:

```powershell
docker compose stop catalog-publisher
docker compose run --rm server python manage.py publish_mobile_catalog --activate <release_version>
docker compose up -d catalog-publisher
```

After rollback, older immutable files remain downloadable. Compatibility queries
choose a release supported by the client's schema and minimum app version.
Data-schema/renderer changes require a compatible app release; ordinary data
changes use the publisher. Monitor publisher last-success logs, sync rejection
responses and ASGI/WebSocket connection errors through existing deployment logs.

## HTTP API: `/api/mobile/v1`

Mobile 1.0.5 makes decks read-only in the app. `GET /decks?scope=public&q=...&character_id=...&page=1`
returns public, non-deleted decks in pages of 30; `scope=mine` requires authentication
and includes the owner's private/unlisted decks. `GET /decks/<id>` allows public
or unlisted decks and the owner's private decks. Other private/deleted decks return
404. These endpoints reject POST/PUT/PATCH/DELETE and need no new migration.
The legacy sync contract remains for existing clients; 1.0.5 only submits collection
operations and archives previous unsent deck changes locally. Deploy these new
read endpoints before distributing 1.0.5. Decks already in the account snapshot
and previously viewed decks can still be opened offline.

Deck bookmarks and collection categories (added after 1.3.2, migration
`collection.0012_collected_category`):

- `PUT /decks/<id>/bookmark` with `{"bookmarked": true|false}` sets (not toggles)
  the signed-in user's bookmark on a visible deck and returns `bookmarked` and
  `bookmark_count`. It shares `DeckLike.bookmark` with the web toggle.
- `GET /decks?bookmarked=1` requires authentication. With `scope=public` it lists
  the user's bookmarked public/unlisted decks plus their own; with `scope=mine`
  only their own. List and detail rows add `bookmarked` for signed-in users.
- The sync snapshot adds `deck_bookmarks` (deck IDs) and each collection row adds
  `category` (0 = none, 1–5 = heart color). Collection upserts may send `category`;
  older apps omit it and the stored category is kept.

Authentication uses `Authorization: Bearer <access>` with 5-minute access and
14-day rotating refresh tokens. Password changes revoke existing tokens.

| Method / path | Request / response |
| --- | --- |
| POST `/auth/login` | `username`, `password` → `access`, `refresh` |
| POST `/auth/refresh` | `refresh` → new `access`, `refresh`; old refresh is blacklisted |
| POST `/auth/signup` | `username`, `password`, `email` → tokens |
| POST `/auth/logout` | current account's `refresh` → revoke refresh |
| DELETE `/auth/account` | confirmed `password` → delete existing account |
| GET `/catalog/manifest` | `client_version=1.0.0&schema_version=1` → revision, SHA-256, size, relative download URL; supports ETag/304 |
| GET `/catalog/files/{version}` | immutable public SQLite file |
| GET `/catalog/images/{hash}.{extension}` | immutable public image |
| GET `/sync` | account snapshot |
| POST `/sync` | up to 100 immutable operations → receipts and account snapshot |
| POST `/calculators/` | `player1_character`, `player2_character`, optional player names → view/control tokens and state |
| GET `/calculators/{view_token}/state` | public viewer state; optional `language=ko/en/ja` |
| GET `/calculators/{view_token}/events` | calculator history |
| POST `/calculators/{view_token}/action` | action UUID, expected version, action payload; control header required |

Sync operation example:

```json
{
  "operations": [
    {
      "operation_id": "708e168b-b954-4623-a1f4-a54da6c9cc41",
      "entity": "collection",
      "entity_id": 123,
      "action": "upsert",
      "data": {"amount": 4}
    }
  ]
}
```

Deck operations use `entity="deck"`, a UUID `entity_id`, and `upsert`/`delete`.
The full deck payload contains `name`, `character_id`, `visibility`, optional
`description`/`keyword`/`tags`, and `cards` with `card_id`/`count`/`hand`/`side`.
The server keeps stable numeric DB IDs and derives the existing deck version.
Locked decks reject changes. A repeated operation ID returns its original
receipt; reusing an ID with another payload returns 400. Invalid individual
operations return `ok=false` while valid operations in the batch still apply.
Deletes are soft and participate in arrival order. A server receipt never uses
the client clock. Legacy web writes are serialized with app batches per account.

Calculator actions use `X-Calculator-Control` in HTTP. WebSocket clients connect
to `/ws/mobile/v1/calculators/{view_token}/`, then send `type="authenticate"`
with `control_token` and `language`. Actions use `type="action"`, `request_id`
and `payload` containing `action_id`, `expected_version` and the existing
HP/FP/passive/timer action fields. The server deduplicates action UUIDs, serializes
session mutations and broadcasts to both mobile and existing web subscribers.
An outdated version returns 409 plus the latest state. Viewer responses do not
contain control URLs/tokens or executable passive HTML/JavaScript.

## Checks

```powershell
../.venv/Scripts/python.exe manage.py check --settings=LumenGG.test_settings
../.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=LumenGG.test_settings
../.venv/Scripts/python.exe manage.py test mobile_api --settings=LumenGG.test_settings --noinput
```

The repository's full isolated tests additionally require the pinned rulebook
PDF at the path already specified by `battlelog.game.spec`. MariaDB checks use
the existing `compose.test.yml` and `test.ps1 -Database mariadb` workflow; never
use production DB credentials as a disposable test account.

The pinned Expo SDK still inherits npm audit advisories in its build tooling
(including braces/node-forge/xcode). The Markdown runtime is overridden to a
patched current version. Recheck advisories and compatible SDK patches before
store submission; do not apply npm's suggested downgrade of Expo/React Native.


## Participant tournament API (mobile 1.0.7)

All tournament endpoints require an active JWT account. The list is membership
scoped, including unlisted tournaments, and match access is restricted to the
signed-in player's own pairing (operator status alone is insufficient).

- GET /api/mobile/v1/tournaments: account's tournament entries.
- GET /api/mobile/v1/tournaments/<id>: own matches and submitted deck references.
- POST /api/mobile/v1/tournaments/<id>/matches/<match>/calculator: reuse/create
  the web BattleSession; returns view_token and participant-specific native state.
- POST /api/mobile/v1/tournaments/<id>/matches/<match>/report: winner p1/p2/draw,
  player1_score and player2_score as nonnegative integers. Uses shared web score
  validation. Identical reported results return success; conflicting changes
  return 409. Closed rounds and BYE submissions are rejected.

Existing mobile calculator state/action/events endpoints also accept JWT-owned
Tournament sessions. The WebSocket starts with authentication_required and
receives access_token in authenticate, never in a URL. JWT validity and current
membership are rechecked for state/actions/broadcasts; invalid/expired JWTs close
4401, nonparticipants close 4403. No tournament control token/control URL is
returned. The client refreshes near-expiry tokens, reauthenticates on reconnect,
and uses authenticated HTTP reconciliation for uncertain action outcomes.

report_set is a standalone action (never allowed inside batch), uses the existing
bilateral confirmation service, and is idempotent by actor + action UUID. Round
timeout disables resource actions but still permits a decided set confirmation.
The server enforces own-side/submitted-deck character choices, match status and
round status. Manual reports serialize with calculator confirmation; round
completion takes a round lock so simultaneous table finishes see prior commits.

Deploy backend/ASGI first and then app version 1.0.7 / Android code 8. This change
reuses existing tournament/BattleSession/CalculatorReceipt tables and introduces
no migration. It does not create/join/administer tournaments from the native app.

## 대회 둘러보기·참가 신청·운영자 도구 (앱 1.6.0)

위 참가자 API의 응답은 이미 배포된 앱을 위해 그대로 두고 경로를 더했다(`mobile_api/tournament_ops.py`).
판단은 웹 대회 화면과 같은 함수를 쓴다(참가 저장·결과 입력·서든 데스는 `tournament/operations.py`로 옮겨 웹과 함께 쓴다).

- GET `tournaments/browse?scope=&status=&q=&page=`: 웹 목록과 같은 범위(공개 + 내가 운영·참가). `scope=operating`은 내가 운영하는 대회. 로그인 없이도 된다.
- GET `tournaments/join-code/<code>`: 일부 공개 대회를 참가 코드로 찾는다(없으면 400).
- GET `tournaments/<id>/overview`: 대회 정보·설정·순위·라운드 표·내 참가 정보(`me`, `my_matches`는 예전 `matches`와 같은 모양)·운영자 도구(`operator`, 운영자에게만). 웹 상세처럼 id를 알면 누구나 본다. 덱 리스트는 대회 종료 후 또는 운영자에게만.
- POST `tournaments/<id>/join`: `display_name`, `join_code`(일부 공개 대회 첫 참가), `deck_ids`(순서대로). 웹 참가 양식(`TournamentJoinForm`)으로 검증하고 남의 공개 덱은 참가용으로 복사한다. 오류는 400 `{detail, errors}`.
- POST `tournaments/<id>/drop`: 참가 접수 중에만.
- 운영자: POST `tournaments/<id>/rounds`(웹 라운드 시작 양식, 빈 값은 대회 설정), `rounds/<round>/sudden-death`, `matches/<match>/result`(웹 `reportMatchV2`와 같은 권한 — 운영자는 라운드가 끝나기 전까지 수정 가능), `finish`, `matches/<match>/watch`(온라인 대회 관전 WebView 주소, `reveal: false`면 카드 비공개).
- 조작 응답은 최신 `tournament`(overview)를 함께 준다.

새 앱이 예전 서버를 만나 overview가 404면 참가자 상세로 대신 채운다(`legacyOverview`). 마이그레이션은 없다.

## 웹과 기능 맞추기: 난이도·관전·리플레이·콤보 루트·대회 운영 (2026-12)

- AI 난이도: `simulator/sessions` 본문 `ai_difficulty`(`auto|easy|normal|hard`, 없으면 auto).
- GET `simulator/quick/status`에 `live`(관전할 수 있는 게임 수), GET `simulator/watch/random`: 랜덤 관전 WebView 주소. 없으면 404.
- GET `simulator/replays/saved`(로그인), `simulator/replays/public?q=&kind=&offset=`: 저장·공개 리플레이.
- 로그인 다리: 대전 화면 WebView에는 로그인이 없다. 앱이 `window.LumenAppBridge = {version, signedIn}`을 넣고, 페이지(`play/src/net/account.ts`)가 `postMessage`로 요청을 맡기면 앱(`mobile/src/play-bridge.ts`)이 허용 목록에 있는 것만 JWT로 보내 `lumen-app-reply` 이벤트로 답한다. 토큰은 페이지에 넘기지 않는다. 다리가 없는 브라우저·예전 앱은 직접 요청한다.
- 그림 다리: 앱이 `images: true`를 알리면 페이지(`play/src/net/appImages.ts`)가 `images.hinoto.kr` 그림을 직접 받지 않고 `image-request`(주소, 카드 번호, 크기)로 앱에 부탁한다. 앱(`mobile/src/play-images.ts`)은 카탈로그에서 같은 카드의 저장된 파일을 찾아 base64로 `lumen-app-image` 이벤트로 답하고, 없으면 그림 서버에서 한 번 받아 저장한다. 작은 그림은 카드 목록과 같은 파일을 쓰고, 중간·원본은 300MB 한도로 오래 안 쓴 것부터 지운다. 12초 안에 답이 없거나 앱이 못 구하면 페이지가 직접 받는다. 휴대폰·태블릿(`pointer: coarse`)에서는 원본(한 장 700KB쯤)을 미리 받지 않고 카드를 확대할 때만 받는다.
- 다리로 부르는 API: `simulator/combo-routes`, `simulator/combo-routes/<id>`, `simulator/replays/<token>/account|save|unsave`. 웹 뷰(`play_views.py`)를 JWT 계정으로 그대로 부른다.
- 콤보 루트 목록은 `/battlelog/play/?combos=1`(`play/src/ComboPage.tsx`)을 WebView로 연다.
- 대회 운영자: POST `tournaments/<id>/third-place`, `tournaments/<id>/participants/<participant>/kick`. overview의 `operator.third_place`(더할 수 있는 대진), `operator.kickable`(시작 전 참가자), 경기의 `third_place`.
- 앱보다 서버(대전 클라이언트 번들 포함)를 먼저 배포한다.

## 룰북·카드 온라인 정보·캐릭터·대회 통계 (2026-12-26)

카드·Q&A 본문은 오프라인 카탈로그로 보이고, 서버에서만 알 수 있는 것은 `mobile_api/encyclopedia.py`가 준다.
모두 웹 화면과 같은 함수를 쓴다. 조회는 로그인 없이 되고 `?language=ko|en|ja`를 받는다. 마이그레이션은 없다.

- GET `cards/<id>/info`: 채용률(`adoption`)과 관련 규칙(`rules`). GET `qna/<id>/info`: 관련 규칙과 실험실 탭(`lab_tab`).
- GET `rule-links/<page>`: 화면별 규칙 링크(deck, regulations, tournament_list, tournament_detail, calculator, simulator).
- GET `characters/<id>`: 성향·특징·중요한 카드·패시브·스킨·토큰·코멘트(발매된 캐릭터만). POST `characters/<id>/comment`: 내 코멘트 쓰기·고치기(로그인 필요, 점수 0~10, null은 미평가).
- GET `tournaments/stats?tag=`: 대회 통계. 볼 수 있는 대회만 센다.

룰북은 도해와 규칙 실험실이 있어 앱의 `/rules` 화면이 사이트의 `/rules/`를 WebView로 연다(`?lang=`으로 앱 언어를 알림). 안의 카드·Q&A 링크는 앱 화면으로 연다.
관련 규칙·채용률은 받지 못하면 그 구역만 숨긴다. 관련 카드는 카탈로그의 태그로 앱이 계산한다.
