# 대전 연출 묶음(캐릭터별 연출 데이터)

모든 카드에 연출을 붙이면서도 대전 화면 번들이 계속 커지지 않게, 연출을 **엔진(코드)** 과 **캐릭터별 묶음(데이터)** 으로 나눈다.
한 판은 그 판에 나온 두 캐릭터의 묶음만 받는다.

지금 상태: 20명(공용 카드 세츠메이 포함) 모두 묶음이 있고, 공격·수비·특수 카드 454장 전부에 전용 연출이 있다. 전용이 없는 순간(막혔을 때 등)은 캐릭터 공통 연출(`base`)이 채운다.
카드별 스크린샷은 `docs/fx-shots/<묶음>.jpg`에 있다(찍는 법은 아래 「스크린샷」).
공용 카드(커팅, 세츠메이 킥 등)는 `setsumei` 묶음에 두고, 색을 적지 않아 카드를 쓴 캐릭터의 테마 색으로 나온다. 이 묶음은 늘 받는다.
키메라는 남의 캐릭터 기술을 쓰므로, 보이는 카드의 원래 캐릭터 묶음도 받는다(카드 정보의 `character_id`).
`anim/charFx.ts`·`components/StateAuras.tsx`는 이제 묶음을 읽어 그리기만 한다. 코드로 남은 것은 아래 「데이터로 못 하는 연출」에 적었다.

이펙트의 그림과 파티클을 이어받아 만드는 사람은 [FX_HANDOFF.md](FX_HANDOFF.md)를 먼저 본다.
묶음은 연출 편집기(`.\scripts\fx-studio.ps1`, [PLAY_FX_STUDIO.md](PLAY_FX_STUDIO.md))에서 타임라인으로 만들고 내보낼 수도 있다.

## 구조

```
play/src/
  anim/particles.ts     엔진: 파티클 모양·뿌리기(burst, missile, bolt, along, stream)·공통 프리셋
  anim/art.ts           엔진: 흑백 빛 그림에 색을 입혀 그리는 WebGL 층과 빛 알갱이(단계 `art`)
  anim/looks.ts         그림 이름마다 어떻게 보일지: 또렷함, 알갱이, 떨어지는 파티클, 날아갈 때의 꼬리와 착탄
  fx/types.ts           묶음 형식(FxPack, CardFx, StateFx, FxStep)
  fx/recipe.ts          단계(steps)를 실제로 그린다: 자리 찾기, 맞는 순간 맞추기, 배속
  fx/loader.ts          묶음 받기·색인. 캐릭터 이름 → 묶음 파일(PACK_OF)
  fx/kit.ts             묶음을 짧게 적는 도우미(slash, kick, punch, hit, act …). 부르면 단계 데이터가 나온다
  fx/effectKit.ts       효과 발동 순간용 도우미(kit을 포함한다)
  fx/packs/<캐릭터>.ts  캐릭터별 묶음(데이터)
scripts/draw_effects.py 빛 그림(play/public/effects/fx_*.webp)을 코드로 그린다(생성 이미지로 바꾸는 중)
scripts/import_fx_images.py 생성한 그림을 잘라 빛 그림으로 넣는다
```

- 엔진은 `GameScreen` 청크에 있다. 카드가 늘어도 거의 커지지 않는다.
- 묶음은 Vite가 파일마다 따로 나눈다(`chunks/rita-<해시>.js`). 지금 0.3~3.2KB이고 해시가 붙어 있어 바뀐 캐릭터만 다시 받는다.

## 불러오기

- `ensureFxPacks(envelope)`: 두 플레이어의 `character.name`으로 `PACK_OF`를 찾아 받기 시작한다. 이미 받았으면 아무것도 안 한다.
  - `GameScreen`이 envelope가 바뀔 때마다 부른다 → 준비 화면에서 캐릭터가 정해지면 미리 받는다.
  - 재생기(`anim/playback.ts` applyEvent)도 이벤트마다 부른다(리플레이·관전·재접속 대비).
- 받는 중이거나 받지 못하면 그 카드는 공통 연출로 넘어간다. 대전은 멈추지 않는다. 실패하면 다음 기회에 다시 받는다.
- 받은 묶음의 `presets`는 `registerPresets`로 엔진에 더한다. 공통 프리셋과 이름이 겹치면 무시하고 개발 모드 콘솔에 알린다.
- 묶음을 늦게 받아도 상태 오라가 시작되도록 `subscribeFxPacks`/`fxPacksVersion`으로 화면을 다시 그린다.
- 개발 서버에서 `fx/loader.ts`를 고친 뒤에는 페이지를 새로 고쳐도 HMR 타임스탬프가 다른 로더가 두 벌 생길 수 있다(일부 연출만 안 나옴). 개발 서버를 다시 띄우면 된다. 빌드에는 없는 현상이다.

## 묶음 형식

