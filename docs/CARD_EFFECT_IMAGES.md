# 카드 연출 이미지·영상

대전 화면의 카드 전용 연출(`play/src/anim/cardFx.ts`, `play/src/components/CardFx.tsx`)에 쓰는 그림과 영상이다.
그림·영상은 Gemini(나노바나나·Veo)로 사용자가 만들고 검수한다. 코드는 파일이 들어오면 붙인다.

카드 일러스트(기본·어나더·SR·SP)와 토큰 카드에서 모티프를 가져왔다. 항목마다 근거 카드를 적었다.

카드 대부분이 쓰는 빛 그림 `fx_*`(79장)은 여기 없다. `scripts/draw_effects.py`가 코드로 그리는 흑백 그림이고, 색은 화면에서 입힌다([PLAY_FX_PACKS.md](PLAY_FX_PACKS.md) 「빛 그림」).

## 현황(2026-12-11)

| 카드 | 연출 | 그림 |
|---|---|---|
| 블랙 다트 | 방어·회피를 무시하고 들어가면 원+십자 광원 → 다트가 상대 카드에 꽂히고 균열 | `viola_dart_flare`·`viola_dart`·`viola_dart_crack` |
| 니들 스파이크 | 방어를 무시하고 들어가면 가시가 하나씩 솟아 상대 카드를 뚫고 파편 | `viola_needle`·`viola_needle_burst` |
| 매혹 | 무효인 동안 양쪽 패시브 카드가 흑백, 위로 하트 연기 | `viola_charm_smoke` |
| 팜므파탈 | 루멘 존에 있는 동안 필드 배경, 다음 리커버리에 소모될 은연 등불이 깜박인다 | 배경 `backdrops/viola_femme_fatale` |
| 매튜드 | 은연 카운터 하나당 등불 하나(CSS, 그림 없음) | — |
| 엔드리스 발라레 | **꺼 둠**(`cardFx.ts`의 `BALLARE_RIBBON_ENABLED`). ② 처리 뒤 레디로 돌아갈 때 천 띠가 오른쪽에서 들어와 페이즈 강조 표시를 레디로 옮기는 연출이 있으나 아쉬워서 더 나은 방식을 정할 때까지 쓰지 않는다 | `viola_ballare_ribbon`·`viola_ballare_sparkle` |

| 타오 패시브 | 필드 양쪽에 음양 마크. 음이면 음 반쪽(파랑), 양이면 양 반쪽(주황), 조화면 두 반쪽이 돌며 합쳐져 태극 | SVG(그림 없음) |
| 타오 「손」 판정 기술 | 히트·카운터 때 부딪히는 순간 상대 배틀 존에 발바닥 젤리가 꾹 박힌다 | `tao_paw` |
| 패왕포효권 -발- | 방어할 때 부딪히는 순간 내 배틀 존 앞에 젤리 두 손이 펼쳐지고 푸른 선이 소용돌이치며 퍼진다 | `tao_paw`(좌우로 두 번)·`tao_guard_ripple` |
| 패왕포효권 -동- | 히트·카운터·콤보, ① 발동 때 카드가 살짝 물러났다가 상대에게 빔. ①이면 빔 뒤에 브레이크 | `tao_beam` |

| 울프 하울링 | 필드 오른쪽 빈 자리에 푸른 상흔으로 카운터를 센다. 1~4개는 세로, 5개째는 네 줄을 가로로 긋는다 | `wolf_scar` |
| 울프 위압 | 상흔이 지워지고 푸른 밤하늘이 깔리며 달이 뜬다. 꺼지면 달이 지고 배경이 사라진다 | 배경 `backdrops/wolf_night_blue`·`wolf_moon` |
| 처형의 밤 | 발동하면 얼티밋 컷인 뒤 그 턴 동안 붉은 밤으로(위압 중이면 색만 바뀌고, 아니면 달이 뜨며 켜진다) | 배경 `backdrops/wolf_night_red`·`wolf_moon` |
| 펜리르 스틱스 | 콤보로 이어지면(카운터·캐치 히트) 상대 배틀 존을 X자로 베어 긁고 푸른 상흔이 남는다 | `wolf_claw` |
| 제트 라이징 | 히트·카운터 때 상대 카드를 아래에서 위로 긁어 올리고 푸른 상흔이 남는다 | `wolf_claw` |

