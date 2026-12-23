# 대전 이펙트 인수인계

루멘콘덴서 대전 클라이언트(`play/`, React + Vite + TypeScript)의 카드 이펙트를 만들고 넣는 방법을 이어받는 사람(또는 AI)을 위한 문서다. 2026-12-23 기준이다.

처음이면 1 → 2 → 3 순서로 읽고, 그림을 넣을 때 5, 움직임과 파티클을 고칠 때 6, 카드마다 다르게 할 때 7을 본다. 11은 반드시 지킨다.

## 1. 해야 할 일

사용자의 요청은 이렇다.

> 코드로 생성한 벡터 이미지는 보기에 상당히 별로야. 실제 이미지 생성을 이용하고, 파티클을 더해서 연출을 해줘. 개인적으로는 미사일이 날아가는 파티클이 굉장히 잘 만들어졌다고 생각하는데 그런 류의 연출이 잘 나왔으면 좋겠어.

정리하면 두 가지다.

1. **그림 79장을 생성 이미지로 바꾼다.** 지금 `play/public/effects/fx_*.webp`는 `scripts/draw_effects.py`가 코드로 그린 것이다. 연출 데이터는 이 그림을 이름으로만 부르므로, 같은 이름으로 파일만 바꾸면 카드 454장 전체에 적용된다.
2. **미사일 파티클 같은 느낌을 전체로 넓힌다.** 가속하는 밝은 머리, 겹겹이 남는 꼬리와 연기, 닿는 순간의 섬광과 충격파, 오래 남는 불티가 그 느낌의 핵심이다. 엔진에는 이미 들어갔고 다듬는 일이 남았다.

연출의 시기와 자리(언제, 어디서 나오는가)는 이미 맞춰 두었다. 그림과 파티클만 바꾼다면 건드릴 필요가 없다. 8의 규칙을 깨지 않게만 주의한다.

## 2. 지금 상태

여기까지의 이펙트 변경은 `main`에 커밋되어 있다. 마음에 안 들면 이 상태로 되돌릴 수 있다. 타입 검사와 배포용 빌드는 통과한다. 배포용 결과물(`LumenGG/static/play/`)에는 새 연출이 아직 없다.

끝난 것:

- 날아가는 그림은 모두 미사일 엔진으로 쏜다. 속성마다 꼬리와 착탄이 다르다(`play/src/anim/looks.ts`의 `COMETS`).
- 제자리 그림은 그림, 그 모양을 이루는 빛 알갱이, 떨어져 나가는 파티클의 세 겹으로 그린다. 사물 그림(사슬, 자물쇠, 톱니 등)은 알갱이가 모여 모양을 이뤘다가 흩어진다.
- 생성 이미지용 밑그림 9장과 프롬프트(`docs/fx-art/`), 자르고 맞춰 넣는 도구(`scripts/import_fx_images.py`)를 만들었다.
- 효과의 카드 이동, 카운터 제거, 데미지 연출이 실제로 그 일이 일어나는 순간과 자리에 나온다.
- 픽스처 화면에서 카드와 효과를 골라 이동·제거·데미지까지 볼 수 있다.

남은 것:

- **생성 이미지가 한 장도 없다.** 얼음, 폭발, 소용돌이, 발톱, 파편처럼 모양이 드러나는 그림은 아직 벡터 느낌이 난다.
- 새 파티클은 몇 장면만 화면으로 확인했다. 스무 캐릭터를 두루 보지는 않았다.
- 떠 있는 카드 위의 큰 사물 그림(예: 「라이드 온!」의 로봇)은 형체가 흐려 알아보기 어렵다.
- 휴대폰에서 프레임이 유지되는지 재지 않았다.
- `docs/fx-shots/`의 스크린샷은 이전 연출이다. 이펙트가 정해진 뒤 다시 찍는다.

## 3. 5분 만에 화면으로 보기

작업 폴더는 저장소 루트이고 명령은 PowerShell 기준이다.