묶음은 **함수 없이 JSON으로 옮길 수 있는 데이터만** 담는다. 나중에 DB와 관리자 화면으로 옮길 수 있게 하기 위해서다.
`definePack(...)`으로 감싸 타입 검사를 받는다.

```ts
export default definePack({
  character: "리타",            // 서버가 주는 캐릭터 이름. PACK_OF와 같아야 한다
  theme: { hue: 46, color: [255, 215, 90] }, // 캐릭터 테마. 색을 적지 않은 빛 그림은 color로 나온다
  base: { attack: [...], guard: [...] },     // 전용 연출이 없는 순간의 공통 연출(아래)
  presets: { stardust: [...] }, // 이 캐릭터만 쓰는 파티클 프리셋
  cards: {
    "CB01-AT-028": {
      name: "별의 심판",         // 미리보기 버튼 이름
      aliases: [],              // 재판 코드
      judged: {
        when: "landed",         // landed: 내 결과가 히트·카운터일 때 / any: 판정마다
        replaceClash: true,     // 카드끼리 부딪히는 돌진 대신 이 연출로 맞힌다
        steps: [{ do: "missile", from: "sky", to: "target", count: 7, gap: 85, ... }],
      },
    },
  },
  moves: [/* 이름·카운터로 고르는 카드 이동 연출 */],
  attached: { /* 이 캐릭터가 카드를 세트할 때 */ },
  states: {
    guardian: { name: "가디언 축복", onset: [{ do: "burst", at: "self", preset: "legionGuardian" }] },
  },
});
```

### 카드 연출 때(hook)

카드 하나(`cards[코드]`)에 여러 때를 함께 적을 수 있다.

| 때 | 언제 | 예 |
|---|---|---|
| `judged` | 배틀 판정. 맞는 순간에 맞춘다 | 별의 심판, 하이 볼티지, 설국 |
| `hit` | 이 카드가 원인인 체력 감소마다. `skipFirst`면 첫 타격은 뺀다 | 폭우참 깃털, 스핀 드릴, 머시풀 럴러바이 |
| `fpLoss` | 이 카드가 원인인 FP 감소 | 냉기 방출 |
| `moved` | 이 카드가 옮겨질 때. `from`·`to`·`notTo`·`crossSide`(다른 플레이어 쪽으로)로 거르고 `afterLanding`이면 도착한 뒤 | 너 내가 찍었어 |
| `comboOpen` | 이 카드로 콤보를 열 때 | 펜리르 스틱스 X자 |
| `combo` | 이 카드가 콤보로 데미지를 넣는 순간. 없으면 `judged` | 제트 라이징 |
| `ability` | 이 카드의 효과가 발동해 카드가 크게 떠 있을 때. self는 떠 있는 카드. `only: ["n1"]`이면 그 효과만 | 특수 카드 |
| `effects` | 위와 같은 때이지만 **효과마다 다르게**. 키는 효과 id에서 카드 코드를 뺀 나머지(`n1`, `guard-catch`). `ability`보다 먼저 본다 | 라이드 온!, 셀레셜 워드, N.A.B.I |
| `healed` / `fpGained` | 이 카드의 효과로 자신의 체력이 올랐을 때 / FP를 얻었을 때(판정으로 얻은 FP는 뺀다). target은 자신의 손패 쪽 | 셀레셜 워드 회복 |
| `backlash` | 이 카드의 효과로 자신이 데미지를 받을 때. target은 자신의 손패 쪽 | N.A.B.I, 스탠딩 가드 |
| `guessed` | 카드 맞히기 결과. `right`는 맞혔을 때, `wrong`은 틀렸을 때. target은 상대 손패 쪽 | N.A.B.I, 오더: 아이기스 |

콤보·캐치로 쓴 카드는 `combo`가 없으면, 데미지를 넣으며 부딪히는 순간 `judged`를 히트로 보고 낸다.
`judged`의 `any`에서 조건에 맞는 단계가 하나도 없으면(회피 때만 연출이 있는 공격이 맞혔을 때 등) 공통 연출이 채운다.

### 효과가 발동하는 순간(`effects`)

발동하는 효과가 있는 카드는 모두 효과마다 연출이 있다. 새 카드에도 적는다(적지 않으면 캐릭터 공통 `base.ability`가 나온다). 효과는 서버가 조건을 확인한 뒤에 처리하므로, 카드가 떠 있으면 그 효과는 실제로 적용된 것이다.

