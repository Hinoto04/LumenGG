import { blinkGap, CARD_MOTION_MS, SCREEN_DEFAULTS } from "../../anim/boardFx";
import { leadOf, textOf } from "../../fx/recipe";
import type { FxAnchor, FxStep } from "../../fx/types";

/**
 * 연출 편집기(Fx Studio)가 단계마다 보여 줄 입력 칸. fx/types.ts의 단계 형식을 그대로 따른다.
 * 여기 없는 키도 단계에 남아 있으면 그대로 보존된다(속성 패널의 JSON 칸에서 고칠 수 있다).
 */

export type StepKind = FxStep["do"];

export type Field =
  | { key: string; label: string; type: "number"; min: number; max: number; step: number; hint?: string }
  | { key: string; label: string; type: "range"; min: number; max: number; step: number; hint?: string }
  | { key: string; label: string; type: "pair"; min: number; max: number; step: number; hint?: string }
  | { key: string; label: string; type: "hue"; hint?: string }
  | { key: string; label: string; type: "bool"; hint?: string }
  | { key: string; label: string; type: "anchor"; sky?: boolean; optional?: boolean; hint?: string }
  | { key: string; label: string; type: "preset"; optional?: boolean; nullable?: boolean; hint?: string }
  | { key: string; label: string; type: "image"; optional?: boolean; extra?: { value: string; label: string }[]; hint?: string }
  | { key: string; label: string; type: "text"; localized?: boolean; hint?: string }
  | { key: string; label: string; type: "select"; options: { value: string; label: string }[]; hint?: string };

export const ANCHORS: { value: FxAnchor | "sky"; label: string }[] = [
  { value: "self", label: "이 카드(self)" },
  { value: "target", label: "상대 카드(target)" },
  { value: "mid", label: "두 카드 사이(mid)" },
  { value: "field", label: "내 필드" },
  { value: "rivalField", label: "상대 필드" },
  { value: "screen", label: "화면 전체" },
  { value: "fromZone", label: "떠난 영역(이동)" },
  { value: "toZone", label: "들어간 영역(이동)" },
  { value: "battle", label: "내 배틀 존" },
  { value: "hand", label: "내 손패" },
  { value: "lumen", label: "내 루멘 존" },
  { value: "list", label: "내 리스트" },
  { value: "break", label: "내 브레이크 존" },
  { value: "side", label: "내 사이드 덱" },
  { value: "portrait", label: "내 초상" },
  { value: "rivalBattle", label: "상대 배틀 존" },
  { value: "rivalHand", label: "상대 손패" },
  { value: "rivalLumen", label: "상대 루멘 존" },
  { value: "rivalList", label: "상대 리스트" },
  { value: "rivalBreak", label: "상대 브레이크 존" },
  { value: "rivalSide", label: "상대 사이드 덱" },
  { value: "rivalPortrait", label: "상대 초상" },
  { value: "sky", label: "하늘(화면 위)" },
];

const COMMON: Field[] = [
  { key: "t", label: "시점(ms)", type: "number", min: -2000, max: 4000, step: 10, hint: "0 = 맞는 순간. 음수면 먼저" },
  { key: "hold", label: "다음 이벤트 대기(ms)", type: "number", min: 0, max: 4000, step: 10, hint: "체력·FP·콤보 이벤트에서만 쓴다" },
];

export const SCREEN_EFFECTS: { value: string; label: string }[] = [
  { value: "dim", label: "어둡게" },
  { value: "flash", label: "밝게 번쩍" },
  { value: "blink", label: "점멸" },
  { value: "tint", label: "색 물들이기" },
  { value: "vignette", label: "가장자리 어둡게" },
  { value: "spotlight", label: "스포트라이트" },
  { value: "bars", label: "영화 띠(위아래)" },
  { value: "shake", label: "화면 흔들림" },
  { value: "zoom", label: "당겨 보기(줌)" },
  { value: "gray", label: "흑백" },
  { value: "blur", label: "흐리게" },
  { value: "invert", label: "색 반전" },
];