| 요한 홀짝 선언 | 선언 결과 때 선언한 쪽의 효과 카드 자리에 예언 마법진이 돌며 나타나고, 맞히면 금빛, 틀리면 붉은 균열 | `yohan_oracle_circle`·`viola_dart_crack` |
| 이제벨 거미 | 거미 토큰 수만큼 필드 오른쪽 위에서 거미가 실을 타고 내려온다. 스파이더링 브루드 적중 때 거미줄, 머시풀 럴러바이 때 거미가 상대 리스트에서 기어 오고 한 마리당 타격 | `jezebel_spiderling`·`jezebel_web`·`hit_spark` |
| 린 불씨 | 불씨 카운터 수만큼 필드 오른쪽에 불씨(CSS). 한꺼번에 셋 이상 없어지면 가운데로 모여 폭발. 나찰폭염사왕 적중 때 큰 불꽃 폭발 | `rin_flame_burst` |
| 무영 | 폭우참 연타마다 깃털 칼날이 날아와 꽂힌다. 극검 -무영참- 적중 때 화면을 가르는 푸른 불꽃 베기 | `muyoung_feather`·`muyoung_slash` |
| 부쿠키 | 서리가 걸린 쪽 배틀 존 카드에 성에 테두리. 냉기 방출로 상대가 FP를 잃으면 얼음이 깨진다. 설국으로 막으면 눈보라가 화면을 쓸고 지나간다 | `bukuki_frost_edge`·`bukuki_ice_burst`·`bukuki_snow` |
| 핀프 | ARM·LEG·OPTION 파츠가 루멘 존에 붙으면 조준·조립 표시. 스핀 드릴 연타마다 드릴이 꽂힌다 | `finf_assemble`·`finf_drill` |
| 미녕이 너 내가 찍었어 | 상대 루멘 존으로 보내면 그 자리에 도장이 꾹 | `minyeong_mark` |
| CMYK 세트 | 세트된 기술 위로 음표가 터진다(시안·마젠타·노랑·흰색 순서로 색이 바뀐다) | `cmyk_notes` |
| 니아 캐논·블래스트 | 적중(블래스트는 콤보 포함) 때 카드가 물러났다가 화면 끝까지 포격(타오 빔과 같은 방식) | `nia_cannon` |

2차 그림 15장은 제미나이에 [`docs/gemini/CARD_EFFECT_IMAGES_BATCH2.md`](gemini/CARD_EFFECT_IMAGES_BATCH2.md) 하나만 넣어 만든다. 받은 그림은 모두 `play/effects-src/`에.

- 하지 않기로 한 것: 아리나 바트망·씬 녹턴 연출, 캐릭터가 들어간 컷인 그림·영상, 매혹 자물쇠, 은연 문장 그림.
  (`viola_charm_lock`·`viola_bond_crest`는 만들었지만 쓰지 않는다.)
- 변환: `.venv\Scripts\python.exe scripts\build_effects.py` → `play/public/effects/`. 쓰는 그림 목록은 스크립트의 `TARGETS`.
- 코드: `play/src/anim/boardFx.ts`(다트·가시·천 띠), `components/Board.tsx`(하트 연기), `components/PassiveBackdrop.tsx`(등불).

아래는 그림을 만들 때 쓴 프롬프트다.

## 두 종류의 그림

연출이 **보드 위 실제 카드 자리**에서 움직이는 것(다트가 상대 방어 카드에 꽂힘, 패시브 칸이 잠김, 페이즈 표시를 옮김)은
영상 한 편으로는 위치를 맞출 수 없다. 그래서 **낱장 그림(스프라이트)** 을 만들고, 움직임·위치는 코드가 정한다.