- 시간: 카드가 다 뜬 때가 0이고 약 1100ms 뒤에 결과(체력, 카드 이동)가 온다. 0~300은 떠 있는 카드에서, 300~1000은 효과가 닿는 자리에서 일어나게 한다. 카드를 옮기는 효과는 아래를 따른다.
- 무엇이 어디에 일어나는지 보이게 한다. 같은 뜻에는 같은 그림을 쓴다: 조준경은 캐치 기회, 쇠사슬은 할 수 없게 됨, 되감는 시계는 레디 다시, 위·아래 꺾쇠는 강화·약화, 금과 조각은 브레이크, 도는 두 화살표는 판정 변경, 이어지는 카드 셋은 콤보, 속도계는 정해진 속도, 겹화살은 빨라짐·느려짐, 모래시계는 나중에 얻음, 자물쇠는 고정·겟 스킵.
- 데미지는 실제로 들어가는 때에 보여 준다(아래 "데미지를 주는 효과"). 발동하는 순간에 미리 때리지 않는다.
- 카드마다 달라 보이게 하는 것은 첫 그림이다. `cast("arc", …)`는 카드의 그림(베기, 발톱, 거미줄 등)을 떠 있는 카드에 띄우고 이어서 효과가 하는 일을 보인다. 색은 `["flame", FIRE]`처럼 준다.
- `fx/effectKit.ts`의 공격 카드용: `strike`(효과 데미지) `combo`(판정이 콤보로) `verdict`(판정 변경) `soften`(상대 히트 판정 낮춤) `link`(속도 무시하고 이음) `paced`(N속도로 씀) `faster` `slower` `fixSpeed` `steady`(보정 없음) `after`(N콤보 뒤) `finish`(콤보 타임 끝) `gains`(특수 판정 추가) `strip`(상대 특수 판정 제거) `unblockable` `undodgeable` `shatter`(카드가 부서짐) `discard` `discardRival` `banish`(상대 기술을 리스트로) `fetch`(가져옴) `leave`(이 기술이 옮겨 감) `surge`(크게 강해짐) `earn`(카운터·토큰을 얻음) `drain`(없앤 카운터를 끌어다 씀) `become`(상태) `loseFp` `drainFp` `laterFp` `noGet`.
- `fx/effectKit.ts`의 나머지: `me`(떠 있는 카드에) `spot`(어떤 자리에) `fly`(자리에서 자리로) `gainFp` `giveFp` `zeroFp` `catching` `noCatch` `threeOnly` `bind` `locked` `up` `down` `redo` `cardsTo` `bounce` `breaking` `mend` `jolt` `bleed` `peek`.

```ts
import * as E from "../effectKit";
"ST1-011": E.on(<판정 연출>, { n1: [E.me("shield", { size: 1.9 })] }, { backlash: E.jolt("target") }),
```

#### 카드를 옮기는 효과

카드를 고르거나 비용을 낸 뒤에야 카드가 움직이므로, 발동할 때는 떠 있는 카드에 그 효과의 그림만 띄우고 옮겨지는 모습은 **카드가 실제로 옮겨질 때** 낸다. 단계에 `move: { from, to }`를 적으면 발동할 때는 나오지 않고, 그 효과로 카드가 이 길로 옮겨질 때마다(두 장이면 두 번) 나온다.

- 앵커는 카드를 쓴 쪽 기준이다. `self`는 효과를 낸 카드 자신, `rivalHand` 등은 상대 영역이고, `from`을 비우면 어디서 오든 맞는다. 상대 카드가 부서지면 `to`는 `rivalBreak`다.
- 시간은 0이 카드가 떠나는 때, `LANDING`(460)이 도착하는 때다. 자리는 `fromZone`·`toZone`으로 적는다. 날아가는 카드와 깨지는 조각은 재생기가 진짜 카드로 그리므로 카드 그림을 따로 날리지 않는다.
- `cardsTo` `fetch` `leave` `banish` `bounce` `discard` `discardRival` `shatter` `breaking`은 모두 이동할 때 나온다. 그림이 카드를 따라가게 하려면 `travel(from, to, 그림)`, 직접 적으려면 `onMove(from, to, …단계)`를 쓴다.
- 적은 길과 다른 이동이면 캐릭터 색의 기본 자취가 나온다. 손패 제한으로 버리는 것처럼 효과와 상관없는 이동에는 나오지 않는다.
- `card_moved`에는 어느 효과가 옮겼는지가 없어서, `anim/charFx.ts`가 앞서 발동한 효과와 이동 길을 맞춰 찾는다.

#### 카운터를 없애는 효과

불씨·하울링·은연·거미는 배경에 하나씩, 음·양·단검·예지는 체력 아래에 개수로 보인다. 그래서 없애는 그림은 발동할 때 내지 않고, **개수가 실제로 줄 때 화면에서 사라지는 바로 그 자리에** 낸다(`anim/counterSpots.ts`가 자리를 찾는다). 음·양은 배경 태극의 그 색 반쪽도 함께다. 배경 연출을 껐거나 자리가 가려졌으면 개수 표시로 간다.

