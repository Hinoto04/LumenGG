# 연출 그림 생성(Gemini)

이펙트 전체의 설명은 [../FX_HANDOFF.md](../FX_HANDOFF.md)에 있다.

연출에 쓰는 빛 그림 79종을 생성 이미지로 바꾸기 위한 밑그림과 프롬프트다. 한 장에 아홉 개씩, 모두 아홉 장이다.

## 하는 법

1. 아래 모음마다 **밑그림(`ref-N.png`)을 첨부하고** 프롬프트를 그대로 붙여 넣는다. 비율은 1:1, 해상도는 가장 크게 한다.
2. 나온 그림을 원본 크기로 내려받아 `docs/fx-art/out/N.png`에 둔다(다른 곳에 두어도 된다).
3. `.venv\Scripts\python.exe scripts\import_fx_images.py N docs\fx-art\out\N.png`를 실행하면 자르고, 바탕을 지우고, 예전 그림의 자리와 크기에 맞춰 넣는다.

먼저 **1번만** 뽑아 느낌을 보는 것이 좋다. 전체 연출의 절반 가까이가 1번 그림을 쓴다.

볼 점: 바탕이 새까만가, 색이 없는가, 칸 사이에 줄이 없는가, 방향이 밑그림과 같은가. 한두 칸만 어긋나면 그 칸은 빼고 넣을 수 있다(`--only burst ring …`). 색은 게임이 카드마다 입히므로 흑백이어야 한다.

## 1. 기운 (가장 많이 쓰임)

밑그림: [ref-1.png](ref-1.png) · 칸: burst ring smoke sweep arc cut swirl shards crack

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. explosion burst: a white-hot fireball core with ragged spikes of light and flying sparks.
2. expanding shockwave ring: a thin blazing rim with torn, uneven plasma streaming inward, dark empty centre.
3. a puff of thick billowing smoke, soft and volumetric with inner light.
4. a very wide sword slash trail: an arched crescent of light bulging upward, layered with fast motion streaks fading downward.
5. a slim sword slash: one razor-thin bright crescent arching upward, tapering to nothing at both ends, with a faint afterglow below.
6. a perfectly horizontal cut of light: a needle-thin white-hot slit tapering at both ends, with a few sparks.
7. a three-armed spiral vortex of flowing energy ribbons, spinning clockwise, dark centre.
8. broken glass-like fragments of glowing crystal flying outward from an empty centre, each with bright edges and inner refraction.
9. cracks of burning light spreading over the ground from a bright impact point, branching and jagged like fractured stone with magma inside.
```

## 2. 불·번개·얼음

밑그림: [ref-2.png](ref-2.png) · 칸: blaze flame volt lightning beam thrust ice splinter splash

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. a tall column of fire rising straight up from a bright base, licking tongues of flame at the top.
2. a swirling wheel of fire: flames curling into a spiral, turbulent and detailed.
3. an electric discharge: a bright plasma knot with many thin branching arcs shooting out in every direction.
4. a single lightning bolt striking downward from top to bottom, with thin side branches.
5. a vertical laser beam running from top to bottom, white-hot centre with rippling plasma edges.
6. a vertical stabbing streak of light pointing up, thin and sharp with speed lines beside it.
7. a cluster of sharp ice crystals bursting outward from the centre, faceted and translucent with frosty mist.
8. a row of jagged ice and rock spikes thrusting up from the ground, tallest in the middle, misty at the base.
9. a liquid splash seen from above: droplets and strands of thick glossy fluid flying outward.
```

## 3. 방어·도구·시간

밑그림: [ref-3.png](ref-3.png) · 칸: shield barrier chain lock gear reticle dial hourglass rewind

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. a round spherical energy shield, faintly tiled with glowing hexagons, bright curved rim, translucent inside.
2. the top part of a dome-shaped energy barrier, arching upward, faint hexagon pattern, bright upper edge.
3. a horizontal length of three heavy iron chain links glowing with magical light, worn metal with highlights.
4. a heavy ornate padlock, closed, made of glowing forged metal with a keyhole.
5. a massive mechanical gear, machined steel with bolts, scratched and glowing along the teeth.
6. a futuristic targeting reticle hologram: thin concentric rings, crosshair and corner brackets made of light.
7. a round speed gauge hologram with tick marks and a needle pointing to the upper right, no numbers.
8. an ornate antique hourglass with glowing sand running through it.
9. a clock face without numbers, surrounded by a circular arrow of light turning back, time magic.
```

## 4. 몸·짐승

밑그림: [ref-4.png](ref-4.png) · 칸: claws fangs fist foot thorns web wing feather skull

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. three parallel vertical claw slashes, slightly curved, torn open by blazing light with ragged edges.
2. a row of monstrous upper fangs pointing down, long canines at both ends, wet and glowing.
3. a powerful clenched fist facing the viewer, knuckles up, wrapped in burning aura.
4. the sole of a boot seen from below, toe pointing up, stamping with shock energy around it.
5. sharp thorny brambles growing upward from the bottom edge, twisting vines with long spikes.
6. a round spider web seen from the front, fine sticky threads with glowing dew drops.
7. a single feathered wing spread to the right, long layered feathers glowing at the tips.
8. a single upright bird feather, tip pointing up, delicate barbs and a bright shaft.
9. a human skull facing the viewer, cracked bone, light burning in the eye sockets.
```

