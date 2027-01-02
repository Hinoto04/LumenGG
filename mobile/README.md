# LumenDB mobile

Android/iOS app built with Expo SDK 57, React Native and TypeScript. It contains
the five database features, a bundled public catalog, account-scoped offline
storage, and local/shared calculators. The included seed contains 455 cards,
19 characters, 35 packs, 1,802 collection items and 487 Q&A entries.

The start screen uses a two-column/four-row menu: Calculator/Simulator,
Cards/Decks, Collection/QNA and Tournaments/Utilities. Utilities collects
miscellaneous tools and My page; Lumen Party lives there but stays hidden until
`PARTY_PUBLIC` in `app/utilities.tsx` is enabled. Feature screens return to this
menu through stack navigation; there is no bottom tab bar.
Card search has icon-only sort and display controls at the right end of the
filter row. Display cycles directly
between a card grid and detailed rows. The sort popover supports card number,
localized name, speed, damage, hit/counter/guard values, and first release date;
missing/non-numeric values stay at the end. Both preferences persist locally.

Filters open a full-screen editor. Character, card type and attack-height
categories each use one horizontally scrolling option row. Speed and damage
ranges have named minimum/maximum fields. Edits stay in a draft until the fixed
bottom Apply button is pressed; Cancel leaves the previous filters intact. Apply
stays above the keyboard, and invalid/reversed numeric ranges cannot be applied.

Collection uses the same full-screen filter sheet for pack, character, rarity,
item type and unowned items. Its footer previews the matching item count and
applies the draft only on confirmation. Card detail shows printing groups with
pack name, printing number, rarities, release date, item type and thumbnail.
Reprints and skins retain separate rows; missing pack/printing data has an
explicit empty-state label. These features read the offline catalog.

Calculator opens in landscape; other routes use portrait. Its three columns
follow the web calculator: player HP/FP panels on either side, timer and common
actions in the center, and independently scrolling passive controls below HP.
Tap an HP value for custom damage. Settings, sharing and history use landscape
dialogs. HP undo retains the existing web behavior; FP reset is separate.

HP controls show a signed pending total and commit after 900 ms without another
tap on that player. Both players have independent deadlines; shared sends are
serialized. Local pending changes flush on background/navigation, and shared
pending changes are discarded on disconnect. HP undo first cancels an unsent
total. The bar uses the web's initial-HP ratio/hue scale and a proportional fill.
FP + is above the value and − below it. Passive switches contain their activation
name and use gold/dark backgrounds; counters are centered. Tao puts Yang/Yin in
one row and shows two harmony effect switches below it, with the existing single
effect selection rule and tap-again-to-clear behavior.

FP buttons now aggregate for 700 ms, independently of the HP timers, and display
their signed pending total. FP reset cancels that player's unsent FP changes.
Both resources share a serial sender for shared sessions. History uses left/teal
cards for player 1 and right/gold cards for player 2, with player/character names,
timestamps and explicit old/new HP, FP or passive values. Timer events are not
stored in local history and legacy/shared timer records are omitted from the
display. Old records without values are labeled as unrecorded.
Shared passive before/after details require deploying the additive JSON payload
fields in `battlelog.services.update_passive`; no database migration is needed.

