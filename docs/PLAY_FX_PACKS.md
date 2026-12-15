# 대전 연출 묶음(캐릭터별 연출 데이터)

모든 카드에 연출을 붙이면서도 대전 화면 번들이 계속 커지지 않게, 연출을 **엔진(코드)** 과 **캐릭터별 묶음(데이터)** 으로 나눈다.
한 판은 그 판에 나온 두 캐릭터의 묶음만 받는다.

지금 상태: 리타를 시범으로 옮겼다(카드 3장, 레기온 상태 3개). 나머지 캐릭터는 아직 `anim/charFx.ts`·`anim/cardFx.ts`·`components/StateAuras.tsx` 코드에 있다.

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
- 묶음은 Vite가 파일마다 따로 나눈다(`chunks/rita-<해시>.js`, 리타 3.2KB · gzip 1.1KB). 해시가 붙어 있어 바뀐 캐릭터만 다시 받는다.

## 불러오기

- `ensureFxPacks(envelope)`: 두 플레이어의 `character.name`으로 `PACK_OF`를 찾아 받기 시작한다. 이미 받았으면 아무것도 안 한다.
  - `GameScreen`이 envelope가 바뀔 때마다 부른다 → 준비 화면에서 캐릭터가 정해지면 미리 받는다.
  - 재생기(`anim/playback.ts` applyEvent)도 이벤트마다 부른다(리플레이·관전·재접속 대비).
- 받는 중이거나 받지 못하면 그 카드는 기존 코드 연출(없으면 공통 연출)로 넘어간다. 대전은 멈추지 않는다. 실패하면 다음 기회에 다시 받는다.
- 받은 묶음의 `presets`는 `registerPresets`로 엔진에 더한다. 공통 프리셋과 이름이 겹치면 무시하고 개발 모드 콘솔에 알린다.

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
      on: "landed",             // landed: 내 결과가 히트·카운터일 때 / any: 판정마다
      replaceClash: true,       // 카드끼리 부딪히는 돌진 대신 이 연출로 맞힌다
      steps: [{ do: "missile", from: "sky", to: "target", count: 7, gap: 85, ... }],
    },
  },
  states: {
    guardian: { name: "가디언 축복", onset: [{ do: "burst", at: "self", preset: "legionGuardian" }] },
  },
});
```

### 기준 자리(anchor)

| 이름 | 뜻 |
|---|---|
| `self` | 이 카드(판정이면 낸 카드, 상태면 그쪽 배틀 카드). 못 찾으면 그쪽 배틀 존 |
| `target` | 상대 카드. 못 찾으면 상대 배틀 존 |
| `field` / `rivalField` | 이쪽 / 상대 필드 전체 |
| `screen` | 화면 전체 |
| `sky` | (`from`에만) 목표 위쪽 화면 밖. `skew`(화면 너비 배율)만큼 옆에서 |

### 단계(steps)

| `do` | 하는 일 | 주요 값 |
|---|---|---|
| `burst` | 한 자리에서 프리셋을 터뜨린다 | `at`, `preset`, `scale`, `amount`, `hue` |
| `missile` | 꼬리를 끌며 날아가 터진다. 여러 발이면 마지막 한 발만 가운데에 크게 | `from`, `to`, `count`, `gap`, `scatter`, `skew`, `ms`, `arc`, `lift`, `scale`, `lastScale`, `head`, `trail`, `impact` |
| `bolt` | 번개가 내리꽂힌다 | `from`, `to`, `rise`, `ms`, `scale`, `branches`, `hue` |

- `scale`은 기준 카드 크기(카드 높이 12vmin = 1)에 곱한다. 화면과 카드 크기가 달라도 비율이 같다.
- 시간 기준은 **맞는 순간**(판정) 또는 **켜지는 순간**(상태)이다. `t`(ms, ×1)로 앞뒤로 옮긴다. 날아가는 단계는 엔진이 날아가는 시간만큼 먼저 쏴서 그 순간에 닿게 한다.
- 범위 값(`Range`)은 숫자 하나 또는 `[최소, 최대]`(그 사이 무작위)다.
- 배속, 연출 끄기 설정, 4배속 따라잡기 생략은 엔진이 처리한다. 묶음에서 신경 쓰지 않는다.

## 연출 고르는 순서

1. 카드 전용 연출(묶음의 `cards`) — 지금 동작
2. 기존 코드 연출(`charFx.ts`·`cardFx.ts`) — 옮기기 전까지 남는다
3. **(2단계)** 캐릭터 테마 기본 연출: `theme.hue` 색으로 카드 종류(공격·방어·특수)와 데미지 크기에 맞춰 터진다
4. 공통 연출(`clash.ts`의 부딪힘 등)

3이 생기면 전용 연출이 없는 카드도 모두 그 캐릭터 색으로 나온다. 전용 연출은 대표 카드부터 덮어쓴다.

## 새 캐릭터 묶음 추가

1. `fx/packs/<이름>.ts`를 만들고 `definePack`으로 적는다.
2. `fx/loader.ts`의 `PACK_OF`에 `"<캐릭터 이름>": "<이름>"`을 더한다.
3. `charFx.ts` 등에 있던 그 캐릭터 코드를 지우고, 그 캐릭터만 쓰던 프리셋을 `particles.ts`에서 묶음 `presets`로 옮긴다.
4. 개발 서버의 연출 미리보기(`?fixtures`)를 연다. 받은 묶음마다 카드·상태 버튼이 자동으로 생긴다. 콘솔에 `[fx]` 경고가 없는지 본다(없는 프리셋, 겹치는 프리셋, 소문자 코드, PACK_OF 불일치).

## 데이터로 못 하는 연출

울프 발톱, 타오 빔, 컷인처럼 특수한 연출은 아직 코드(`cardFx.ts` 등)에 둔다.
옮길 때는 `fx/custom/<캐릭터>.ts`에 함수로 두고 단계 `{ do: "custom", fn: "..." }`로 부르게 할 계획이다(아직 없음). 이 파일도 동적 import로 그 캐릭터가 나온 판에서만 받는다.

## 다음 단계

1. 나머지 캐릭터의 기존 연출을 묶음으로 옮긴다(단계 종류가 모자라면 `along`·`stream`·상태 오라를 단계로 더한다).
2. 캐릭터 테마 기본 연출(위 3번).
3. 검사 자동화: 묶음의 카드 코드가 카드 DB에 있는지, 프리셋 이름이 맞는지를 테스트로 확인한다(지금은 개발 모드 콘솔 경고뿐).
4. 필요해지면 묶음을 DB에 두고 관리자 화면에서 고치게 한다. 형식은 그대로 쓴다.