- 사라지는 모습은 카운터마다 하나씩 묶음의 `counters`에 적는다: `counters: { ember: E.vanish("blaze", { c: FIRE }) }`. 키는 `passive_state` 키, 자리는 `fromZone`이다. 적지 않으면 캐릭터 색의 별과 고리가 나온다. 효과에는 따로 적지 않아도 되고, 카드가 아닌 특성이 없앨 때도 나온다.
- 없앤 카운터를 끌어다 쓰는 효과는 `E.drain("ember", "blaze", "battle")`을 더한다. 사라지는 자리마다 그림이 하나씩 배틀 존으로 날아간다.
- 배경에 새 카운터를 그리면 `counterSpots.ts`의 `SLOTS`에 그 자리를 적는다.

#### 데미지를 주는 효과

데미지는 카드를 고르거나 비용을 낸 뒤에 들어간다. 그래서 때리는 그림은 단계에 `dealt: "rival"`(상대가 받을 때)이나 `dealt: "self"`(자신이 받거나 체력을 지불할 때)를 붙여, 그 효과의 데미지가 **실제로 들어갈 때마다** 낸다. 시간은 0이 데미지 숫자가 나오는 순간이다. 날아가는 그림은 0에 닿도록 먼저 쏘고, 숫자·소리·흔들림도 그때까지 기다린다. 숫자는 맞은 쪽 몸(명치)에서 나온다.

- `E.strike("claws")`는 카드에서 날아가 때린다. 직접 적으려면 `E.onHit(…단계)`, 자신이 받는 것은 `E.onHurt(…단계)`이고, 단계의 `t`는 0으로 적는다. 체력 지불은 `E.bleed(n)`이다.
- 한 효과가 여러 번 때리면(100×12) 한 대에 그림 하나씩 쏜다.
- 때리는 그림만 적으면 맞은 자리에 캐릭터 공통 `base.extra`가 함께 터진다. 맞은 자리에 터지는 그림을 직접 적었으면 겹치지 않는다.
- 적지 않으면 상대에게는 캐릭터 색의 빛이 날아가고(핀프는 미사일), 자신이 받을 때는 카드의 `backlash`나 공통 충격이 나온다. 데미지마다 내는 `hit`이 있는 카드는 그것을 쓴다.
- 카드 대신 맞히는 판정 연출(`replaceClash`, 빔·다트·가시)도 데미지가 이어지면 그 순간에 쏜다.

「밤의 장막」과 「처형의 밤」은 코드로 만든 특별 장면이 먼저라서 `effects`를 적어도 나오지 않는다.

### 캐릭터 공통 연출(`base`)

전용 연출이 없는 순간만 채우므로 전용 연출과 겹치지 않는다.

| 키 | 언제 |
|---|---|
| `attack` / `hand` / `foot` | 공격이 들어갔다. 신체 판정이 손·발이면 `hand`·`foot`이 있을 때 그쪽을 쓴다 |
| `heavy` | 데미지 700 이상인 공격이면 위에 더한다 |
| `deflected` | 내 공격이 막히거나 빗나가거나 상쇄됐다 |
| `guard` / `dodge` | 막았다(수비 카드의 상쇄 포함) / 피했다 |
| `extra` | 효과가 상대에게 데미지를 줬다 |
| `ability` | 효과가 발동해 카드가 떠 있다 |
| `place` | 특수 기술이 루멘 존에 놓였다(게임 시작 때 배치는 뺀다) |

`hit`·`fpLoss`·`combo`·세트는 `hold`(ms, ×1) 만큼 다음 이벤트를 늦춘다. `projectile`은 날아가는 시간을 스스로 잡는다.

### 이동 규칙(`moves`)과 세트(`attached`)

- `moves`: 카드 코드로 고를 수 없는 이동. `namePattern`(카드 이름 정규식) 또는 `counterKey`(카운터 토큰, 예 `spider_token`)와 위 거르기 값을 함께 쓴다.
  `throttle: { after, every }`이면 연달아 나올 때 `after`번째부터 `every`개 중 하나만 그린다(거미 30마리).
- `attached`: 그 캐릭터가 카드를 세트할 때 숙주 카드에 그린다. `cycle`은 세트할 때마다 돌아가며 쓰는 색(hue), `null`이면 색 없이 `monoParticles` 프리셋을 쓴다(CMYK의 K).

### 상태(`states`)

| 값 | 뜻 |
|---|---|
| `onset` | 켜지는 순간 한 번(처음 그릴 때와 매혹이 풀릴 때는 빼고) |
| `aura` | 켜져 있는 동안 계속 뿜는다: `{ preset, rate(초당), where, band }`. `where`: `edge` 배틀 카드 둘레, `lower` 아래·옆 아래, `inside` 카드 안(`band` 높이 범위), `field` 그쪽 필드(`band` 높이 범위) |
| `arcs` | 가끔 배틀 카드 둘레에서 작은 번개: `every`(ms), `ms`, `scale`, `hues` |

상태는 그 상태를 가진 플레이어 쪽에 그린다(서리처럼 상대에게 건 상태도 걸린 쪽).

### 기준 자리(anchor)