개발 서버를 띄운다. 이미 5178번에 떠 있으면 그대로 쓴다.

```powershell
cd play; node node_modules/vite/bin/vite.js --port 5178 --strictPort
```

브라우저에서 `http://localhost:5178/?fixtures#step=20&role=p1`을 연다. 서버나 DB 없이 저장된 판으로 돈다. 오른쪽 창의 **카드·효과** 탭에서 캐릭터와 카드를 고르면 판정(히트, 카운터 등)과 효과 번호마다 재생 버튼이 나온다. 내가 쓸 때와 상대가 쓸 때를 바꿔 볼 수 있다.

고칠 때마다 타입 검사를 한다.

```powershell
cd play; npx tsc --noEmit
```

픽스처(`play/fixtures/`)는 git에 없다. 비어 있으면 `.\scripts\export-play-fixtures.ps1`로 만든다. 설정된 DB를 **읽기만** 한다.

## 4. 이펙트가 화면에 나오기까지

```
서버 이벤트 (hp_changed, card_moved, effect_resolved …)
  → anim/playback.ts      이벤트를 하나씩 재생하고 다음까지 기다릴 시간을 정한다
  → anim/charFx.ts        그 카드의 연출을 묶음에서 찾는다. 언제 낼지 정한다
  → fx/packs/<캐릭터>.ts  카드마다 적어 둔 단계(steps) 데이터
  → fx/recipe.ts          단계를 읽어 화면의 자리를 찾고 엔진을 부른다
  → anim/art.ts           그림(WebGL)과 빛 알갱이
    anim/particles.ts     파티클, 미사일, 번개(2D 캔버스)
```

| 파일 (`play/src/` 아래) | 하는 일 | 이런 때 고친다 |
|---|---|---|
| `anim/looks.ts` | 그림 이름마다 어떻게 보일지(또렷함, 알갱이, 꼬리, 착탄) | **느낌을 바꿀 때 가장 먼저** |
| `anim/particles.ts` | 파티클 모양, 프리셋(`PRESETS`), 미사일 | 새 꼬리나 폭발을 만들 때 |
| `anim/art.ts` | 그림 셰이더와 GPU 알갱이 | 일렁임, 색 입히는 방식을 바꿀 때 |
| `fx/recipe.ts` | `runArt`가 그림 단계를 그린다 | 날아가는 궤적이나 크기 규칙을 바꿀 때 |
| `fx/packs/*.ts` | 캐릭터별 카드 연출 데이터 | 특정 카드만 다르게 할 때 |
| `fx/kit.ts`, `fx/effectKit.ts` | 데이터를 짧게 적는 도우미 | 같은 뜻의 연출을 한꺼번에 바꿀 때 |
| `anim/boardFx.ts` | 색이 있는 기존 그림 연출(발톱, 빔, 다트, 거미줄 등) | 그 연출을 바꿀 때 |
| `anim/playback.ts`, `anim/charFx.ts` | 재생 순서와 시기 | 되도록 건드리지 않는다(8 참고) |

데이터 형식의 전체 설명은 [PLAY_FX_PACKS.md](PLAY_FX_PACKS.md)에 있다.

## 5. 그림을 만들어 넣기

### 그림의 조건

`fx_<이름>.webp`는 **검은 바탕의 흑백 그림**이다. 게임은 밝기만 읽어 카드마다 다른 색을 입힌다. 같은 단검 그림을 레브는 은빛으로, 다른 카드는 붉은빛으로 쓴다.

