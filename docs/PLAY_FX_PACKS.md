# 대전 연출 묶음(캐릭터별 연출 데이터)

모든 카드에 연출을 붙이면서도 대전 화면 번들이 계속 커지지 않게, 연출을 **엔진(코드)** 과 **캐릭터별 묶음(데이터)** 으로 나눈다.
한 판은 그 판에 나온 두 캐릭터의 묶음만 받는다.

지금 상태: 17명(리타, 루트, 레브, 미녕이, 이오몽, 핀프, 이제벨, 무영, 부쿠키, CMYK, 니아, 델피, 키스, 요한, 울프, 린, 비올라)의 묶음이 있고, 캐릭터마다 대표 카드 2~5장에 판정 연출이 붙어 있다.
타오는 「손」 기술 연출(카드 본문으로 판단, `cardFx.ts`)과 겹치지 않는지 카드 본문을 확인한 뒤 묶음을 만든다. 키메라는 아직 카드 조사가 없다.
여러 캐릭터가 함께 쓰는 공용 카드(커팅, 세츠메이 킥 등)는 코드로 찾으면 모든 캐릭터에 붙으므로 묶음에 넣지 않는다.
`anim/charFx.ts`·`components/StateAuras.tsx`는 이제 묶음을 읽어 그리기만 한다. 코드로 남은 것은 아래 「데이터로 못 하는 연출」에 적었다.

묶음은 연출 편집기(`.\scripts\fx-studio.ps1`, [PLAY_FX_STUDIO.md](PLAY_FX_STUDIO.md))에서 타임라인으로 만들고 내보낼 수도 있다.

## 구조

```
play/src/
  anim/particles.ts     엔진: 파티클 모양·뿌리기(burst, missile, bolt, along, stream)·공통 프리셋
  fx/types.ts           묶음 형식(FxPack, CardFx, StateFx, FxStep)
  fx/recipe.ts          단계(steps)를 실제로 그린다: 자리 찾기, 맞는 순간 맞추기, 배속
  fx/loader.ts          묶음 받기·색인. 캐릭터 이름 → 묶음 파일(PACK_OF)
  fx/packs/<캐릭터>.ts  캐릭터별 묶음(데이터)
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
  theme: { hue: 46 },          // 캐릭터 테마(2단계 기본 연출에서 쓴다)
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
| `combo` | 이 카드를 콤보로 쓸 때. 연출 시간만큼 다음 이벤트를 기다린다 | 제트 라이징 |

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
| `field` / `rivalField` | 이쪽 / 상대 필드 전체 |
| `screen` | 화면 전체 |
| `fromZone` / `toZone` | (이동 연출) 떠난 존 / 도착한 존 |
| `sky` | (`from`에만) 목표 위쪽 화면 밖. `skew`(화면 너비 배율)만큼 옆에서 |

### 단계(steps)

| `do` | 하는 일 | 주요 값 |
|---|---|---|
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
3. **(2단계)** 캐릭터 테마 기본 연출: `theme.hue` 색으로 카드 종류(공격·방어·특수)와 데미지 크기에 맞춰 터진다
4. 공통 연출(`clash.ts`의 부딪힘 등)

3이 생기면 전용 연출이 없는 카드도 모두 그 캐릭터 색으로 나온다. 전용 연출은 대표 카드부터 덮어쓴다.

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

1. 캐릭터 테마 기본 연출(위 3번).
2. 검사 자동화: 묶음의 카드 코드가 카드 DB에 있는지, 프리셋 이름이 맞는지를 테스트로 확인한다(지금은 개발 모드 콘솔 경고뿐).
3. 필요해지면 묶음을 DB에 두고 관리자 화면에서 고치게 한다. 형식은 그대로 쓴다.