| 바탕 | 쓰는 것 | 화면에서 | 프롬프트에 들어간 말 |
|---|---|---|---|
| **검정** `#000000` | 빛·불꽃·연기·균열처럼 스스로 빛나는 것 | `screen` 합성으로 검정이 사라지고 빛만 남는다(패시브 배경과 같다) | `Pure black background` |
| **초록** `#00FF00` | 다트·자물쇠·천처럼 **어둡거나 불투명한 물체** | Claude가 초록을 지워 투명 PNG로 만든다(크로마키) | `solid flat chroma-key green background` |

초록 바탕 그림의 검수 기준(크로마키가 깨끗하게 되려면):

- 바탕이 **한 가지 초록으로 평평**할 것(그림자·그러데이션·바닥 반사 없음).
- 물체 가장자리가 또렷할 것. 물체 주변으로 번지는 빛(글로우)은 **그리지 않게** 했다. 빛은 코드가 덧입힌다.
- 물체 안에 초록이 없을 것.

## 넣는 곳

- 그림: `play/effects-src/<이름>.png`(git에 올리지 않는 폴더). 잘라내기·크로마키·webp 변환은 Claude가 한다.
- 영상: `play/effects-src/<이름>.mp4`. 쓸 구간(예: 2.0~4.5초)을 알려 주면 그 부분만 자른다(ffmpeg 설치가 필요하다).

## 공통

카드를 첨부할 때는 **일러스트 부분만 잘라서** 올린다(틀·글자·「LUMEN CONDENSOR」 워터마크가 따라 그려지지 않게). 프롬프트 맨 끝에:

```
Use the attached card illustration only as a reference for the shape and colors of the described object. Do not copy the character, the card frame, logos, watermarks or any text.
```

모든 프롬프트에 「글자·숫자·로고·틀 금지」가 들어 있다. 결과에 글자나 워터마크가 보이면 `Remove all text and watermarks.`로 다시 요청한다.

---

## 비올라

### 블랙 다트 — 조준 광원과 꽂히는 다트

**조건**: 블랙 다트(ST6-004)가 효과로 상대 방어·회피를 막고 히트·카운터했을 때.

**근거**: 기본 ST6-004의 충돌점과 어나더 CRS-AT-039의 눈앞에 뜬 **원 안의 십자 광원**(조준 고리 + 십자 빛). 어나더 대사 「이건, 좀 따끔할 거야…」.

**연출 흐름**(코드)

1. 블랙 다트 카드 위에 **원 + 십자 광원**이 켜진다. 고리가 줄어들며 상대 방어 카드 쪽을 조준하듯 회전.
2. 광원이 번쩍이는 순간 **다트**가 블랙 다트 카드에서 상대 방어 카드로 곧게 날아간다(보라 꼬리).
3. 다트가 상대 방어 카드에 **비스듬히 꽂히고**, 꽂힌 자리에서 **보라 균열**이 퍼진다. 카드가 한 번 흔들리고 다트·균열은 판정 연출이 끝날 때까지 남는다.

| 파일 | 바탕 | 비율 | 첨부 |
|---|---|---|---|
| `viola_dart_flare` 원+십자 광원 | 검정 | 1:1 | CRS-AT-039 일러(눈앞의 고리 부분) |
| `viola_dart` 다트 | 초록 | 21:9(가로로 긴 다트) | ST6-004 일러 |
| `viola_dart_crack` 꽂힌 자리 균열 | 검정 | 1:1 | — |

`viola_dart_flare`

```
Square image, 1:1. Pure black background (#000000) everywhere.
In the exact center, a glowing lens-flare sight: a thin, perfectly round ring of violet-white light, and inside it a sharp four-pointed cross-shaped star flare whose long horizontal and vertical rays extend past the ring, with a bright white core. Soft lilac and magenta bloom, a few tiny sparkles. Symmetrical and clean, like a sniper's glint seen in the dark.
No text, letters, numbers, logos, frames or borders.
```

`viola_dart`