export const CARD_EFFECTS: { value: string; label: string }[] = [
  { value: "shake", label: "흔들기" },
  { value: "flash", label: "하얗게 번쩍" },
  { value: "glow", label: "빛 테두리" },
  { value: "pulse", label: "콩닥(커졌다 작아짐)" },
  { value: "float", label: "떠오르기" },
  { value: "dark", label: "어두워지기" },
  { value: "spin", label: "한 바퀴 돌기" },
  { value: "squash", label: "눌렸다 튀기" },
];

const TEXT_STYLE_OPTIONS = [
  { value: "pop", label: "튀어나옴" },
  { value: "slam", label: "내리꽂힘" },
  { value: "slide", label: "미끄러져 지나감" },
  { value: "rise", label: "떠오름" },
  { value: "shake", label: "떨림" },
  { value: "type", label: "한 글자씩" },
];

const WIPE_OPTIONS = [
  { value: "none", label: "한 번에" },
  { value: "right", label: "왼쪽→오른쪽" },
  { value: "left", label: "오른쪽→왼쪽" },
  { value: "up", label: "아래→위(상대 쪽)" },
  { value: "down", label: "위→아래" },
  { value: "out", label: "가운데→바깥" },
  { value: "turn", label: "한 바퀴" },
];

export const KINDS: { kind: StepKind; label: string; fields: Field[]; make: () => FxStep }[] = [
  {
    kind: "art",
    label: "빛 그림",
    make: () => ({ do: "art", name: "arc", at: "target", wipe: "right", trail: true }),
    fields: [
      { key: "name", label: "그림(fx_ 뺀 이름)", type: "text", hint: "scripts/draw_effects.py가 그린 effects/fx_*.webp" },
      { key: "at", label: "자리", type: "anchor" },
      { key: "to", label: "날아갈 자리", type: "anchor", optional: true },
      { key: "beam", label: "두 자리를 잇기(빔)", type: "bool" },
      { key: "size", label: "크기(자리 높이 배율)", type: "number", min: 0.1, max: 8, step: 0.05 },
      { key: "stretch", label: "가로 늘이기", type: "number", min: 0.1, max: 5, step: 0.05 },
      { key: "angle", label: "각도(도)", type: "number", min: -180, max: 180, step: 1 },
      { key: "spin", label: "도는 각도", type: "number", min: -720, max: 720, step: 5 },
      { key: "x", label: "옆으로(높이 배율)", type: "number", min: -3, max: 3, step: 0.05 },
      { key: "y", label: "앞뒤로(음수가 상대 쪽)", type: "number", min: -3, max: 3, step: 0.05 },
      { key: "drift", label: "옮겨 가기(옆·앞뒤)", type: "pair", min: -4, max: 4, step: 0.05 },
      { key: "grow", label: "크기 변화(처음·끝)", type: "pair", min: 0, max: 5, step: 0.05 },
      { key: "ms", label: "시간(ms)", type: "number", min: 60, max: 4000, step: 10 },
      { key: "wipe", label: "나타나는 방향", type: "select", options: WIPE_OPTIONS },
      { key: "reveal", label: "나타나는 비율", type: "number", min: 0.02, max: 1, step: 0.02 },
      { key: "fade", label: "흩어지기 시작", type: "number", min: 0, max: 1, step: 0.02 },
      { key: "trail", label: "지나간 자리 지우기", type: "bool" },
      { key: "hue", label: "색상", type: "hue", hint: "비우면 캐릭터 테마 색" },
      { key: "solid", label: "덮는 정도(어두운 색)", type: "number", min: 0, max: 1, step: 0.05 },
      { key: "alpha", label: "세기", type: "number", min: 0, max: 1.5, step: 0.05 },
      { key: "flip", label: "좌우 뒤집기", type: "bool" },
      { key: "n", label: "장수", type: "number", min: 1, max: 20, step: 1 },
      { key: "gap", label: "간격(ms)", type: "number", min: 0, max: 600, step: 5 },
      { key: "fan", label: "부채꼴(도)", type: "number", min: 0, max: 360, step: 1 },
    ],
  },
  {
    kind: "hitstop",
    label: "역경직(멈춤)",
    make: () => ({ do: "hitstop", ms: 90 }),
    fields: [{ key: "ms", label: "멈추는 시간(ms)", type: "number", min: 10, max: 600, step: 5, hint: "맞는 순간 모든 그림·파티클이 멈췄다 간다. 50~120이 알맞다" }],
  },
  {
    kind: "slowmo",
    label: "슬로 모션",
    make: () => ({ do: "slowmo", rate: 0.3, ms: 600, out: 250 }),
    fields: [
      { key: "rate", label: "배속", type: "number", min: 0.05, max: 1, step: 0.05, hint: "0.3이면 3분의 1 속도" },
      { key: "ms", label: "느린 시간(ms)", type: "number", min: 50, max: 4000, step: 10 },
      { key: "out", label: "돌아오는 시간(ms)", type: "number", min: 0, max: 2000, step: 10 },
    ],
  },
  {
    kind: "text",
    label: "글자",
    make: () => ({ do: "text", text: "HIT!", at: "target", style: "pop" }),
    fields: [
      { key: "text", label: "글자", type: "text", localized: true },
      { key: "at", label: "자리", type: "anchor", optional: true, hint: "기본 상대 카드" },
      { key: "style", label: "나타나는 방식", type: "select", options: TEXT_STYLE_OPTIONS },
      { key: "size", label: "크기(vmin)", type: "number", min: 2, max: 30, step: 0.5 },
      { key: "ms", label: "시간(ms)", type: "number", min: 200, max: 5000, step: 10 },
      { key: "dy", label: "아래로(자리 높이 배율)", type: "number", min: -3, max: 3, step: 0.05 },
      { key: "angle", label: "기울기(도)", type: "number", min: -45, max: 45, step: 1 },
      { key: "hue", label: "색상", type: "hue" },
      { key: "glow", label: "빛 번짐", type: "bool", hint: "기본 켜짐" },
    ],
  },
  {
    kind: "cutin",
    label: "컷인(띠)",
    make: () => ({ do: "cutin", picture: "@character", word: "SKILL" }),
    fields: [
      { key: "title", label: "제목", type: "text", localized: true, hint: "비우면 카드 이름" },
      { key: "sub", label: "부제", type: "text", localized: true },
      { key: "word", label: "띠 글자", type: "text", hint: "띠 바탕에 흐르는 영문(비우면 제목)" },
      { key: "picture", label: "그림", type: "image", optional: true, extra: [{ value: "@character", label: "(캐릭터 그림)" }], hint: "비우면 이 카드" },
      { key: "ms", label: "시간(ms)", type: "number", min: 400, max: 5000, step: 50 },
      { key: "hue", label: "띠 색", type: "hue", hint: "비우면 캐릭터 색" },
    ],
  },
  {
    kind: "screen",
    label: "화면 연출",
    make: () => ({ do: "screen", effect: "dim" }),
    fields: [
      { key: "effect", label: "효과", type: "select", options: SCREEN_EFFECTS },
      { key: "in", label: "나타나는 시간(ms)", type: "number", min: 0, max: 3000, step: 10 },
      { key: "ms", label: "유지(ms)", type: "number", min: 0, max: 6000, step: 10, hint: "흔들림은 흔들리는 시간" },
      { key: "out", label: "사라지는 시간(ms)", type: "number", min: 0, max: 3000, step: 10 },
      { key: "strength", label: "세기(0~1)", type: "number", min: 0, max: 1, step: 0.05 },
      { key: "hue", label: "색상", type: "hue", hint: "어둡게·번쩍·점멸·물들이기·가장자리·스포트라이트의 색" },
      { key: "at", label: "중심(스포트라이트·줌)", type: "anchor", optional: true, hint: "기본 상대 카드" },
      { key: "radius", label: "밝은 구멍 크기(스포트라이트)", type: "number", min: 0.2, max: 6, step: 0.05 },
      { key: "count", label: "점멸 횟수", type: "number", min: 1, max: 12, step: 1 },
      { key: "gap", label: "점멸 주기(ms)", type: "number", min: 40, max: 2000, step: 10, hint: "세기 0.3을 넘으면 빛 과민 반응을 막으려고 340ms보다 짧아지지 않는다" },
      { key: "dark", label: "어둡게 점멸", type: "bool" },
    ],
  },
  {
    kind: "card",
    label: "카드 움직임",
    make: () => ({ do: "card", at: "target", effect: "shake" }),
    fields: [
      {
        key: "at",
        label: "카드",
        type: "select",
        options: [
          { value: "self", label: "이 카드(self)" },
          { value: "target", label: "상대 카드(target)" },
        ],
      },
      { key: "effect", label: "움직임", type: "select", options: CARD_EFFECTS },
      { key: "ms", label: "시간(ms)", type: "number", min: 60, max: 4000, step: 10 },
      { key: "strength", label: "세기", type: "number", min: 0, max: 4, step: 0.05, hint: "돌기는 바퀴 수" },
      { key: "hue", label: "색상(빛 테두리)", type: "hue" },
    ],
  },
  {
    kind: "clip",
    label: "그림 클립(키프레임)",
    make: () => ({
      do: "clip",
      name: "hit_spark",
      at: "target",
      size: 1.2,
      keys: [
        { at: 0, scale: 0.3, opacity: 0, ease: "backOut" },
        { at: 200, scale: 1, opacity: 1 },
        { at: 600, scale: 1.2, opacity: 0 },
      ],
    }),
    fields: [
      { key: "name", label: "그림", type: "image" },
      { key: "at", label: "기준 자리", type: "anchor" },
      { key: "to", label: "날아갈 자리", type: "anchor", optional: true, hint: "주면 키의 이동(travel) 0→1로 기준 자리에서 여기까지 간다" },
      { key: "size", label: "크기(자리 높이 배율)", type: "number", min: 0.1, max: 6, step: 0.05 },
      { key: "aspect", label: "가로세로 비", type: "number", min: 0.1, max: 6, step: 0.05, hint: "너비/높이. 그림을 넣으면 자동으로 맞춘다" },
      { key: "glow", label: "검은 바탕 빛 그림", type: "bool", hint: "screen 합성: 검은색이 투명해진다" },
      { key: "flip", label: "좌우 뒤집기", type: "bool" },
      { key: "hue", label: "색상", type: "hue" },
    ],
  },
  {
    kind: "burst",
    label: "파티클 터뜨리기",
    make: () => ({ do: "burst", at: "target", preset: "impact" }),
    fields: [
      { key: "at", label: "자리", type: "anchor" },
      { key: "preset", label: "프리셋", type: "preset" },
      { key: "hue", label: "색상", type: "hue" },
      { key: "scale", label: "크기 배율", type: "number", min: 0.1, max: 4, step: 0.05 },
      { key: "amount", label: "개수 배율", type: "number", min: 0.1, max: 4, step: 0.05 },
      { key: "dy", label: "아래로 이동(높이 배율)", type: "number", min: -2, max: 2, step: 0.05 },
    ],
  },
  {
    kind: "missile",
    label: "미사일",
    make: () => ({ do: "missile", from: "self", to: "target" }),
    fields: [
      { key: "from", label: "출발", type: "anchor", sky: true },
      { key: "to", label: "도착", type: "anchor" },
      { key: "count", label: "발 수", type: "number", min: 1, max: 30, step: 1 },
      { key: "gap", label: "발 간격(ms)", type: "number", min: 0, max: 600, step: 5 },
      { key: "ms", label: "비행 시간(ms)", type: "number", min: 60, max: 3000, step: 10 },
      { key: "arc", label: "곡률", type: "range", min: -1, max: 1, step: 0.01 },
      { key: "lift", label: "띄우기", type: "number", min: 0, max: 3, step: 0.05 },
      { key: "skew", label: "하늘 옆 치우침(화면 너비)", type: "range", min: -1, max: 1, step: 0.01 },
      { key: "scatter", label: "흩어짐(너비·높이)", type: "pair", min: 0, max: 4, step: 0.05 },
      { key: "scale", label: "크기", type: "range", min: 0.1, max: 4, step: 0.05 },
      { key: "lastScale", label: "마지막 발 크기", type: "number", min: 0.1, max: 5, step: 0.05 },
      { key: "head", label: "머리 크기", type: "number", min: 0, max: 5, step: 0.05 },
      { key: "hue", label: "색상", type: "hue" },
      { key: "trail", label: "꼬리 프리셋", type: "preset", optional: true },
      { key: "impact", label: "닿을 때 프리셋", type: "preset", optional: true, nullable: true },
    ],
  },
  {
    kind: "bolt",
    label: "번개",
    make: () => ({ do: "bolt", from: "sky", to: "target" }),
    fields: [
      { key: "from", label: "출발", type: "anchor", sky: true },
      { key: "to", label: "도착", type: "anchor" },
      { key: "rise", label: "하늘 높이(카드 높이 배율)", type: "number", min: 0.5, max: 8, step: 0.1 },
      { key: "ms", label: "시간(ms)", type: "number", min: 60, max: 2000, step: 10 },
      { key: "scale", label: "굵기 배율", type: "number", min: 0.1, max: 4, step: 0.05 },
      { key: "branches", label: "가지 수", type: "number", min: 0, max: 12, step: 1 },
      { key: "hue", label: "색상", type: "hue" },
    ],
  },
  {
    kind: "along",
    label: "선 따라 뿌리기",
    make: () => ({ do: "along", at: "target", preset: "slash" }),
    fields: [
      { key: "at", label: "자리", type: "anchor" },
      { key: "preset", label: "프리셋", type: "preset" },
      { key: "y", label: "높이(0 위 ~ 1 아래)", type: "number", min: -0.5, max: 1.5, step: 0.01 },
      { key: "reach", label: "양옆으로 더(너비 배율)", type: "number", min: 0, max: 4, step: 0.05 },
      { key: "tilt", label: "오른쪽 들기(높이 배율)", type: "number", min: -3, max: 3, step: 0.05 },
      { key: "density", label: "밀도", type: "number", min: 0.1, max: 5, step: 0.05 },
      { key: "sweep", label: "그어지는 시간(ms)", type: "number", min: 0, max: 2000, step: 10 },
      { key: "scale", label: "크기 배율", type: "number", min: 0.1, max: 4, step: 0.05 },
      { key: "hue", label: "색상", type: "hue" },
    ],
  },
  {
    kind: "sprite",
    label: "그림 터뜨리기",
    make: () => ({ do: "sprite", name: "hit_spark", at: "target" }),
    fields: [
      { key: "name", label: "그림", type: "image" },
      { key: "at", label: "자리", type: "anchor" },
      { key: "scale", label: "크기(카드 대비)", type: "number", min: 0.1, max: 6, step: 0.05 },
      { key: "ms", label: "시간(ms)", type: "number", min: 100, max: 4000, step: 10 },
      { key: "spin", label: "회전", type: "bool" },
      { key: "shake", label: "카드 흔들기", type: "bool" },
      { key: "hue", label: "색상", type: "hue" },
      { key: "particles", label: "함께 터뜨릴 프리셋", type: "preset", optional: true },
    ],
  },
  {
    kind: "stamp",
    label: "도장",
    make: () => ({ do: "stamp", name: "minyeong_mark", at: "target" }),
    fields: [
      { key: "name", label: "그림", type: "image" },
      { key: "at", label: "자리", type: "anchor" },
      { key: "ratio", label: "크기 배율", type: "number", min: 0.1, max: 3, step: 0.05 },
    ],
  },
  {
    kind: "stroke",
    label: "화면 가로지르기",
    make: () => ({ do: "stroke", name: "muyoung_slash" }),
    fields: [
      { key: "name", label: "그림", type: "image" },
      { key: "ms", label: "시간(ms)", type: "number", min: 100, max: 3000, step: 10 },
      { key: "angle", label: "각도(도)", type: "number", min: -180, max: 180, step: 1 },
      { key: "height", label: "높이", type: "number", min: 0.05, max: 2, step: 0.01 },
      { key: "sweep", label: "쓸고 지나가기", type: "bool" },
    ],
  },
  {
    kind: "snowstorm",
    label: "눈보라",
    make: () => ({ do: "snowstorm" }),
    fields: [{ key: "ms", label: "시간(ms)", type: "number", min: 300, max: 6000, step: 50 }],
  },
  {
    kind: "projectile",
    label: "그림 날리기",
    make: () => ({ do: "projectile", name: "viola_dart" }),
    fields: [
      { key: "name", label: "그림", type: "image" },
      { key: "spin", label: "회전", type: "bool" },
      { key: "glow", label: "빛", type: "bool" },
      { key: "hue", label: "색상", type: "hue" },
      { key: "sparkHue", label: "불꽃 색상", type: "hue" },
    ],
  },
  {
    kind: "crawl",
    label: "그림 기어가기",
    make: () => ({ do: "crawl", name: "jezebel_spiderling", from: "self", to: "target" }),
    fields: [
      { key: "name", label: "그림", type: "image" },
      { key: "from", label: "출발", type: "anchor" },
      { key: "to", label: "도착", type: "anchor" },
    ],
  },
  {
    kind: "claw",
    label: "발톱",
    make: () => ({ do: "claw", pattern: "x" }),
    fields: [
      {
        key: "pattern",
        label: "모양",
        type: "select",
        options: [
          { value: "x", label: "X자" },
          { value: "up", label: "아래에서 위로" },
        ],
      },
    ],
  },
];

