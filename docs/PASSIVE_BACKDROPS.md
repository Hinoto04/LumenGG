# 패시브 배경 연출 이미지

대전 화면(`/battlelog/play/`)에서 패시브 상태가 켜지면 그 플레이어의 필드 뒤에 배경 그림이 깔린다.
예: 리타가 어쌔신을 축복한 턴에는 리타 쪽 필드에 어쌔신 배경, 부쿠키가 상대에게 서리를 걸면 **상대** 필드에 서리 배경.
메뉴의 「패시브 배경 연출」로 끄고 켤 수 있다(기본은 켬, 기기마다 저장).

- 코드: `play/src/backdrops.ts`(상태 → 이미지 규칙), `play/src/components/PassiveBackdrop.tsx`
- 이미지: `play/public/backdrops/<이름>.webp`. 빌드하면 `LumenGG/static/play/backdrops/`로 복사된다
- 이미지가 아직 없으면 아무것도 보이지 않는다. 만든 것부터 하나씩 넣어도 된다

## 작업 순서

1. 아래 프롬프트를 Gemini(나노바나나)에 넣어 만든다. 같은 대화에서 이어 만들면 화풍이 맞는다(아래 「이어 만들기」).
2. 검수 기준에 맞는 것만 `play/backdrops-src/<이름>.png`로 저장한다. 이 폴더는 git에 올리지 않는다.
3. 변환: `.venv\Scripts\python.exe scripts\build_backdrops.py`
   - 가로 1600px webp로 줄이고(장당 100~200KB), Gemini 워터마크가 들어가는 오른쪽 아래 모서리를 검게 덮는다
4. `cd play; npm run build:django` 후 대전 화면에서 확인한다.

## 화면에 어떻게 보이나 (프롬프트를 이렇게 쓴 이유)

- **검은 바탕 + 빛으로 그린 그림**: 화면에서는 `screen` 합성을 써서 검은 부분은 사라지고 빛만 남는다.
  그래서 투명 PNG가 필요 없다. 바탕이 회색이나 남색이면 화면 전체가 뿌옇게 뜬다.
- **가로로 아주 긴 띠**: 필드 한쪽은 가로 화면에서 대략 5:1이다. 21:9로 만들어 위아래를 잘라 쓴다.
  중요한 모양은 세로 가운데에 둬야 잘리지 않는다.