```
Wide image, 21:9. Solid flat chroma-key green background (#00FF00) filling the entire image, no shadows, no gradient, no floor, no reflections.
In the center, a single slender throwing dart lying perfectly horizontal and pointing to the right: a long needle-sharp black steel tip, a thin glossy black shaft with fine violet metallic engraving, and small elegant tail fins shaped like violet bat wings at the left end. Crisp, sharp edges; no glow, no motion blur, no particles around it. The dart fills about 80% of the image width.
No green anywhere on the dart. No text, letters, logos, frames or borders.
```

`viola_dart_crack`

```
Square image, 1:1. Pure black background (#000000) everywhere.
A spider-web pattern of cracks made of glowing violet and white light, radiating from a single bright impact point in the exact center, as if a hard surface of glass or stone has been pierced there. The cracks are thin and sharp, brighter near the center and fading toward the edges, with a few tiny glowing shards. 
No text, letters, numbers, logos, frames or borders.
```

### 니들 스파이크 — 하나씩 솟는 가시

**조건**: 니들 스파이크(AWL-AT-042)가 FP 2로 상대 방어를 막고 히트·카운터했을 때.

**근거**: 어나더 PMP-AT-030의 바닥에서 솟은 **얼음·수정 결정**, 기본 AWL-AT-042의 분홍 스포트라이트. 대사 「…안 놓쳐, 절대로…」.

**연출 흐름**(코드): 니들 스파이크 카드에서 상대 카드 방향으로 **가시가 하나씩 차례로** 튀어나온다(앞의 가시보다 조금 더 멀리, 조금 다른 각도로).
마지막 가시가 상대 방어 카드를 관통하는 순간 **관통 파편**이 터지고 방어 카드가 흔들린다.
가시 그림은 한 장을 돌리고 늘여서 여러 번 쓴다.

| 파일 | 바탕 | 비율 | 첨부 |
|---|---|---|---|
| `viola_needle` 가시 한 개 | 검정 | 21:9(오른쪽을 향한 가로 가시) | PMP-AT-030 일러(바닥 결정 부분) |
| `viola_needle_burst` 관통 파편 | 검정 | 1:1 | 같음 |

`viola_needle`

```
Wide image, 21:9. Pure black background (#000000) everywhere.
A single long, thin crystal spike lying perfectly horizontal and pointing to the right, like an icicle or a shard of violet quartz: a wide faceted base at the left edge tapering to an extremely sharp needle point at the right. Translucent lilac and pale pink crystal with bright white edges and inner facets catching light, a faint magenta glow along it. The spike fills about 85% of the image width and stays thin (about one tenth of the image height at its base).
No other objects. No text, letters, numbers, logos, frames or borders.
```

`viola_needle_burst`

```
Square image, 1:1. Pure black background (#000000) everywhere.
A burst of piercing impact seen from the side: from the center, many small sharp crystal shards and glittering ice splinters explode outward toward the right side of the image, with a bright white flash at the center and thin lilac-pink streaks of light. Crisp, fast and sharp, not smoky.
No text, letters, numbers, logos, frames or borders.
```

### 매혹 — 하트 연기와 잠금

**조건**: 매혹(AWL-SP-003)이 루멘 존에 있는 동안 양쪽 패시브(특성)가 무효.

**근거**: 기본 AWL-SP-003·SR RFS-AT-037의 비올라 뒤로 크게 피어오른 **분홍 하트 모양 연기**, 대사 「…♡…」.

**연출**(코드): 매혹이 놓이면 양쪽 패시브 칸으로 **하트 연기**가 피어올라 칸을 감싸고, 그 위에 **잠금 표시**가 찰칵 닫힌다.
무효인 동안 하트 연기는 천천히 일렁이며 남고, 패시브 카드는 어둡게, 패시브 상태 표시·패시브 배경은 흐려진다(지금과 같다). 매혹이 없어지면 자물쇠가 열리며 연기가 흩어진다.
(지금의 강철 사슬·「무효」 글자를 이것으로 바꾼다.)

| 파일 | 바탕 | 비율 | 첨부 |
|---|---|---|---|
| `viola_charm_smoke` 하트 연기 | 검정 | 3:4(세로 카드 칸 위) | AWL-SP-003 일러(하트 연기 부분) |
| `viola_charm_lock` 잠금 표시 | 초록 | 1:1 | AWL-SP-003 일러 |