| 이름 | 뜻 |
|---|---|
| `self` | 이 카드(판정이면 낸 카드, 상태면 그쪽 배틀 카드). 못 찾으면 그쪽 배틀 존 |
| `target` | 상대 카드. 못 찾으면 상대 배틀 존 |
| `mid` | self와 target 사이 가운데(상쇄에서 두 카드가 부딪히는 자리) |
| `field` / `rivalField` | 이쪽 / 상대 필드 전체 |
| `screen` | 화면 전체 |
| `battle` `hand` `lumen` `list` `break` `side` `portrait` | 이쪽 배틀 존 카드 / 손패 / 루멘 존 / 리스트 / 브레이크 존 / 사이드 덱 / FP 숫자. 카드 한 장 크기로 가운데에. `battle`은 콤보로 여러 장이 놓여 있으면 효과를 낸 카드, 그 카드가 배틀 존에 없으면 방금 콤보로 쓴 카드다 |
| `rivalBattle` `rivalHand` `rivalLumen` `rivalList` `rivalBreak` `rivalSide` `rivalPortrait` | 상대의 같은 자리 |
| `fromZone` / `toZone` | (이동 연출) 떠난 존 / 도착한 존 |
| `sky` | (`from`에만) 목표 위쪽 화면 밖. `skew`(화면 너비 배율)만큼 옆에서 |

### 단계(steps)

| `do` | 하는 일 | 주요 값 |
|---|---|---|
| `art` | 빛 그림에 색을 입혀 그린다(아래 「빛 그림」) | `name`, `at`, `to`, `beam`, `size`, `angle`, `x`·`y`, `drift`, `grow`, `spin`, `ms`, `wipe`, `trail`, `color`/`hue`, `solid`, `n`·`gap`·`fan`·`scatter` |
| `burst` | 한 자리에서 프리셋을 터뜨린다 | `at`, `preset`, `scale`, `amount`, `hue` |
| `missile` | 꼬리를 끌며 날아가 터진다. 여러 발이면 마지막 한 발만 가운데에 크게 | `from`, `to`, `count`, `gap`, `scatter`, `skew`, `ms`, `arc`, `lift`, `scale`, `lastScale`, `head`, `trail`, `impact` |
| `bolt` | 번개가 내리꽂힌다 | `from`, `to`, `rise`, `ms`, `scale`, `branches`, `hue` |
| `along` | 카드를 가로질러 프리셋을 흩뿌린다(눈바람) | `at`, `preset`, `y`, `reach`, `tilt`, `density`, `sweep`, `scale` |
| `sprite` | 그림 연출(`boardFx` 버스트 그림) | `name`, `at`, `scale`, `ms`, `spin`, `shake`, `particles` |
| `stamp` | 카드 위에 도장 그림 | `name`, `at`, `ratio`, `className` |
| `stroke` | 화면을 가로지르는 참격 그림 | `name`, `ms`, `angle`, `height`, `sweep` |
| `snowstorm` | 화면 전체 눈보라 | `ms` |
| `projectile` | 원인 카드에서 대상에게 날아가는 그림(연타면 조금씩 비껴) | `name`, `spin`, `glow`, `sparkHue` |
| `crawl` | 한 자리에서 다른 자리로 기어가는 그림 | `name`, `from`, `to` |
| `claw` | 대상 카드에 발톱 자국 | `pattern`(`x`/`up`) |
| `clip` | 그림 하나를 키프레임으로 움직인다(연출 편집기에서 만든다). 키마다 `x`·`y`(자리 배율)·`travel`(at→to 비율)·`scale`·`rotate`·`opacity`·`ease`, 빠진 값은 앞 키에서 잇는다 | `name`, `at`, `to`, `size`, `aspect`, `glow`, `flip`, `keys`, `bursts` |
| `screen` | 화면 전체 연출. `effect`: `dim` 어둡게, `flash` 번쩍, `blink` 점멸, `tint` 색 물들이기, `vignette` 가장자리 어둡게, `spotlight` 한 자리만 밝게, `bars` 위아래 영화 띠, `shake` 흔들림, `zoom` 당겨 보기, `gray` 흑백, `blur` 흐리게, `invert` 색 반전 | `effect`, `in`·`ms`·`out`(나타남·유지·사라짐), `strength`(0~1), `hue`, `at`(스포트라이트·줌 중심, 기본 target), `radius`, `count`·`gap`·`dark`(점멸) |
| `hitstop` | 역경직: 모든 그림·파티클이 `ms`(기본 90) 동안 멈췄다 간다 | `ms` |
| `slowmo` | 슬로 모션: 그림·파티클을 `rate` 배속(기본 0.3)으로 `ms` 동안 느리게 하고 `out` 동안 돌아온다 | `rate`, `ms`, `out` |
| `text` | 큰 글자. `style`: `pop` 튀어나옴, `slam` 내리꽂힘, `slide` 지나감, `rise` 떠오름, `shake` 떨림, `type` 한 글자씩 | `text`(문자열 또는 `{ko, en, ja}`), `at`(기본 target), `style`, `size`(vmin), `ms`, `dy`, `angle`, `hue`, `glow` |
| `cutin` | 화면을 가로지르는 띠 컷인. 띠 위에 그림(`picture`: effects 그림 이름, `"@character"`면 캐릭터 그림, 비우면 이 카드)과 제목 | `title`, `sub`(`{ko, en, ja}` 가능, 제목을 비우면 카드 이름), `word`(띠 바탕 글자), `picture`, `ms`, `hue`(비우면 캐릭터 색) |
| `card` | 카드 한 장(`self`/`target`)을 움직인다. `effect`: `shake`, `flash`, `glow`, `pulse`, `float`, `dark`, `spin`, `squash` | `at`, `effect`, `ms`, `strength`, `hue`(빛 테두리 색) |