- 바탕은 완전한 검정. 투명 배경은 쓰지 않는다.
- 색을 넣지 않는다. 흰빛과 회색의 명암만 쓴다.
- 글자, 숫자, 테두리, 서명을 넣지 않는다.
- 하얗게 타는 심과 부드럽게 번지는 가장자리가 함께 있어야 한다. 밝기 0.6을 넘으면 점점 흰색이 되고, 그 아래는 카드 색으로 나온다.
- 균일한 굵기의 선과 납작한 면은 피한다. 사용자가 싫어하는 바로 그 느낌이다.
- **방향은 지금 그림과 같아야 한다.** 단검과 화살은 끝이 위, 베기(`arc`, `sweep`)는 볼록한 쪽이 위, `cut`은 수평, `claws`와 `thrust`는 세로, 새는 왼쪽, 용은 오른쪽을 본다.

### 방법 1: 한 장에 아홉 개씩

`docs/fx-art/ref-1.png` ~ `ref-9.png`를 밑그림으로 붙이고 [fx-art/README.md](fx-art/README.md)의 프롬프트로 그린 뒤 넣는다.

```powershell
.venv\Scripts\python.exe scripts\import_fx_images.py 1 docs\fx-art\out\1.png
```

몇 칸만 쓸 만하면 이름을 골라 넣는다.

```powershell
.venv\Scripts\python.exe scripts\import_fx_images.py 1 docs\fx-art\out\1.png --only burst ring smoke
```

### 방법 2: 한 장에 하나씩

칸마다 품질을 챙기기 좋다. 정사각형 그림 가운데에 하나만 그린다.

```powershell
.venv\Scripts\python.exe scripts\import_fx_images.py --single ice docs\fx-art\out\ice.png
```

도구는 바탕을 검게 정리하고, 옛 그림이 차지하던 자리와 크기에 맞춰 넣고, 옛 그림을 `docs/fx-art/before/`에 남긴다. 그리고 `looks.ts`의 `PAINTED_ART`에 이름을 적는다. 여기에 적힌 그림은 번짐 없이 또렷하게 나오고 알갱이는 거든다. 되돌리려면 `before/`의 파일을 `play/public/effects/`로 복사하고 `PAINTED_ART`에서 이름을 뺀다.

들어간 그림을 한눈에 보려면 이렇게 한다.

```powershell
.venv\Scripts\python.exe scripts\import_fx_images.py --sheet docs\fx-art\now.jpg
```

### 어느 것부터

연출 데이터에서 쓰이는 횟수다. 위에서부터 바꾸면 효과가 크다.

| 그림 | 횟수 | 쓰임 |
|---|---:|---|
| `ring` | 827 | 충격파, 도착, 강조. 거의 모든 연출에 들어간다 |
| `star` | 364 | 빛 번쩍임. 날아가는 것은 이미 빛 덩이로 나온다 |
| `burst` | 226 | 타격 폭발 |
| `smoke` | 194 | 연기, 먼지, 어둠 |
| `sweep` `arc` `cut` | 181 · 110 · 139 | 베기와 휘두르기 |
| `shards` `crack` | 155 · 137 | 부서짐, 바닥 균열 |
| `chevron` | 145 | 강화(위)와 약화(아래) |
| `lines` `swirl` | 121 · 119 | 집중선, 소용돌이 |
| `star5` `chain` `volt` | 112 · 110 · 96 | 별, 할 수 없게 됨, 전기 |
| `combo` `reticle` `dial` `shield` | 90 · 83 · 76 · 75 | 콤보, 캐치 조준, 속도, 방어 |

같은 뜻에는 같은 그림을 쓰고 있다. 사슬은 "할 수 없음", 자물쇠는 "고정", 조준경은 "캐치 기회", 꺾쇠는 "강화·약화"다. 그림을 바꿔도 이 뜻은 읽혀야 한다.

### 새 이름을 더하거나 색이 있는 그림을 쓸 때