`viola_charm_smoke`

```
Portrait image, 3:4. Pure black background (#000000) on every edge and corner.
A soft cloud of glowing pink and magenta smoke that curls up from the bottom and gathers into the shape of a large heart in the upper middle, the heart's outline gently wispy, with a few tiny sparkles and pink particles drifting inside. Translucent, dreamy and seductive; the very center of the heart is slightly darker so a small icon can sit there.
No text, letters, numbers, logos, frames or borders.
```

`viola_charm_lock`

```
Square image, 1:1. Solid flat chroma-key green background (#00FF00) filling the entire image, no shadows, no gradient, no reflections.
In the center, a small cute but elegant padlock: the body is a glossy heart shape in rose-pink and magenta enamel with a thin gold rim, a heart-shaped keyhole in the middle, and a closed golden shackle on top. Clean crisp edges; no glow around it, no particles.
No green anywhere on the padlock. No text, letters, logos, frames or borders.
```

### 팜므파탈 — 다음 리커버리에 소모될 은연이 깜박인다

**조건**: 팜므파탈(CB01-AT-020)이 루멘 존에 있는 동안. 리커버리 페이즈마다 은연 카운터 1개를 소모한다(매혹도 있으면 하나 더).

**연출**(코드): 비올라 필드 배경의 **은연 문장**(아래 매튜드) 중 다음 리커버리에 소모될 문장이 계속 **어두워졌다 밝아졌다** 한다.
실제로 소모되면 그 문장이 깨져 사라진다(`viola_bond_break`). 새 그림은 필요 없다. 아래 매튜드의 문장 그림을 쓴다.

필드 배경과 등장 영상(선택, 앞서 제안한 것)은 아래 「컷인 영상(선택)」에 있다.

### 매튜드 — 은연의 문장

**조건**: 은연 카운터 개수(상한 3). 쓰면 하나씩 꺼진다.

**근거**: **토큰·카운터 카드 CB03-CS-010 「비올라」**의 은연 문장(왕관 모양 뾰족 장식, 가운데 수정 마름모, 펼친 박쥐 날개, 세 갈래 곡선, 아래로 뻗은 고딕 십자 가시)과 보라 별하늘·안개.

**연출**(코드): 지금의 빛 구슬 자리에 **은연 문장 세 개**. 얻으면 문장이 빛나며 떠오르고, 쓰면 가운데 수정이 금 가며 보라 안개로 흩어진다.

| 파일 | 바탕 | 비율 | 첨부 |
|---|---|---|---|
| `viola_bond_crest` 은연 문장 | 검정 | 1:1 | CB03-CS-010 — **문장 부분만** 잘라서(워터마크가 문장 위에 겹친다. 결과에 남지 않았는지 꼭 확인) |
| `viola_bond_break` 문장이 깨짐(영상, 선택) | 검정 | 1:1 또는 16:9, 0.9초 | 위 그림 |

`viola_bond_crest`

```
Square image, 1:1. Pure black background (#000000) everywhere, no stars, no mist in the background.
In the center, a single ornate emblem made of glowing violet light, redrawn faithfully from the attached card: a small spiky crown-like crest on top, a faceted crystal diamond in the middle, spread bat wings to the left and right, three curved lobes below the wings, and sharp gothic cross-shaped spikes pointing downward. Lilac and violet glow with soft bloom, crisp silhouette, symmetrical.
Remove the "LUMEN CONDENSOR" watermark and all text completely. No letters, logos, frames or borders.
```

`viola_bond_break`(Veo, 그림을 첨부. 없으면 코드로 흩어지게 한다)

```
Starting from the attached image, on a pure black background. The emblem flares brightly once, then a crack runs through the crystal diamond in its center; the emblem shatters into violet light dust and thin wisps of purple mist that drift outward and fade, leaving pure black. Camera static. Short and crisp. No text, no UI.
```

### 엔드리스 발라레 — 천 띠가 레디로 데려간다

**조건**: ② 콤보 타임 종료 효과로 배틀 존의 카드를 패로 되돌리는 처리가 **끝난 뒤**(이어서 레디 페이즈를 다시 한다).