- `scale`은 기준 카드 크기(카드 높이 12vmin = 1)에 곱한다. 화면과 카드 크기가 달라도 비율이 같다.
- 시간 기준은 **맞는 순간**(판정) 또는 **켜지는 순간**(상태)이다. `t`(ms, ×1)로 앞뒤로 옮긴다. 날아가는 단계는 엔진이 날아가는 시간만큼 먼저 쏴서 그 순간에 닿게 한다.
- 범위 값(`Range`)은 숫자 하나 또는 `[최소, 최대]`(그 사이 무작위)다.
- 배속, 연출 끄기 설정, 4배속 따라잡기 생략은 엔진이 처리한다. 묶음에서 신경 쓰지 않는다.
- 화면 연출 중 어둡게·가장자리·스포트라이트·띠는 그림·파티클 **아래**에 깔리고(연출이 어둠 위에서 빛난다), 번쩍·점멸·물들이기·흑백·흐리게·반전은 맨 **위**에 덮인다.
  흔들림·줌은 판(`.board`)과 카드가 날아가는 층만 움직인다. 움직임 줄이기(`prefers-reduced-motion`)를 켠 사람에게는 흔들림·줌·카드 움직임을 빼고 점멸은 한 번만 부드럽게 한다.
- 역경직·슬로 모션은 지금 움직이는 그림(Web Animations)과 파티클, 그 사이 새로 생기는 그림의 속도를 바꾼다. 예약된 다음 단계의 시작 시각과 카드 돌진(React 애니메이션)은 늦추지 않는다.
  둘은 따로 겹친다(슬로 모션 도중 역경직이 오면 멈췄다가 다시 느려진다).
- 밝은 점멸(세기 0.3 초과)은 빛 과민 반응을 막으려고 한 주기를 340ms보다 짧게 할 수 없다(초당 3번 이하, WCAG 2.3.1).

### 빛 그림(`art`)

`effects/fx_<이름>.webp`는 검은 바탕 흑백 그림이다. 밝기만 담고, 색·나타나는 방향·쓸려 지나가는 꼬리·흩어지는 모습은 `anim/art.ts`가 입힌다.
그래서 그림 하나(베기, 고리, 번개 등)를 모든 캐릭터가 자기 색으로 쓰고, 79장이 모두 합쳐 약 0.6MB다. 묶음이 쓰는 그림은 묶음을 받을 때 미리 받는다.

- `size`·`x`·`y`·`drift`는 기준 자리 높이 배율이다. 떠 있는 효과 카드가 self일 때는 화면을 덮지 않게 0.66배로 줄인다.
- `aim`(기본 켜짐)이면 그림의 위쪽이 상대를 향하고 `x`·`y`·`drift`도 그 방향을 따른다(`y`가 음수면 상대 쪽). 물건·글자처럼 바로 서 있어야 하는 그림은 `aim: false`.
- 제자리 그림은 그림, 그 모양을 이루는 빛 알갱이, 떨어져 나가는 파티클의 세 겹으로 그린다. 이름마다 어떻게 보일지는 `anim/looks.ts`에 적는다.
- `to`를 주면 그림을 옮기지 않고 미사일처럼 쏜다(`looks.ts`의 `COMETS`: 꼬리, 착탄, 머리에 얹는 그림). `ms` 동안 날아가 맞는 순간에 닿는다. `beam: true`면 두 자리를 잇는 길이로 늘인다.
- `trail`이면 나타난 쪽부터 지워져 베기처럼 지나간다. `solid`를 1에 가깝게 주면 빛이 아니라 물감처럼 덮는다(어두운 연기).
- WebGL이 없으면 `img`로 단순하게 보인다.

그림은 생성 이미지로 바꾸는 중이다. 만드는 법과 넣는 법은 [FX_HANDOFF.md](FX_HANDOFF.md)에 있다.

코드로 그린 새 그림은 `scripts/draw_effects.py`에 함수를 더하고 `.venv\Scripts\python.exe scripts\draw_effects.py <이름>`으로 만든다. `--sheet 표.jpg`로 한눈에 본다.