- 흑백 그림을 새 이름으로 더하려면 `play/public/effects/fx_<이름>.webp`를 두고 묶음에서 `art("<이름>", …)`으로 부른다. 어떻게 보일지는 `looks.ts`에 적는다.
- 색이 있는 그림은 `play/public/effects/<이름>.webp`(앞에 `fx_` 없음)로 두고 `sprite`, `stamp`, `stroke`, `projectile`, `clip` 단계로 부른다. `rin_flame_burst.webp`, `jezebel_web.webp`가 그 예다. 한 캐릭터만 쓰는 큰 장면에 알맞다.
- 용량은 한 장에 10~60KB를 목표로 한다. 넣는 도구는 768px 안팎으로 저장한다. 묶음을 받을 때 그 캐릭터가 쓰는 그림을 미리 받는다.

## 6. 파티클과 움직임 고치기

### 제자리 그림: `ENERGIES`와 `FORM`, `PAINTED`

`looks.ts`의 값이 뜻하는 것은 이렇다.

| 값 | 뜻 |
|---|---|
| `ink` | 그림 자체의 세기(0~1) |
| `blur` | 번짐. 1이면 형체만 남은 빛 |
| `warp` | 일렁임. 불은 0.1, 얼음은 0.012쯤 |
| `dust` | 빛 알갱이의 양 |
| `gather` / `scatter` | 바깥에서 모여드는 정도 / 흩어지는 정도 |
| `rise` | 흩어지며 떠오른다(+), 떨어진다(-) |
| `shed: [프리셋, 수]` | 그림이 지나간 자리에서 떨어지는 파티클. 베기의 불티, 불의 불꽃 |
| `pop: [프리셋, 크기]` | 나타나는 순간 가운데에서 터지는 파티클 |

`ENERGIES`에 있는 이름은 형체가 없는 기운으로, 없는 이름은 사물(`FORM`)로 그린다. `PAINTED_ART`에 있으면 `PAINTED`가 먼저다.

### 날아가는 것: `COMETS`

```ts
dagger: { base: BLADE },                      // 은빛 꼬리, 베이는 착탄, 곧게, 머리에 단검 그림
droplet: { trail: "bloodTrail", impact: "bloodHit", head: 0.55, arc: 0.2 },
```

`trail`은 지나간 길에 촘촘히 뿌리는 프리셋, `impact`는 닿는 순간의 프리셋, `head`는 머리의 빛 크기, `arc`는 좌우로 휘는 정도, `lift`는 솟는 정도다. `sprite`를 주면 머리에 그림을 얹는다(`dir` 나는 쪽을 봄, `spin` 돌며 남, `up` 똑바로 섬).

### 프리셋 만들기

`particles.ts`의 `PRESETS`에 더한다. 한 프리셋은 알갱이 층 여러 개다. 사용자가 좋아하는 미사일의 꼬리와 폭발은 `exhaust`와 `blast`이니 이것을 기준으로 삼는다.

```ts
/** 미사일 분사: 짧은 불꽃과 오래 남는 회색 연기 */
exhaust: [
  { shape: "glow", count: 1, speed: [2, 8], life: [0.16, 0.3], size: [1, 1.5], sizeEnd: [0.2, 0.4], colors: [[FIRE_HOT, FIRE]], drag: 4 },
  { shape: "smoke", count: 1, speed: [1, 5], life: [0.45, 0.8], size: [0.7, 1], sizeEnd: [2.2, 3.2], colors: [[[200, 200, 210], [110, 110, 125]]], g: -4, drag: 2, alpha: 0.4, jitter: 0.3 },
],
```

- 크기와 속도의 단위는 vmin(화면 짧은 변의 1%)이고 시간은 초다. `[최소, 최대]` 사이에서 고른다.
- `shape`: `glow` 흰 심이 있는 빛, `fire` 심 없는 부드러운 빛(겹치면 불길이 된다), `spark` 꼬리 있는 불티, `smoke` 연기, `ring` 충격파, `shard` 조각, `star` 별, `flake` 눈송이, `feather` 깃털(꽃잎도 이것), `dot` 방울, `note` 음표, `heart` 하트, `card` 카드 조각.
- `g`는 아래로 당기는 힘(음수면 떠오름), `drag`는 느려지는 정도, `wobble`은 흔들림, `jitter`는 시작 자리를 흩는 폭, `stagger`는 늦게 나오는 범위, `implode`는 안으로 모이기다.
- 색은 부르는 쪽이 `color`로 바꿔 입힌다. 연기는 그 색이 살짝 도는 어두운 색이 된다.
- 좋아 보이는 구성은 층을 나누는 것이다. 짧고 밝은 섬광(0.2초), 충격파(0.35초), 빠른 불티(0.4초), 번지는 빛 안개(0.7초), 오래 떠도는 빛가루(1.2초)처럼 수명을 다르게 준다.