**근거**: 기본 DFR-AT-020의 춤추는 세 비올라와 몸을 감는 **흐르는 천·리본**, 청록 별하늘과 빛의 고리. 대사 「끝나지 않는, 영원의 공연, 초대해줄게…」.

**연출**(코드): 화면 가장자리에서 **긴 천 띠**가 물결치며 다가와 가운데 줄의 **페이즈 표시**를 휘감고,
강조 표시(지금 페이즈 칩)를 끌고 **「레디」** 칩까지 옮겨 놓은 뒤 풀려 사라진다. 천의 물결은 코드가 일렁이게 만든다.

| 파일 | 바탕 | 비율 | 첨부 |
|---|---|---|---|
| `viola_ballare_ribbon` 천 띠 | 초록 | 21:9(가로로 긴 띠) | DFR-AT-020 일러(천·리본 부분) |
| `viola_ballare_sparkle` 띠에 붙는 반짝임 | 검정 | 21:9 | DFR-AT-020 일러(빛의 고리·별 부분) |

`viola_ballare_ribbon`

```
Wide image, 21:9. Solid flat chroma-key green background (#00FF00) filling the entire image, no shadows, no gradient, no reflections.
A single long ribbon of thin, semi-sheer silk fabric stretched horizontally across the whole width, gently waving in three or four soft S-curves, twisting once so both its lilac front side and deep violet back side show. Delicate silver-embroidered edges and a faint pattern of tiny stars woven into the fabric. The ribbon is about one fifth of the image height wide, and both ends taper softly and leave a little space at the left and right edges.
Clean crisp outline; no glow, no particles, no motion blur. No green anywhere on the fabric. No text, letters, logos, frames or borders.
```

`viola_ballare_sparkle`(천 띠를 따라 흐르는 빛)

```
Wide image, 21:9. Pure black background (#000000) everywhere.
A horizontal trail of sparkling light that flows in the same gentle S-curves as a waving ribbon: tiny cyan and lilac stars, small four-pointed glints and thin arcs of light like orbiting rings, densest along the middle of the trail and fading at both ends.
No text, letters, numbers, logos, frames or borders.
```

---

## 타오

타오 일러스트의 색: 음은 파랑·보라, 양은 주황(패시브 배경 `tao_yin`·`tao_yang`과 같다). 타오는 분홍 머리 고양이 소녀라 발바닥 젤리는 분홍.

### 음양 마크 — 그림 없음

필드 양쪽 끝에 같은 마크를 두고, 반쪽 모양(태극의 올챙이 모양)을 코드(SVG)로 그린다. 두 반쪽이 정확히 맞물려야 하므로 그림을 따로 만들지 않는다.
음 상태면 파랑 반쪽, 양 상태면 주황 반쪽만 천천히 돈다. 조화가 되면 두 반쪽이 돌아 들어와 하나의 원으로 맞물리고 테두리가 빛난다.

### 「손」 판정 히트·카운터 — 발바닥 젤리

**조건**: 타오가 쓴 손 판정 기술이 히트·카운터. **연출**(코드): 부딪히는 순간 상대 배틀 존 카드 위에 젤리가 위에서 꾹 눌러 찍히고(말랑하게 눌렸다 튐), 잠깐 남았다 사라진다.

### 패왕포효권 -발- 방어 — 젤리 두 손과 푸른 선

**조건**: 패왕포효권 -발-(UNC-AT-010)로 방어. **근거**: UNC-AT-010 일러의 타오 둘레를 감는 검은 붓선과 하늘색 실선 소용돌이.
**연출**(코드): 부딪히는 순간 내 배틀 존 앞에서 젤리 두 개(`tao_paw`를 좌우로 기울여)가 손바닥을 펼치듯 커지며 막고, 그 뒤로 푸른 선이 원을 그리며 퍼진다.

### 패왕포효권 -동- — 빔