`fx/kit.ts`의 도우미로 짧게 적는다. `hit(이름, …)`은 들어갔을 때만, `act(이름, { hit, counter, dodge, guard, clash, missed, any, ab, place })`는 순간마다 다르게.

```ts
"ST5-009": act("체이싱 팽", { hit: [...bite({ size: 1.6, c: RED }), rake(15, { size: 2.6, c: RED, t: 30 })], dodge: sway(1) }),
```

### 조건(`if`)

모든 단계에 `if`를 달면 그 조건이 **모두** 맞을 때만 그린다(`fx/conditions.ts`). self = 이 연출을 낸 쪽, rival = 그 상대. 조건은 단계를 예약하는 순간(이벤트가 일어난 때)의 판으로 본다.

| 키 | 맞는 때 |
|---|---|
| `selfState` / `selfNoState` | 이쪽에 이 상태(passive_state 키)가 모두 켜져 있다 / 하나도 없다. 토글은 켜짐, 숫자는 0보다 클 때 켜진 것으로 본다 |
| `rivalState` / `rivalNoState` | 상대에게 이 상태가 모두 켜져 있다 / 하나도 없다 |
| `rivalCard` / `rivalNotCard` | 상대 배틀 카드가 이 중 하나다 / 하나도 아니다. 코드(정확히) 또는 이름 일부 |
| `rivalType` | 상대 배틀 카드 분류(`type` 원문: 공격·수비 등) |
| `rivalPos` / `selfPos` | 상대 / 이 카드 판정 위치에 이 글자(상·중·하 등)가 들어 있다 |
| `result` | 이쪽 판정 결과가 이 중 하나다(판정 연출에서만): `hit`, `counter`, `guarded`(막힘), `guard`(방어함), `dodge`(회피함), `opponent_dodge`(피해짐), `clash`, `countered`, `grabbed`, `failed_defense`, `failed_attack`, `none` |
| `selfHp` / `rivalHp` / `selfFp` / `rivalFp` | `[최소, 최대]` 안. 한쪽을 `null`로 두면 열린 범위 |
| `hitIndex` | 같은 카드의 연타 순번(0부터) 범위 |
| `viewer` | self가 화면 아래(`me`)일 때 / 위(`opp`)일 때 |
| `chance` | 0~1 확률로만(매번 새로 뽑는다) |
| `lethal` | `true`: 이번 공격·데미지로 상대 체력이 0 이하가 될 때(마무리) / `false`: 아닐 때. 판정은 재생기가 뒤따르는 데미지 이벤트를 미리 보고 안다(다음 판정·페이즈 전까지) |
| `damage` | 이번 데미지 범위. 판정은 뒤따르는 데미지 합, 데미지·FP 시점은 그 한 번 |
| `any` | 조건 묶음 목록. 하나라도 맞으면(또는) |
| `not` | 이 조건이 맞지 않을 때(아니면). "아니면" 연출은 같은 단계를 복제해 `{ not: 원래 조건 }`을 건다 |

```ts
// 상대가 서리 상태일 때만 화면을 푸르게 어둡게 하고 상대 카드를 흔든다
{ do: "screen", effect: "dim", hue: 200, strength: 0.5, if: { rivalState: ["frost"] } },
{ do: "card", at: "target", effect: "shake", t: 40, if: { rivalState: ["frost"], result: ["hit", "counter"] } },
// 마무리면 슬로 모션과 글자, 아니면 역경직만
{ do: "slowmo", rate: 0.25, ms: 700, if: { lethal: true } },
{ do: "text", text: { ko: "마무리!", en: "FINISH!", ja: "とどめ！" }, style: "slam", if: { lethal: true } },
{ do: "hitstop", ms: 90, if: { not: { lethal: true } } },
```

## 연출 고르는 순서

1. 카드 전용 연출(묶음의 `cards`, 이동이면 `moves`)
2. 코드로 남은 특수 연출(`cardFx.ts`의 비올라·타오·컷인, 핀프 효과 데미지 미사일)
3. 캐릭터 공통 연출(묶음의 `base`)
4. 공통 연출(`clash.ts`의 부딪힘 등). 1~3과 함께 나온다

## 연출 확인

### 픽스처에서 골라 보기

개발 서버의 `/?fixtures`에서 연출 창의 **카드·효과** 탭을 연다. 캐릭터와 카드를 고르면(이름·코드로 찾을 수도 있다) 판정과 효과 번호마다 재생 버튼이 나온다.
내가 쓸 때와 상대가 쓸 때, 그 캐릭터의 상태를 켠 채로도 볼 수 있고, "이 카드 모두"와 "여기부터 끝까지"는 차례로 이어서 튼다. 어느 픽스처 단계에서든 된다.
"이동까지"라고 적힌 효과는 발동에 이어 카드를 실제로 옮기는 데까지 튼다. 출발할 영역이 비어 있으면 그 카드의 사본을 놓고 옮긴다. "제거까지"라고 적힌 효과는 카운터나 토큰을 미리 놓아 두고 없앤다. "데미지까지"라고 적힌 효과는 데미지가 들어가는 데까지 튼다(판에 따라 바뀌는 값은 300이나 3번으로 어림한다).