한도는 파티클 2,600개(`MAX_PARTICLES`), 그림 60장(`MAX_ITEMS`), 그림 하나의 알갱이 760개(`DUST`)다. 한꺼번에 여러 발을 쏘면 `gap`이 꼬리를 성기게 해 넘치지 않게 한다. 화면을 가리지 않게, 카드 글자를 오래 덮지 않게 한다.

## 7. 카드마다 다르게 하기

카드 데이터는 `fx/packs/<캐릭터>.ts`의 `cards`에 카드 코드로 적혀 있다.

```ts
"ST5-006": E.on(
  hit("울브즈", slash(-20, { size: 2.6 }), p("claw", 0.8)),           // 맞았을 때
  { n1: E.cast("claws", E.strike("fangs", 1, { size: 1.4 })) },       // ① 효과: 발동 그림 + 데미지 때 이빨이 날아간다
),
```

(위 예는 형식을 보이려고 줄인 것이다. 실제 값은 파일에서 본다.)

- `hit(이름, …)`은 히트와 카운터, `act(이름, { hit, counter, dodge, guard, clash, … })`는 순간마다 다르게.
- `E.cast(그림, …)`은 떠 있는 카드에 그림을 띄우고 뒤의 단계를 잇는다. 색은 `["flame", FIRE]`처럼 준다.
- 단계 값: `size` `x` `y`는 카드 높이 배율, `t`와 `ms`는 1배속 밀리초, `angle`은 도, `c`는 색(RGB 또는 색상각).
- 그림이 상대를 향하는 것이 기본이다. 글자나 얼굴처럼 바로 서야 하면 `aim: false`.

캐릭터 이름과 파일의 짝은 `fx/loader.ts`의 `PACK_OF`에 있다.

## 8. 시기 규칙 (깨지 않는다)

사용자가 여러 번 확인하고 고친 부분이다.

- **타격은 데미지가 처리되는 순간에 보인다.** 판정 때 미리 때리지 않는다. 숫자는 맞은 자리에서, 닿는 순간에 나온다.
- 공격은 상대 배틀 존이 아니라 **상대 손패 쪽(명치)** 을 친다.
- 효과 연출은 세 순간으로 나뉜다. 발동할 때는 떠 있는 카드에 상징만, 결과는 실제로 일어날 때 낸다.

| 도우미 | 나오는 때 |
|---|---|
| `E.cardsTo` `E.fetch` `E.leave` `E.discard` `E.shatter` `E.breaking` `E.travel` `E.onMove` | 카드가 실제로 옮겨지거나 부서질 때 (`move` 꼬리표) |
| `E.drain`과 묶음의 `counters` | 카운터가 실제로 줄 때, 배경에서 사라지는 그 자리에 (`spent`) |
| `E.strike` `E.onHit` `E.onHurt` `E.bleed` | 데미지가 실제로 들어갈 때마다 (`dealt`) |

- 이 꼬리표가 붙은 단계에서 `t: 0`은 그 일이 일어나는 순간이다. 날아가는 그림은 엔진이 `ms`만큼 먼저 쏴 0에 닿게 한다. **`ms`를 바꿔도 시기는 저절로 맞는다.** 미사일이 닿기까지의 시간을 엔진 안에서 따로 바꾸면 숫자와 어긋난다.
- 마무리 데미지는 숫자 없이 닿는 순간 VICTORY(무승부면 FINISH)로 넘어간다. 진 쪽 화면은 DEFEAT이다.
- 500 이상의 타격은 화면이 흔들린다.