export const kindOf = (kind: StepKind) => KINDS.find((entry) => entry.kind === kind)!;
export const fieldsOf = (step: FxStep): Field[] => [...COMMON, ...(KINDS.find((entry) => entry.kind === step.do)?.fields ?? [])];

const num = (value: unknown, fallback: number) => (typeof value === "number" ? value : Array.isArray(value) ? Number(value[1]) : fallback);

/** 맞는 순간보다 먼저 시작하는 시간 */
export const leadMs = leadOf;

/** 타임라인 막대 길이를 정하는 대략의 지속 시간(ms). 맞는 순간부터 */
export function tailMs(step: FxStep): number {
  const s = step as unknown as Record<string, unknown>;
  switch (step.do) {
    case "art":
      return (step.to && !step.beam ? 0 : (step.ms ?? 460)) + Math.max(0, (step.n ?? 1) - 1) * (step.gap ?? 70);
    case "burst":
      return 700;
    case "missile":
      return 350;
    case "bolt":
      return num(s.ms, 300) + 200;
    case "along":
      return num(s.sweep, 0) + 600;
    case "sprite":
      return num(s.ms, 900);
    case "stamp":
      return 900;
    case "stroke":
      return num(s.ms, 500);
    case "snowstorm":
      return num(s.ms, 1800);
    case "projectile":
      return 650;
    case "crawl":
      return 1200;
    case "claw":
      return 500;
    case "clip":
      return Math.max(100, ...step.keys.map((key) => key.at));
    case "screen": {
      const base = SCREEN_DEFAULTS[step.effect] ?? [0, 400, 0, 0.5];
      const strength = step.strength ?? base[3];
      if (step.effect === "blink") return Math.max(1, Math.round(step.count ?? 3)) * blinkGap(step.gap, strength);
      if (step.effect === "shake") return Math.max(60, step.ms ?? base[1]);
      return (step.in ?? base[0]) + (step.ms ?? base[1]) + (step.out ?? base[2]);
    }
    case "card":
      return step.ms ?? CARD_MOTION_MS[step.effect] ?? 500;
    case "hitstop":
      return step.ms ?? 90;
    case "slowmo":
      return (step.ms ?? 600) + (step.out ?? 250);
    case "text":
      return step.ms ?? 1000;
    case "cutin":
      return step.ms ?? 1400;
  }
}

/** 타임라인 줄에 보일 짧은 설명 */
export function summary(step: FxStep): string {
  const s = step as unknown as Record<string, unknown>;
  const label = KINDS.find((entry) => entry.kind === step.do)?.label ?? step.do;
  const effect = step.do === "screen" ? SCREEN_EFFECTS.find((item) => item.value === step.effect)?.label : step.do === "card" ? `${step.at} ${CARD_EFFECTS.find((item) => item.value === step.effect)?.label ?? step.effect}` : undefined;
  const text = step.do === "text" ? textOf(step.text) : step.do === "cutin" ? textOf(step.title) || step.picture : undefined;
  const detail = effect ?? text ?? s.preset ?? s.name ?? s.pattern ?? (s.to ? `${s.from}→${s.to}` : "");
  return detail ? `${label} · ${detail}` : label;
}