카드 목록은 `play/fixtures/fx-cards.json`이다. 카드나 효과가 바뀌면 다시 뽑는다(DB를 읽기만 한다).

```powershell
.\scripts\export-play-fixtures.ps1 -FxCards
```

### 스크린샷

연출을 고친 뒤에는 그 캐릭터의 스크린샷을 다시 찍는다. 픽스처 판에 카드를 놓고 실제 재생기로 돌리며, 카드마다 세 장면(직후·한창·사라질 무렵)을 찍는다.

```powershell
.venv\Scripts\python.exe scripts\play_fx_shots.py 린            # docs/fx-shots/rin.jpg
.venv\Scripts\python.exe scripts\play_fx_shots.py --as 린 세츠메이  # 공용 카드를 린이 쓸 때
```

`--only 코드…`로 몇 장만, `--moments hit ability`로 순간만, `--side opp`로 상대가 칠 때를, `--view 1280x720`으로 가로 화면을 본다.
`--effects`는 효과 번호마다(회복·자신이 받는 데미지·맞히기 결과 포함) 찍어 `docs/fx-shots/<묶음>-effects.jpg`에 둔다. 카드를 옮기는 효과는 발동할 때, 카드가 떠날 때, 도착할 때를, 카운터를 없애는 효과는 발동할 때와 없어지는 때를, 데미지를 주는 효과는 발동할 때와 숫자가 나온 순간을 찍는다.
`--hits`는 데미지를 주는 효과만 모아 찍는다. `--at 450 hit+0 hit+200`처럼 찍는 때를 바꿀 수 있고, `hit+0`은 데미지 숫자가 나온 순간이다. 그때 그림이 닿아 있어야 한다.
카드마다 연출이 언제 나오는지는 `docs/fx-shots/timing.html`에 모아 두었다.
찍는 동안 `play/src`를 고치면 화면이 새로 고쳐져 그 캐릭터 장면이 빠진다.
대전 클라이언트 개발 서버(vite, 기본 주소 `http://localhost:5178`)가 떠 있어야 한다. 카드 목록은 위의 `fx-cards.json`을 쓴다(`--cards`로 다른 파일을 줄 수 있다).

## 새 캐릭터 묶음 추가

1. `fx/packs/<이름>.ts`를 만들고 `definePack`으로 적는다.
2. `fx/loader.ts`의 `PACK_OF`에 `"<캐릭터 이름>": "<이름>"`을 더한다.
3. 그 캐릭터만 쓰는 프리셋은 묶음 `presets`에 둔다. `particles.ts`의 색 상수(WHITE 등)는 묶음 안에 값으로 적는다.
4. 개발 서버의 연출 미리보기(`?fixtures`)를 연다. 받은 묶음마다 판정 카드·상태 버튼이 자동으로 생긴다(연타·FP·이동·콤보는 캐릭터별 수동 버튼으로 본다). 콘솔에 `[fx]` 경고가 없는지 본다(없는 프리셋, 겹치는 프리셋, 소문자 코드, PACK_OF 불일치).

## 데이터로 못 하는 연출

아직 코드에 둔 것:

- 비올라 블랙 다트·니들 스파이크: 방어 무시 연출이 배틀 판정 시간을 바꾼다(`cardFx.ts`).
- 타오 젤리·발·빔: 「손」 기술 판정이 카드 본문 규칙이고 부딪힘 시간과 얽힌다(`cardFx.ts`).
- 울프 처형의 밤 컷인·마무리, 얼티밋·콤보 컷인(`cardFx.ts`).
- 핀프 효과 데미지 미사일: 루멘 존 파츠 중 R ARM부터 발사 자리를 고른다(`charFx.ts`).
- 패시브 배경 그림·불씨·거미 장면(`backdrops.ts`, `PassiveBackdrop.tsx`).

공통 프리셋 중 `voltHit`·`ice`는 엔진의 `bolt()`·`snowstorm()`이, `notes`·`notesMono`·`charm`은 공통 그림 연출이 쓰므로 `particles.ts`에 남긴다.

옮길 때는 `fx/custom/<캐릭터>.ts`에 함수로 두고 단계 `{ do: "custom", fn: "..." }`로 부르게 할 계획이다(아직 없음). 이 파일도 동적 import로 그 캐릭터가 나온 판에서만 받는다.

## 다음 단계

1. 검사 자동화: 묶음의 카드 코드가 카드 DB에 있는지, 프리셋 이름이 맞는지를 테스트로 확인한다(지금은 개발 모드 콘솔 경고뿐).
2. 필요해지면 묶음을 DB에 두고 관리자 화면에서 고치게 한다. 형식은 그대로 쓴다.