Per-screen orientation uses [Expo Router's native stack orientation option](https://docs.expo.dev/versions/latest/sdk/screen-orientation/#per-screen-orientation-with-expo-router).
iOS allows both orientations and requires full screen on iPad. Android 16's
large-screen compatibility property preserves these orientation requests;
[revisit the property before targeting API 37](https://developer.android.com/about/versions/16/behavior-changes-16#adaptive-layouts).

## Run and build

Use Node 24 and an Android SDK/JDK 21 for local Android builds.
Recent Android Studio releases bundle JDK 25, whose native-access warning fails
the `react-native-worklets` CMake step; set `JAVA_HOME` to a separate JDK 21
before running the bundle script.

```powershell
cd mobile
npm ci
Copy-Item .env.example .env.local
npm run typecheck
npm test
npm run start
```

`EXPO_PUBLIC_API_URL` is the server origin, without `/api/mobile/v1`.
The default is `https://lumen.hinoto.kr`. For an Android emulator and a local
server, use `http://10.0.2.2:8000` in a development build. Deploy the new backend
before testing account sync or shared calculators against the production origin.

```powershell
npm run android
# Installable internal builds; requires an Expo account/project:
npx eas-cli login
npx eas-cli build --platform android --profile preview
npx eas-cli build --platform ios --profile preview
# Signed store builds also require Google/Apple developer credentials:
npx eas-cli build --platform all --profile production
```

`npm run export` verifies both native JS/Hermes bundles. This does not sign an
APK/IPA or replace device testing. EAS project registration/signing and store
submission are account-specific and are not embedded in the repository.

### Local Play Store bundle

The application ID is `kr.hinoto.lumen`, version `1.12.2`, versionCode 39.
The upload keystore is `C:\Hinoto\lumen-upload.keystore`; the configured alias is
`HInoto_key`. Its RSA-3072 certificate expires on December 31, 9999. The passwords
are stored outside the repository in Windows-encrypted SecureStrings at
`C:\Hinoto\lumen-upload.credentials.xml`. This XML can be decrypted only by the
Windows account/machine that created it. On another PC, recreate it by entering the passwords with
`mobile/scripts/new-upload-credentials.ps1`. Keep a separate backup of the keystore
and the passwords supplied when creating it; the XML is a local convenience.
JKS aliases are case-insensitive and keytool displays this alias in lowercase.

From the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File mobile/scripts/build-play-bundle.ps1
# For a later upload, use a greater versionCode:
powershell -NoProfile -ExecutionPolicy Bypass -File mobile/scripts/build-play-bundle.ps1 -VersionCode 15
```

The default versionCode comes from app.config.ts. The script regenerates Android
configuration while retaining build caches, passes signing credentials only through
process environment variables, builds the AAB and a review APK, verifies the AAB
signature, and copies them to `artifacts/`. No private key/password is embedded
in source, Gradle configuration, or the deliverable. Do not generate a replacement
key for updates. EAS builds require importing the same upload key into the Expo
project's Android credentials before submission.

In Play Console, create the app, configure Play App Signing and upload the AAB to
an internal test track first. Google can manage the distribution signing key;
the local key is then the upload key for subsequent bundles. The public
certificate is `C:\Hinoto\lumen-upload-certificate.pem`.
See [Android's signing guide](https://developer.android.com/studio/publish/app-signing).
Production backend deployment and the Play Console listing/privacy/data-safety
information remain separate from producing an uploadable binary.

## My page

`app/profile.tsx` (from Settings and Utilities) shows customization, achievements,
tournament records and the account's nickname from `/api/mobile/v1/profile`; it needs a
login and a connection. Show people with `displayName()` (`src/types.ts`), never the login ID.
Panels and card sleeves are CSS backgrounds defined by the server, which React Native
cannot draw, so `src/profile-swatches.ts` builds a small local WebView document for
them. It draws the fields of the server's `form` in order, so new customization needs no app change. It contains no account token and only reports the picked key back to the app.
`src/unlock-notice.tsx` announces newly unlocked items on launch, resume and after a
match. Servers without these endpoints are ignored silently. See `docs/PROFILE.md`.

## Offline data and synchronization

`src/catalog.ts` validates catalog size, SHA-256, SQLite integrity, foreign keys,
schema and embedded revision before committing the active-file pointer. The
previous DB is retained for startup recovery. Startup always checks for updates;
foreground/network-resume checks use a five-minute interval. Thumbnails are
downloaded by three workers. Full images use a 300 MB LRU cache.

The catalog and `lumendb-user.sqlite` are separate files. User documents and
immutable operations are scoped to `guest` or `user:<id>`. Failed operations stay
local; editing creates a fresh operation. Acknowledging an older revision cannot
erase a newer edit. The server applies operations in arrival order and remembers
operation UUIDs, so an old retry cannot overwrite a newer server value.

Decks are read-only in the mobile app: My decks uses the account snapshot, and
public deck search uses GET /api/mobile/v1/decks with query/character filters
and 30-item pages. Private decks are available only to their owner; unlisted
decks can be opened by ID but are not searchable. Viewing has List, Hand, Side
in that order, followed by the description. Small/Medium/Large show 9/6/3
physical card copies per row, including repeated cards, and retain the choice.
Previously loaded decks remain available offline with account-scoped caches.
Old unsent deck edits are archived locally as legacy_deck and their operations
are removed from transmission; guest import now copies only selected
collection quantities. No deck creation, editing, copying or deletion is offered.
The new browsing API requires server deployment but adds no migration. Login does
not silently combine or add quantities. Logout keeps account caches isolated;
refresh/control tokens are in SecureStore.

Shared calculators use server authority and lock controls while disconnected.
Only a previously submitted action with an unknown outcome is reconciled using
the same UUID. New offline shared actions are never queued. Local calculators
remain available and persist their state/history independently.

## Refresh the bundled seed

This command reads only the public catalog in the existing source database;
it does not migrate or write that database and exports no user decks/accounts.

```powershell
cd ../LumenGG
../.venv/Scripts/python.exe manage.py export_mobile_seed --output ../mobile/assets/catalog.sqlite
```

Run it before each store release. Ordinary card/Q&A/translation/image changes
are distributed by the backend publisher and do not require rebuilding the app.

## Validation

`tests/storage.test.ts` runs the actual SQL storage engine against Node SQLite:
in-flight edit preservation, failed receipts, account separation, guest import.
`tests/core.test.ts` covers search, deck rules, HP/FP/undo/reset, timer and passives.

The backend tests verify snapshot hashes/publication, source changes, image
changes, idempotent sync, account boundaries, token rotation, expiration and
WebSocket broadcasts to existing web viewers. See [server rollout](../MOBILE_IMPLEMENTATION.md).

Before store submission, also verify on Android and iOS devices: first launch in
airplane mode; search/Q&A; viewed decks and quantities across force-stop; reconnect and
account switching; unchanged app binary receiving a new catalog; shared web/app
actions, viewer permissions and reconnect; cache eviction and storage exhaustion.

Deck browsing opens the same full-screen filter sheet as cards and collection.
Deck list (My/Public) and Character are grouped horizontal choices. Changes
remain a draft until Apply; Cancel/Android Back discard them, and Reset restores
My decks / all characters. The list shows a summary of applied filters. Public
preview counts come from the existing read-only API; offline/unavailable counts
are omitted without blocking Apply.


## Participant tournaments (1.0.7)

Home has a My tournaments entry beside Lumen Party. Signed-in users can view
only tournaments they entered, their assigned matches (including byes/history),
submitted decks, round end time and recorded scores. Read snapshots are cached
per account; calculator actions and result submissions require connectivity.

Open a match with the existing Classic/Character/Clean UI chooser. The mobile
calculator shares the exact web BattleSession, round timer, sudden-death rules
and BattleSet confirmations. Each participant selects only their own permitted
submitted-deck character. Both participants confirm a decided set winner before
the next set/match completion. The match/sets modal shows score, confirmation
status, character choices and Return to tournament. There is also an explicit
manual match report form using the same score/winner validation as the web.
A submitted match cannot be edited by a participant; identical retries are safe.

Tournament calculators use JWT authentication in the first WebSocket message,
with account refresh/reconnect and authenticated HTTP retry. They never export
control tokens or control URLs. Guest share links and Party calculators retain
their existing token protocol. Account changes dispose the tournament connection
and hide the previous account's data. Deploy the new tournament API and updated
ASGI consumer before distributing this app. No additional tournament migration
is introduced by 1.0.7; earlier Party migrations are still required for Party.

## Android release optimization (1.0.8 / code 9)

`with-release-optimization` enables R8 code optimization/obfuscation and resource
shrinking on every Expo prebuild, using `proguard-android-optimize.txt`. Debug
builds retain normal development behavior. The Play build script refuses to
publish an artifact without an R8 mapping embedded in its AAB metadata, and
exports a versioned `LumenDB-<version>-mapping.txt` alongside it. Play reads the
embedded mapping automatically. Never associate a later build's mapping with
an older version code. Code 8 did not use R8 and has no R8 mapping to upload.

Calculator artwork uses 66 WebP runtime assets (quality 90, or lossless when
smaller) with original pixel dimensions and lossless alpha. The original art
remains under `assets/calculator-character`; only the runtime variants are
referenced by the app. To regenerate with Pillow installed, run
`python mobile/scripts/optimize-calculator-assets.py` from the repository root.
The script always reads original artwork, avoiding repeated lossy encoding.
No offline catalog or app feature is removed to reduce the download size.

## Tournament notifications

`modules/tournament-alerts` is a local Android Expo module that shows round status and
news for tournaments the account plays in or organizes. Push needs
`mobile/google-services.json` (not committed) at build time; without it the app still
builds, and notifications only update while the app is open. See
`docs/TOURNAMENT_ALERTS.md`.