## 9. 확인하는 법

가장 빠른 것은 픽스처 화면이다(3 참고). 여러 장을 한꺼번에 볼 때는 스크린샷 도구를 쓴다. 개발 서버가 떠 있어야 하고, 찍는 동안 `play/src`를 고치면 화면이 새로 고쳐져 장면이 빠진다. 시험 삼아 찍을 때는 `--out`으로 다른 폴더를 준다.

효과를 번호마다 찍는다.

```powershell
.venv\Scripts\python.exe scripts\play_fx_shots.py 울프 --effects --out .temp\fx
```

데미지를 주는 효과를, 숫자가 나온 순간에 찍는다. 이때 그림이 닿아 있어야 한다.

```powershell
.venv\Scripts\python.exe scripts\play_fx_shots.py 울프 --hits --out .temp\fx
```

카드 한 장을 원하는 때에 크게 찍는다.

```powershell
.venv\Scripts\python.exe scripts\play_fx_shots.py 린 --only CRS-AT-001 --moments hit counter --at 300 hit+0 hit+200 --tile 420 --cols 1 --out .temp\fx
```

그 밖에 `--side opp`(상대가 쓸 때), `--view 1280x720`(가로 화면)이 있다. 기본은 휴대폰 세로다.

이펙트를 바꾸면 다음을 본다.

1. 휴대폰 세로와 PC 가로에서 크기가 알맞은가.
2. 내가 쓸 때와 상대가 쓸 때 방향이 맞는가.
3. 카드와 체력 숫자를 너무 오래 가리지 않는가.
4. 콘솔에 `[fx]` 경고나 셰이더 오류가 없는가.
5. 여러 발이 한꺼번에 나오는 카드(양극 유성연섬권 `PMP-AT-037`, 12연타)에서도 끊기지 않는가.

## 10. 막히기 쉬운 곳

- 스크린샷에서 맨 처음 장면이 비면 그림을 아직 못 받은 것이다. 다시 찍으면 나온다.
- `fx/loader.ts`를 고친 뒤 일부 연출만 안 나오면 개발 서버를 다시 띄운다. 개발 모드에서만 생긴다.
- 뒤에 가려진 브라우저 탭에서는 애니메이션이 멈춘다. 확인할 탭을 앞에 둔다.
- 그림을 바꿨는데 옛 그림이 나오면 강력 새로 고침(Ctrl+Shift+R)을 한다.
- 그림 이름을 틀리면 조용히 아무것도 안 나온다. 파티클 프리셋 이름은 콘솔에 `[fx]` 경고로 알려 준다.
- 연출 편집기(`&studio`)는 `move`, `spent`, `dealt` 꼬리표를 모른다. 그 단계를 편집기로 내보내지 말고 묶음 파일에서 고친다.
- 「밤의 장막」과 「처형의 밤」은 `anim/cardFx.ts`의 특별 장면이라 묶음에 적어도 나오지 않는다.

## 11. 반드시 지킬 것

이 저장소에서는 **다른 작업이 같은 폴더에서 함께 진행 중**이다.

- 이펙트와 상관없는 변경은 되돌리거나 커밋하지 않는다. `.claude/launch.json`, `LumenGG/battlelog/`(아래 한 파일 빼고), `docs/characters/`, `scripts/ai_research/`는 다른 작업의 것이다.
- `git add -A`, `git stash`, `git checkout .`, `git clean`을 쓰지 않는다. 파일을 하나씩 골라 담는다.
- 커밋과 푸시는 사용자가 말했을 때만 한다. 배포는 사용자가 직접 한다.
- 커밋 메시지는 한국어 conventional 형식이다. 예: `feat(play): 베기와 폭발 그림을 생성 이미지로 바꾼다`
- `LumenGG/SECRET_KEYS.py`는 열거나 커밋하지 않는다. DB는 운영 DB일 수 있다. `migrate`, `--apply`, `publish_*`처럼 데이터를 바꾸는 명령은 먼저 사용자에게 묻는다.
- 루트의 엑셀 파일은 원본 자료이므로 고치지 않는다.
- 카드 이름과 캐릭터는 실제 게임의 것이다. 카드 그림을 생성 이미지로 바꾸지 않는다. 바꾸는 것은 이펙트 그림뿐이다.