## 5. 무기

밑그림: [ref-5.png](ref-5.png) · 칸: dagger sword spear trident arrow scythe scissors guillotine rocket

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. an ornate dagger pointing straight up, polished blade with light running along the edge.
2. a longsword pointing straight up, engraved blade, glowing edge.
3. a spear pointing straight up, long shaft and a leaf-shaped glowing head.
4. a trident pointing straight up, three sharp prongs, glowing metal.
5. an arrow pointing straight up, glowing arrowhead and feathered fletching.
6. a grim reaper scythe, long curved blade sweeping to the upper left, handle going down to the right.
7. a pair of sharp tailor scissors standing upright, blades open and pointing up, handles at the bottom.
8. a heavy guillotine blade with a slanted lower edge, scratched steel, glowing edge.
9. a rocket missile pointing straight up, metal body with fins at the bottom.
```

## 6. 문양·하늘

밑그림: [ref-6.png](ref-6.png) · 칸: seal dark_seal bloom_seal taiji moon crescent_moon eye star5 lantern

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. a round magic circle with an interlaced star and abstract glyph marks, burning lines of light, no readable letters.
2. a sinister round summoning circle with a five-pointed star, scorched and smoking lines, no readable letters.
3. a round magic circle shaped like an overlapping flower pattern, delicate threads of light.
4. a yin-yang symbol made of swirling energy: bright side on the lower left, dark side on the upper right, luminous rim.
5. a full moon with detailed craters and a soft halo.
6. a crescent moon, bright side curving to the left, opening to the upper right, detailed surface and halo.
7. a mystical open eye facing the viewer, slit pupil, radiant iris and rays of light above and below.
8. a five-pointed star made of radiant crystal light, one point up.
9. an ornate hanging paper lantern with a warm burning core.
```

## 7. 꽃·생물

밑그림: [ref-7.png](ref-7.png) · 칸: rose petals butterfly bird dragon snake spider droplet snowflake

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. a blooming rose seen from the front, layered velvety petals edged with light.
2. flower petals swirling in a circle, soft and translucent, empty centre.
3. a butterfly with open wings seen from above, head up, luminous veined wings.
4. a small bird in flight, facing left, wings raised, glowing feathers.
5. a fierce dragon head and neck facing right, mouth open, horns and scales, energy rising from it.
6. a snake coiled in a spiral seen from above, detailed scales.
7. a spider seen from above, head up, eight long legs, glossy body with a diamond mark.
8. a single glossy liquid drop, pointed top, refracted light inside.
9. a detailed six-armed snow crystal, sharp ice with tiny branches.
```

## 8. 캐릭터 소품

밑그림: [ref-8.png](ref-8.png) · 칸: cat rabbit pan drum note staff soundwave card mech

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. a cute cat face facing the viewer, winking happily with tightly closed eyes, soft glowing fur.
2. a cute rabbit face with long upright ears facing the viewer, soft glowing fur.
3. an iron frying pan standing upright, round pan at the top, handle pointing down, glowing hot rim.
4. a drum skin seen from the front with circular shock ripples of sound spreading over it.
5. two joined eighth notes, made of flowing liquid light.
6. a wide horizontal ribbon of flowing musical staff lines carrying a few small notes, waving like silk.
7. a circular sound wave: radial equaliser bars of light around an empty dark circle.
8. an ornate vertical playing card with a diamond emblem in the centre, glowing gilded edge.
9. a heavy humanoid battle robot facing the viewer, full body, armoured plates, glowing core in the chest.
```

## 9. 기호

밑그림: [ref-9.png](ref-9.png) · 칸: chevron fast combo swap plus star lines

```text
The attached image is a 3x3 layout guide of nine flat placeholder shapes. Repaint every cell as a high-end game VFX texture, like hand-painted particle sprites from a AAA action game. Keep the same 3x3 grid, and keep each subject in the same cell with the same position, size, direction and overall silhouette as the guide.

Look: living energy with depth. Blazing white-hot cores that fall off into soft volumetric glow, fine turbulent wisps, uneven edges, tiny sparks and drifting embers, real texture and light inside each form. Nothing flat, no clean vector outlines, no icon or clip-art look, no uniform line thickness.

Strict rules: square image, highest resolution. Pure black background (#000000) in every cell and between cells. Monochrome only: white and grey light, no colour at all. No grid lines, borders, frames, text, letters, numbers or watermark. Keep an empty black margin around every subject so nothing touches a neighbouring cell.

Cells, left to right, top to bottom:
1. three stacked chevrons pointing up, made of rushing energy with streaks trailing downward.
2. three chevrons pointing right, made of rushing energy with speed streaks trailing to the left.
3. three slanted blank cards racing to the right with motion blur, followed by a double arrow of light.
4. two curved arrows of energy chasing each other in a circle around a small bright diamond.
5. a healing cross of soft light with four smaller crosses floating around it.
6. a lens-flare star: one intense white point with long thin rays and a soft halo.
7. radial speed lines: thin sharp streaks of light pointing at an empty dark centre.
8. explosion burst: a white-hot core with ragged spikes of light and flying sparks.
9. a puff of thick billowing smoke, soft and volumetric with inner light.
```