- **가운데는 비운다**: 화면 가운데에는 배틀존 카드가, 양옆에는 초상·리스트가 놓인다. 그림은 그 사이로 비친다.
- **사람·캐릭터를 그리지 않는다**: 초상의 공식 일러스트와 겹치지 않도록 상징물·분위기만 그린다.
- 화면 톤은 어두운 회색(#111) 바탕, 강조색 금색 `#e0b45b`, 청록 `#5bbeb0`이다. 진하기는 화면에서 따로 줄인다.

## 모바일

따로 만들 필요는 없다. 한 장으로 PC·휴대폰 모두 쓴다.

| 화면 | 필드 한쪽 비율 | 그림이 보이는 범위 |
|---|---|---|
| PC·휴대폰 가로 | 약 5:1~6.6:1 | 가로 전체, 세로 가운데 약 35%(위아래가 잘림) |
| 휴대폰 세로 | 약 1.3:1 | 그림 전체를 줄여서 보여 준다(잘리지 않음) |

- 세로 화면에서 꽉 채우면 가운데 57%만 남아 좌우 모양이 사라지므로, 그림 전체를 줄여 넣는다. 남는 위아래는 검정이라 보이지 않는다.
- 그래서 모양은 **세로 가운데**에 두고(가로 화면에서 위아래가 잘린다), 너무 가는 선은 피한다(세로 화면에서 작아진다).
- 어떤 그림이 휴대폰 세로에서 너무 작거나 어색하면 그 그림만 세로용을 따로 만든다.
  이름은 `<이름>_tall`(예: `rita_assassin_tall.png`), 프롬프트의 `21:9 aspect ratio`를 `4:3 aspect ratio`로, 「left and right thirds」를 「upper-left and lower-right areas」로 바꾼다.
  만든 뒤 `play/src/backdrops.ts`의 `TALL_VARIANTS`에 이름을 적어야 쓰인다.

## 검수 기준

- [ ] 바탕이 완전한 검정이다. 네 모서리, 특히 오른쪽 아래가 검다
- [ ] 글자·숫자·기호·로고·테두리가 없다(Gemini가 룬 문자나 서명을 넣는 일이 잦다)
- [ ] 사람·얼굴·캐릭터가 없다
- [ ] 가운데 띠가 비교적 비어 있고, 모양이 위아래 끝에 붙어 있지 않다
- [ ] 너무 밝지 않다. 빛이 화면 절반 넘게 덮으면 카드가 안 읽힌다

## 공통 프롬프트

각 항목의 프롬프트는 이 공통 문단 + 「주제」 문단이다. 아래 항목들에는 둘을 합친 전체를 적어 두었으니 블록 하나를 그대로 복사하면 된다.

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
```

### 카드 이미지를 첨부할 때

카드 그림의 모양·색을 참고하면 좋은 항목에는 「첨부 요청」을 적었다. 그 카드 이미지를 Gemini에 함께 올리고, 프롬프트 **맨 끝에** 이 문장을 붙인다.
캐릭터나 카드 구도를 그대로 베끼지 않고 상징물·색만 가져오게 하는 문장이다.

```
Use the attached card image only as a reference for the motif shapes and color palette. Do not copy the character, the illustration, its composition, the card frame or any text from it; redraw the motif as glowing light on the pure black background described above.
```

- 「첨부 요청(꼭)」: 카드에 정해진 모양이 있어 글로 설명하기 어려운 것(예고장, 거미 토큰). 첨부 없이 만들면 실제 카드와 다른 모양이 나온다.
- 「첨부 요청」: 첨부하면 카드 쪽 분위기와 맞는다. 없어도 만들 수는 있다.
- 「첨부하면 좋음」: 그 캐릭터 대표 카드로 색감만 맞춘다. 선택.
- 첨부한 그림 속 인물이 결과에 들어오면 `Remove the person completely; keep only the light motif.`로 다시 요청한다.

### 이어 만들기

첫 장(예: `rita_guardian`)이 마음에 들면, 같은 대화에서 다음처럼 주제만 바꿔 요청하면 화풍이 맞춰진다.

```
Make another image in exactly the same style, composition rules and black background as the previous one. Theme: (아래 항목의 Theme 문단)
```

비율이 21:9로 안 나오면 `Same image, but as a wide 21:9 landscape.`로 다시 요청한다. 16:9도 쓸 수는 있다(위아래가 더 잘린다).

---

## 리타 — 레기온 축복

켜지는 조건: 루멘 페이즈에 축복한 레기온(`guardian`/`assassin`/`paladin` 상태). 세 레기온이 함께 켜지면(빛의 루멘) `rita_trinity`.

리타는 **레기온 인물을 직접 그린다**. 근거는 레기온 토큰 카드 세 장이다: 「가디언」 LMI-AT-056, 「어쌔신」 LMI-AT-057, 「팔라딘」 LMI-AT-058.

- 세 카드의 공통 요소: 얼굴 없는 금색 투구·가면, 흰 후드, 남색 슈트, 금·흰 갑옷, 파란 마름모 크리스털, 바닥의 빛나는 마법진, 위에서 내리는 빛줄기, 뒤쪽의 수정 기둥.
  이 마법진·빛줄기·수정을 세 그림에 똑같이 넣어 한 벌로 보이게 했다.
- 레기온마다 다른 것(구분 포인트):
  - 가디언: 거구, 방패만 한 **거대한 건틀릿**(무기 없음), 세로 T자 바이저. 강조색 따뜻한 금색.
  - 어쌔신: **거대한 초승달 낫날**, V자 바이저, 긴 회색 망토. 강조색 은백·얼음빛 파랑.
  - 팔라딘: 가는 체형, 긴 흰 망토, **땅에 꽂은 장검**에 두 손을 얹은 자세, 이마의 파란 보석. 강조색 흰색·청록.
- 인물도 「검은 바탕 위의 빛」으로 그려야 화면에서 어울린다: 윤곽·바이저·무기만 빛나고 몸 안쪽은 어둡게. 몸이 밝게 칠해지면 화면에서 뿌옇게 뜬다.
- 배치는 가디언 왼쪽, 어쌔신 오른쪽, 팔라딘 왼쪽. 내 쪽·상대 쪽에 다른 레기온이 떠도 겹쳐 보이지 않게 나눴다.
- 가로 화면에서는 그림 세로 가운데 35~45%만 보이므로 **허리 위만, 머리와 무기가 세로 가운데 40% 안에** 들어오게 한다.

### 만드는 순서 (2단계)

한 번에 「빛 실루엣 + 정확한 디자인」을 시키면 무기·갑옷이 뭉개지기 쉽다. 나눠서 만든다.

1. **인물 먼저**: 카드의 **일러스트 부분만 잘라서** 첨부하고(틀·글자·「LUMEN CONDENSOR」 워터마크가 따라 그려지지 않게), 각 항목의 「1단계」 프롬프트로 평범한 그림을 만든다.
   무기·갑옷이 틀리면 그 부분만 고친다. 그 부분만 크게 자른 카드 이미지를 두 번째로 첨부하면 더 정확하다.
   ```
   Keep everything else exactly the same. Change only the weapon so it matches the second attached image exactly.
   ```
2. **빛으로 바꾸기**: 같은 대화에서 「2단계」 프롬프트를 넣는다(1단계 결과를 그대로 이어받는다).

### `rita_guardian` 가디언 (방어·상쇄 시 +2FP)

첨부(꼭): 「가디언」 LMI-AT-056 일러스트

1단계:
```
Draw the guardian from the attached card illustration, from the waist up, in the left third of a wide 21:9 image on a plain dark gray background. Pose: standing firm, both giant gauntlets raised and pressed together in front of the chest like a wall. Keep the design exactly: a hulking, broad-shouldered guardian in a white-gray hood, a faceless golden helmet with a narrow vertical T-shaped visor slit, massive golden pauldrons, enormous white-and-gold armored gauntlets as big as shields, each set with a blue diamond-shaped crystal, a dark navy muscular bodysuit and a white belt with a small golden star buckle. No sword, no shield, no other weapon.
```

2단계:
```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The figure and effects are drawn only with light: glowing rim light outlining the silhouette, luminous edges on the armor and weapon, soft bloom, faint particles and thin mist, as if seen in total darkness. The inside of the figure stays mostly dark; only its contours, visor and weapon glow.
Painterly digital illustration, soft focus, elegant and restrained. Exactly one figure.
No text, letters, numbers, runes, logos, signatures, UI, frames or borders.
Keep the outfit, pose and weapon exactly as in the previous or attached image; do not copy any card frame, text or watermark.
Convert the previous image into this style, keeping the figure, pose and armor unchanged. Theme: the Guardian legion answering a saint's blessing. a hulking, broad-shouldered guardian in a white-gray hood, a faceless golden helmet with a narrow vertical T-shaped visor slit, massive golden pauldrons, enormous white-and-gold armored gauntlets as big as shields, each set with a blue diamond-shaped crystal, a dark navy muscular bodysuit and a white belt with a small golden star buckle, shown from the waist up in the left third, both giant gauntlets pressed together in front of the chest; concentric protective rings of golden light ripple outward from the gauntlets toward the left edge. Behind the figure, a faint ring of a glowing magic circle on the ground and a soft beam of light from above, with a tall translucent crystal shard glinting in the distance. Head and gauntlets inside the middle 40% of the image height. The center and right side stay dark and calm with only a few starlight sparkles. Colors: warm gold (#e0b45b), ivory white and a touch of icy blue from the crystals.
```

### `rita_assassin` 어쌔신 (카운터 시 +100)

첨부(꼭): 「어쌔신」 LMI-AT-057 일러스트. 무기는 가운데 인물이 아니라 **양옆 인물이 든 낫날**이므로, 계속 틀리면 낫날 부분만 잘라 두 번째로 첨부한다.

1단계:
```
Draw the hooded assassin from the attached card illustration, from the waist up, in the right third of a wide 21:9 image on a plain dark gray background. Pose: leaning forward, ready to strike. Keep the design exactly: a hooded assassin with a faceless helmet with a narrow golden V-shaped visor under a white hood, golden shoulder armor each set with a blue diamond-shaped crystal, golden bracers with small teardrop blue crystals, a dark bodysuit and a long pale gray cape. Weapon: the same weapon the side figures in the card carry — a giant crescent sickle blade: a long, thin, silver-white blade curved like a new moon, almost as long as the figure is tall, held by a short grip at one end so the blade sweeps up and over the shoulder in a wide arc. No pole, no chain, only one blade.
```

2단계:
```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The figure and effects are drawn only with light: glowing rim light outlining the silhouette, luminous edges on the armor and weapon, soft bloom, faint particles and thin mist, as if seen in total darkness. The inside of the figure stays mostly dark; only its contours, visor and weapon glow.
Painterly digital illustration, soft focus, elegant and restrained. Exactly one figure.
No text, letters, numbers, runes, logos, signatures, UI, frames or borders.
Keep the outfit, pose and weapon exactly as in the previous or attached image; do not copy any card frame, text or watermark.
Convert the previous image into this style, keeping the figure, pose and weapon unchanged. Theme: the Assassin legion answering a saint's blessing. a hooded assassin with a faceless helmet with a narrow golden V-shaped visor under a white hood, golden shoulder armor each set with a blue diamond-shaped crystal, golden bracers with small teardrop blue crystals, a dark bodysuit and a long pale gray cape, shown from the waist up in the right third, leaning forward and ready to strike, holding a giant crescent sickle blade: a long, thin, silver-white blade curved like a new moon, almost as long as the figure is tall, held by a short grip at one end so the blade sweeps up and over the shoulder in a wide arc. No pole, no chain, only one blade. The blade's edge is traced with a sharp line of icy light, and a few thin crescent-shaped slash trails fade away from it. Behind the figure, a faint ring of a glowing magic circle on the ground and a soft beam of light from above, with a tall translucent crystal shard glinting in the distance. Head and blade inside the middle 40% of the image height. The center and left side stay dark and calm with only a few starlight sparkles. Colors: pale silver white and icy cyan blue, with gold on the visor and armor.
```

### `rita_paladin` 팔라딘 (콤보 시 리스트 1장 획득)

첨부(꼭): 「팔라딘」 LMI-AT-058 일러스트

1단계:
```
Draw the paladin from the attached card illustration, from the waist up, in the left third of a wide 21:9 image on a plain dark gray background. Keep the design exactly: a slender paladin in a white hood with a long flowing white cape, a faceless golden mask with a small blue gem on the forehead, gold-trimmed shoulder guards, long white gloves, a dark bodysuit and white thigh-high boots with gold trim. Weapon and pose: a long straight silver longsword with a golden crossguard set with a small blue gem, planted point-down in front of the body, both hands resting on the pommel, the long cape billowing to one side.
```

2단계:
```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The figure and effects are drawn only with light: glowing rim light outlining the silhouette, luminous edges on the armor and weapon, soft bloom, faint particles and thin mist, as if seen in total darkness. The inside of the figure stays mostly dark; only its contours, visor and weapon glow.
Painterly digital illustration, soft focus, elegant and restrained. Exactly one figure.
No text, letters, numbers, runes, logos, signatures, UI, frames or borders.
Keep the outfit, pose and weapon exactly as in the previous or attached image; do not copy any card frame, text or watermark.
Convert the previous image into this style, keeping the figure, pose and sword unchanged. Theme: the Paladin legion answering a saint's blessing. a slender paladin in a white hood with a long flowing white cape, a faceless golden mask with a small blue gem on the forehead, gold-trimmed shoulder guards, long white gloves, a dark bodysuit and white thigh-high boots with gold trim, shown from the waist up in the left third, with a long straight silver longsword with a golden crossguard set with a small blue gem, planted point-down in front of the body, both hands resting on the pommel; the cape billows outward in long glowing folds and soft rays of light fan from the sword's crossguard. Behind the figure, a faint ring of a glowing magic circle on the ground and a soft beam of light from above, with a tall translucent crystal shard glinting in the distance. Head, hands and crossguard inside the middle 40% of the image height. The center and right side stay dark and calm with only a few starlight sparkles. Colors: white light and soft teal (#5bbeb0), with gold trim.
```

### `rita_trinity` 세 레기온 모두 (빛의 루멘)

첨부: 위에서 만든 세 장의 결과 그림(2단계 결과). 바로 2단계 형식으로 만든다.

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The figure and effects are drawn only with light: glowing rim light outlining the silhouette, luminous edges on the armor and weapon, soft bloom, faint particles and thin mist, as if seen in total darkness. The inside of the figure stays mostly dark; only its contours, visor and weapon glow.
Painterly digital illustration, soft focus, elegant and restrained. Exactly three figures.
No text, letters, numbers, runes, logos, signatures, UI, frames or borders.
Keep the outfit, pose and weapon exactly as in the previous or attached image; do not copy any card frame, text or watermark.
Theme: the light of a saint uniting all three legions, matching the three attached images. The guardian with giant golden gauntlets stands in the left third, the assassin with the crescent sickle blade in the right third, and the paladin with the planted longsword appears faint and distant high in the center, almost dissolved into a sweeping band of starlight that connects all three like a small galaxy. Each figure is shown from the waist up. One large glowing magic circle spans the whole width beneath them. Keep the lower center dark and calm. Colors: gold, icy cyan and soft teal, balanced, with silver starlight.
```

## 타오 — 팔괘엔진

켜지는 조건: 음 상태(`yin`), 양 상태(`yang`), 조화(`harmony`, 음·양보다 먼저 보임).

### `tao_yin` 음 (히트 시 1FP)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: the yin force of an eastern martial art. Slow flowing currents like ink dissolving in moonlit water curl on the left and right, with a thin crescent moon glow and a few short broken horizontal light bars floating like trigram strokes. Calm, cool and deep. Colors: indigo and silver blue.
```

### `tao_yang` 양 (카운터 시 +100)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: the yang force of an eastern martial art. Rising spirals of warm flame-like energy burst outward on the left and right like a rising sun's corona, with a few short solid horizontal light bars floating like trigram strokes. Vigorous and bright. Colors: vermilion and gold.
```

### `tao_harmony` 조화 (음·양 4개씩)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: perfect harmony of yin and yang. A cool indigo stream and a warm vermilion stream sweep in from the left and right and circle each other in a wide balanced swirl, surrounded by a large faint ring of eight groups of short light bars like a bagua wheel. Serene and powerful. Colors: indigo and vermilion balanced, with gold highlights.
```

## 그 밖의 캐릭터

켜지는 조건은 각 항목의 상태 키. 「카운터」 표시가 있는 것은 개수가 많을수록 진해진다.

### `root_charge` 루트 — 차지 (`charge`)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: power being charged before a devastating blow. Streams of light converge from the edges into dense glowing cores on the left and right, with crackling compressed energy, faint shockwave rings and particles being sucked inward. Tense and heavy. Colors: amber and electric orange.
```

### `kiss_notice` 키스 — 예고 (`advance_notice`)

**첨부 요청(꼭)**: 예고장 카드(키스 덱의 예고장 토큰) — 카드 뒷면·봉인 디자인을 빛의 실루엣으로 옮긴다

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: a phantom thief's calling card has been sent. Blank card-shaped shards of light flutter on the left and right like falling petals, crossed by thin spotlight beams on a moonlit night, with a faint sparkling trail. Stylish and theatrical. Colors: magenta and moonlight silver.
```

### `yohan_disaster_one` 요한 — 디제스터 원 (`disaster_one`)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: a prophecy of disaster has come true. On the left and right, abstract vertical almond-shaped rifts of light like a third eye opening, with jagged cracks of ominous light spreading through the darkness and thin meteor streaks falling. Foreboding and mystical. Colors: deep violet and pale sickly gold.
```

### `nia_over_limit` 니아 — 오버 리밋 (`over_limit`)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: energy overflowing beyond its limit. Broken rings of light on the left and right burst open and spill streams of glowing shards and sparks outward, with pulsing waves and electric arcs. Overloaded and exhilarating. Colors: electric cyan and hot white with a touch of pink.
```

### `wolf_intimidation` 울프 — 위압 (`intimidation`)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: overwhelming intimidation. A huge wolf's head silhouette made of drifting smoke and cold moonlight looms across the right third with two glowing amber eyes, while claw-mark streaks of light rake across the left third. Menacing and heavy. Colors: cold silver blue with amber eyes.
```

### `wolf_howling` 울프 — 하울링 카운터 (`howling`, 카운터 5개에서 가장 진함)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: a wolf's howl echoing through the night. Concentric sound-wave rings of pale light ripple outward on the left and right under a faint full-moon glow, with thin mist and a few drifting silver sparks. Wild and rising. Colors: silver blue and soft moonlight white.
```

### `rev_dark_night` 레브 — 암야 (`dark_night`)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: a veil of darkest night. Sheer curtains of faintly lit mist sweep across the left and right like a drawn veil, swallowing small stars, with a single thin glint of a crescent blade's edge in each third. Silent and ominous. Colors: deep navy and pale moon silver.
```

### `delphi_down_stance` 델피 — 다운 스탠스 (`down_stance`)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: a fighter dropping into a low, grounded stance. Low horizontal shockwaves of light skim outward on the left and right like ripples across a floor, kicking up glowing dust and long streaks of motion. Grounded and coiled. Colors: burnt orange and ochre.
```

### `muyoung_blue_flame` 무영 — 청염 (`blue_flame`, 체력 2500 이하)

**첨부 요청**: 귀섬(RFS-AT-002) — 청염·까치 모티프

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: ghostly blue flames of a desperate night warrior. Cold blue will-o'-the-wisp flames flicker and rise on the left and right, with a few black-and-white magpie feathers outlined in blue fire drifting through the night air. Eerie and resolute. Colors: cyan blue and pale white.
```

### `minyeong_high_tension` 미녕이 — 하이텐션 (`high_tension`)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: high tension and excitement. Bursts of glowing confetti, starbursts and bouncing sparkles pop on the left and right like a festival, with playful curved light streaks. Energetic and cheerful. Colors: hot pink and lemon yellow.
```

### `finf_zero_suit` 핀프 — 제로 슈트 (`zero_suit`, 루멘 파츠 0장)

**첨부 요청**: 루멘 파츠 카드 1~2장(예: ARM 파츠) — 장갑판 모양

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: a combat mech stripped of all its armor parts. Holographic wireframe outlines of broken armor plates scatter outward on the left and right, with flickering glitch scanlines and a faint red warning glow. Exposed and vulnerable. Colors: warning red and steel cyan.
```

### `bukuki_frost` 부쿠키 — 서리 (`frost`, **서리가 걸린 상대 쪽**에 보임)

**첨부 요청**: 부쿠키 캐릭터 카드 또는 블리자드 — 얼음 결정의 색과 결

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: creeping frost. Delicate glowing ice-crystal fractals grow inward from the left and right, with drifting snowflakes and thin freezing mist. Cold and still. Colors: icy white and pale blue.
```

### `rin_ember` 린 — 불씨 (`ember`, 카운터 9개에서 가장 진함)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: smoldering embers of a fire dancer. Countless floating embers and sparks rise on the left and right, with swirling ribbons of flame like flower petals and a soft heat haze. Fierce and beautiful. Colors: vermilion and orange with deep red.
```

### `viola_hidden_bond` 비올라 — 히든 본드 (`hidden_bond`, 카운터 3개에서 가장 진함)

**첨부하면 좋음**: 그 캐릭터의 대표 카드 1장 — 색감만 맞추는 용도

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: a hidden bond. Fine glowing silver threads weave and loop gracefully on the left and right, crossing like the strings of an instrument and tied in a few soft knots of light, with a gentle shimmer. Elegant and intimate. Colors: lilac and silver.
```

### `jezebel_spider` 이제벨 — 거미 토큰 (`spider_token`, 8장에서 가장 진함)

**첨부 요청(꼭)**: 거미 토큰 카드 — 거미 실루엣 모양

```
Wide panoramic background plate in 21:9 aspect ratio for a dark fantasy card game screen.
Pure black background (#000000) on every edge and in every corner, especially the bottom-right corner.
The picture is made only of light: glowing lines, soft bloom, faint particles and thin mist, like an energy aura seen in total darkness.
Keep the central horizontal band calm and sparse so game cards can sit on top; place the strongest shapes in the left and right thirds, vertically centered.
Painterly digital illustration, soft focus, low detail, elegant and restrained.
No text, letters, numbers, runes, symbols, logos, signatures, UI, frames or borders. No people, faces, characters or creatures unless described below.
Theme: an echo of blood. Glowing spider-web threads stretch across the left and right corners of the darkness, beaded with small blood-red droplets of light, with a few tiny spider silhouettes outlined in faint light. Gothic and seductive. Colors: crimson and dim rose.
```

## 상태가 없는 캐릭터 (늘 옅게)

이오몽(`iomong`), 키메라(`chimera`), CMYK(`cmyk_jam_day`)는 켜고 꺼지는 상태가 없어서, 그 캐릭터면 **늘** 진하기 0.6으로 깐다(`backdrops.ts`의 `CHARACTER_AMBIENT`).
세 장은 사용자가 직접 프롬프트를 써서 만들었다. 다른 상태 배경이 켜지면 그쪽이 먼저다.

## 그림별 조정

- 가로 화면에서 위아래가 잘리는 위치는 `backdrops.ts`의 `FOCUS`로 그림마다 정한다. 리타 레기온은 인물 머리가 남도록 위쪽(18~30%)을 남긴다.
- 상태를 새로 붙이려면 `RULES`에 상태 키와 이름을 넣는다.