이펙트 작업에 속하는 파일:

```
play/src/anim/        art.ts boardFx.ts charFx.ts particles.ts playback.ts counterSpots.ts looks.ts
play/src/fx/          effectKit.ts loader.ts recipe.ts types.ts moveSteps.ts packs/*.ts
play/src/dev/         CardFxPanel.tsx shot.ts FxPreview.tsx capture.ts studio/preview.ts
play/src/             styles.css의 .fx-* 부분
scripts/              capture_play_fx.mjs play_fx_shots.py export-play-fixtures.ps1 import_fx_images.py draw_effects.py
play/public/effects/    그림
LumenGG/battlelog/management/commands/export_fx_cards.py
docs/                 FX_HANDOFF.md PLAY_FX_PACKS.md fx-art/ fx-shots/
```

### 배포용으로 빌드할 때

`LumenGG/static/play/`는 빌드 결과물이고 소스와 따로 커밋한다. 작업 폴더에는 남의 미완성 코드가 섞여 있을 수 있으므로, **소스를 커밋한 뒤 그 커밋으로 만든 별도 worktree에서** 빌드한다. 아래 명령은 하나하나 저장소 루트에서 시작한다.

```powershell
git worktree add --detach ..\LumenGG-fxbuild HEAD
```

```powershell
cmd /c mklink /J ..\LumenGG-fxbuild\play\node_modules play\node_modules
```

```powershell
cd ..\LumenGG-fxbuild\play; npm run build:django
```

빌드한 뒤 개발용 코드가 섞이지 않았는지 본다. 아무것도 나오지 않아야 한다.

```powershell
Get-ChildItem ..\LumenGG-fxbuild\LumenGG\static\play -Recurse -Filter *.js | Select-String -List 'fx-studio|CondEditor|fxs-cond|__fxCapture|fx-cards.json|fx_shot'
```

worktree에서 `LumenGG/static/play`만 `build(play): …`로 커밋하고, 원래 폴더에서 `git merge --ff-only <커밋>`으로 가져온다. 치울 때는 **연결부터 끊는다.** 그러지 않으면 원래 `node_modules`까지 지워질 수 있다.

```powershell
cmd /c rmdir ..\LumenGG-fxbuild\play\node_modules
```

```powershell
git worktree remove --force ..\LumenGG-fxbuild
```

## 12. 권하는 순서

1. 픽스처 화면에서 린, 울프, 핀프, 이제벨 카드를 몇 장씩 틀어 지금 느낌을 본다.
2. `burst`, `ring`, `smoke`, `sweep`, `arc`, `cut`, `swirl`, `shards`, `crack`(1번 모음)을 만들어 넣고 사용자에게 보여 준다. 여기서 방향이 정해지면 나머지는 같은 결로 간다.
3. 2번(불·번개·얼음)과 4번(발톱·이빨·주먹)을 이어서 한다. 공격 연출이 대부분 바뀐다.
4. 그림이 들어온 이름마다 `looks.ts`의 `shed`, `dust`, `warp`를 맞춘다.
5. 나머지 모음을 넣고, 스무 캐릭터를 `--effects`로 찍어 훑는다.
6. 휴대폰에서 프레임을 확인하고 필요하면 한도를 낮춘다.
7. `docs/fx-shots/`를 다시 찍고, 사용자가 말하면 커밋과 빌드를 한다.