**조건**: 패왕포효권 -동-(UNC-AT-007)이 히트·카운터, 콤보로 쓰임, ① 「방어되면 브레이크하고 500 데미지」 발동.
**근거**: UNC-AT-007 일러의 화면 왼쪽을 덮는 흰 빛 소용돌이(흰색·옅은 하늘·라벤더, 검은 붓선이 감긴다).
**연출**(코드): 카드가 상대 반대쪽으로 살짝 물러났다가, 상대 카드 쪽으로 빔이 화면 끝까지 뻗어 나간다. 빔은 카드 쪽이 가늘고 멀어질수록 넓어진다(그림의 가는 왼쪽 끝이 카드 쪽). ①이면 빔이 끝난 뒤 카드가 브레이크된다.

| 파일 | 바탕 | 비율 | 첨부 |
|---|---|---|---|
| `tao_paw` 발바닥 젤리 | 초록 | 1:1 | 타오 일러(색 참고, 선택) |
| `tao_guard_ripple` 퍼지는 푸른 선 | 검정 | 1:1 | UNC-AT-010 일러 |
| `tao_beam` 빔 | 검정 | 21:9(오른쪽으로 뻗는 가로 빔) | UNC-AT-007 일러 |

`tao_paw`

```
Square image, 1:1. Solid flat chroma-key green background (#00FF00) filling the entire image, no shadows, no gradient, no floor, no reflections.
In the center, a single cute cat paw seen straight from the palm side, like a soft squishy stamp: one large rounded pink paw pad (a soft triangle-heart shape) and four small round toe beans above it, all glossy, plump jelly-like pastel pink with soft white highlights, set on a short creamy-white fur paw outline around them. Symmetrical, filling about 75% of the image.
Clean crisp edges; no glow, no particles, no motion lines. No green anywhere on the paw. No text, letters, logos, frames or borders.
```

`tao_guard_ripple`

```
Square image, 1:1. Pure black background (#000000) everywhere.
A swirling burst of light radiating from the center like a deflected shockwave: many thin, sharp curved strokes of bright cyan and pale sky-blue light that sweep around the center in a spiral vortex, as if drawn with a fine brush, some long arcs and some short flicks, brightest near a ring around the center and fading toward the edges. The very center is empty and dark.
No text, letters, numbers, logos, frames or borders.
```

`tao_beam`

```
Wide image, 21:9. Pure black background (#000000) everywhere.
A single massive energy beam fired horizontally from the left edge toward the right, filling the whole width: a blinding white core, wrapped in swirling layers of pale sky-blue and lavender light that twist around it like a whirlwind, with thin dark ink-brush streaks spiraling along it. The beam starts wide and flared at the left and keeps a strong, slightly widening shape to the right edge, about one third of the image height thick.
No text, letters, numbers, logos, frames or borders.
```

## 울프

색: 위압·하울링은 차가운 파랑(하늘·은청), 처형의 밤은 진홍·자주(카드 DFR-AT-019 일러: 커다란 보름달, 진홍 구름, 첨탑 실루엣, 박쥐).

제미나이에 파일 하나만 넣어 다섯 장을 한 번에 만들 때는 [`docs/gemini/WOLF_IMAGES.md`](gemini/WOLF_IMAGES.md)를 쓴다(아래 프롬프트와 같은 내용, 카드 일러 첨부 없이 말로 설명).

### 하울링 — 다섯 줄 상흔

필드 오른쪽 빈 자리(배틀 존과 덱 사이)에 상흔 그림 한 장(`wolf_scar`)을 여러 번 쓴다. 카운터를 얻으면 위에서 아래로 그어지고(1~4개째는 세로로 나란히), 5개째는 네 줄을 가로지르며 그어진다. 카운터를 쓰면 상흔이 흐려지며 사라진다.

### 위압·처형의 밤 — 달이 뜨는 밤

위압이 켜지면 상흔이 지워지고, 하늘 배경(`wolf_night_blue`)이 서서히 깔리며 달(`wolf_moon`)이 아래에서 떠오른다. 꺼지면 달이 지고 배경이 사라진다.
처형의 밤이 발동하면 얼티밋 컷인 뒤 하늘이 붉은 그림(`wolf_night_red`)으로 바뀌고 달도 붉게 물든다. 효과가 끝나는 턴 끝에 원래대로 돌아간다.
달은 흰 그림 한 장을 코드가 파랑·빨강으로 물들인다. 두 하늘 그림은 **구도가 같아야** 색만 바뀌는 것처럼 보인다(빨강을 먼저 만들고, 그 그림을 첨부해 파랑으로 바꿔 달라고 한다).

### 펜리르 스틱스·제트 라이징 — 긁기

발톱 자국 그림(`wolf_claw`) 한 장을 돌려 쓴다. 펜리르 스틱스는 두 번 교차해 X자로, 제트 라이징은 아래에서 위로 긁어 올린다. 긁힌 자리는 잠시 푸른 상흔으로 남았다 사라진다.

| 파일 | 넣는 곳 | 바탕 | 비율 | 첨부 |
|---|---|---|---|---|
| `wolf_night_red` 붉은 밤하늘 | `play/backdrops-src/` | 어두운 하늘(검정에 가깝게) | 21:9 | DFR-AT-019 일러 |
| `wolf_night_blue` 푸른 밤하늘 | `play/backdrops-src/` | 같음 | 21:9 | 위에서 만든 `wolf_night_red` |
| `wolf_moon` 보름달 | `play/effects-src/` | 검정 | 1:1 | DFR-AT-019 일러(달 부분, 선택) |
| `wolf_scar` 상흔 한 줄 | `play/effects-src/` | 검정 | 9:16(세로) | — |
| `wolf_claw` 발톱 자국 | `play/effects-src/` | 검정 | 21:9(가로) | — |

`wolf_night_red`

```
Ultra-wide image, 21:9. A dark gothic night sky as a game background, seen from a high rooftop: deep crimson and wine-purple clouds drifting across a near-black sky, thin silhouettes of gothic spires, towers and broken rooftops along the bottom edge in solid black, a few small black bats flying in the distance, faint glowing red mist low between the towers.
Do NOT draw a moon. Keep the area around 70% from the left, at mid height, open dark sky with a soft red glow, because a large moon will be placed there.
The middle of the image stays dark and calm so cards and text on top remain readable. Mostly dark, glowing colors only in the clouds and mist.
No characters, no people, no wolves. No text, letters, logos, frames or borders.
```

`wolf_night_blue`(만든 `wolf_night_red`를 첨부)

```
Recreate the attached image with exactly the same composition, shapes, clouds, spires and bats, changing only the color palette: replace all crimson, red and purple tones with cold icy blue, steel blue and pale cyan, like a freezing moonlit night. Keep the black silhouettes and the dark sky. Keep the empty open area around 70% from the left where a moon will be placed.
No moon, no characters. No text, letters, logos, frames or borders.
```

`wolf_moon`

```
Square image, 1:1. Pure black background (#000000) everywhere.
A huge full moon in the exact center, filling about 70% of the image: pale silver-white, softly glowing, with faint gray craters and a gentle halo of white light around its edge that fades into the black. Neutral white and gray only, no color tint.
No clouds in front of it, no bats, no silhouettes. No text, letters, numbers, logos, frames or borders.
```

`wolf_scar`

```
Tall portrait image, 9:16. Pure black background (#000000) everywhere.
A single fresh claw gash torn vertically down the middle, like a deep scratch ripped into the darkness by a wolf's claw: a long, thin, jagged slash, sharp and narrow at both ends and slightly wider in the middle, glowing icy blue and white from inside with a cold cyan rim of light, tiny torn edges and a few small sparks. Slightly curved, top to bottom, filling about 85% of the image height.
No text, letters, numbers, logos, frames or borders.
```

`wolf_claw`

```
Wide image, 21:9. Pure black background (#000000) everywhere.
Three parallel claw slash marks swept horizontally across the image from left to right, as if a giant wolf claw just raked through the air: three long, thin, slightly curved glowing streaks of icy blue and white light, evenly spaced, each sharp at its tip on the right and frayed into fading cyan light trails at the left, with a few torn sparks.
No text, letters, numbers, logos, frames or borders.
```
