/**
 * 계산기 HP·보호막 조작부 모델. 웹(esbuild 번들 CalculatorPadModel)과 앱이 함께 쓴다.
 * - 버튼 방식: 3버튼(텐키) · 4버튼 · 8버튼 · 자율(캐릭터별 레이아웃)
 * - 자율 레이아웃: 2행 4열 칸. "열 줄이기"는 그 행의 칸 수를 하나 줄이고, 맞닿은 같은 버튼은 하나로 합친다.
 */
export type Side = "p1" | "p2";
export type ButtonMode = "3" | "4" | "8" | "custom";
export const BUTTON_MODES: ButtonMode[] = ["3", "4", "8", "custom"];
export const isButtonMode = (value: unknown): value is ButtonMode => BUTTON_MODES.includes(value as ButtonMode);

/** fp_*는 3버튼 텐키에서만 쓴다(자율 레이아웃에는 넣을 수 없다). */
export type PadKind = "damage" | "heal" | "shield_down" | "shield_up" | "shield_reset" | "shrink" | "fp_down" | "fp_up" | "fp_reset";
export const PAD_KINDS: PadKind[] = ["damage", "heal", "shield_down", "shield_up", "shield_reset", "shrink"];
export type PadItem = { kind: PadKind; value: number };
export type PadSlots = (PadItem | null)[];
/** mirror: 2P 자리에서는 좌우를 뒤집어 보여 준다(기본 버튼 배치와 같은 규칙). */
export type PadLayout = { slots: PadSlots; mirror: boolean };
export type PadLayouts = Record<string, PadLayout>;
export const PAD_ROWS = 2;
export const PAD_COLUMNS = 4;
export const PAD_SLOTS = PAD_ROWS * PAD_COLUMNS;
export const PAD_MAX_VALUE = 9999;
export const padLayoutsKey = "lumengg-calculator-layouts-v1";

const hasValue = (kind: PadKind) => kind !== "shield_reset" && kind !== "fp_reset" && kind !== "shrink";
/** 버튼 수치. 1~9999의 정수만 쓴다. */
export function padValue(value: unknown, fallback = 100): number {
  const number = Math.round(Number(value));
  return Number.isFinite(number) && number > 0 ? Math.min(PAD_MAX_VALUE, number) : fallback;
}
export function padItem(kind: PadKind, value: unknown = 100): PadItem {
  return { kind, value: hasValue(kind) ? padValue(value) : 0 };
}
export const isAction = (item: PadItem | null | undefined): item is PadItem => !!item && item.kind !== "shrink";
export const emptySlots = (): PadSlots => Array.from({ length: PAD_SLOTS }, () => null);

/** 저장된 값을 확인해 레이아웃으로 바꾼다. 기능하는 버튼이 하나도 없으면 null. */
export function padLayout(raw: unknown): PadLayout | null {
  const source = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : null;
  if (!source || !Array.isArray(source.slots)) return null;
  const list = source.slots as unknown[];
  const slots = emptySlots().map((_, index) => {
    const entry = list[index] as Record<string, unknown> | null | undefined;
    return entry && typeof entry === "object" && PAD_KINDS.includes(entry.kind as PadKind)
      ? padItem(entry.kind as PadKind, entry.value)
      : null;
  });
  return slots.some(isAction) ? { slots, mirror: source.mirror !== false } : null;
}
export function padLayouts(raw: unknown): PadLayouts {
  const result: PadLayouts = {};
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return result;
  for (const [id, value] of Object.entries(raw as Record<string, unknown>)) {
    const layout = /^\d+$/.test(id) ? padLayout(value) : null;
    if (layout) result[id] = layout;
  }
  return result;
}
const slotsOf = (values: (number | "reset" | "shrink" | [PadKind, number])[]): PadSlots =>
  values.map((value) =>
    value === "reset"
      ? padItem("shield_reset")
      : value === "shrink"
        ? padItem("shrink")
        : Array.isArray(value)
          ? padItem(value[0], value[1])
          : padItem(value < 0 ? "damage" : "heal", Math.abs(value)),
  );
/** 편집기에서 불러올 수 있는 시작 배치. */
export const PAD_PRESETS: Record<"4" | "8", PadSlots> = {
  "4": slotsOf([-500, -100, 100, 500, ["shield_down", 100], "reset", ["shield_up", 100], "shrink"]),
  "8": slotsOf([-600, -500, -400, -300, -200, -100, 100, 200]),
};

/** 화면에 실제로 그릴 방식. 보호막 특성은 8버튼 대신 4버튼, 저장된 레이아웃이 없는 자율은 4버튼. */
export function boardMode(mode: ButtonMode | null, shieldTrait: boolean, layout: PadLayout | null | undefined): ButtonMode {
  if (mode === "8") return shieldTrait ? "4" : "8";
  if (mode === "custom") return layout ? "custom" : "4";
  return mode || "4";
}

/* ---------- 편집 ---------- */
export function placeItem(slots: PadSlots, index: number, item: PadItem | null): PadSlots {
  if (index < 0 || index >= PAD_SLOTS) return slots;
  return slots.map((current, i) => (i === index ? item : current));
}
/** 칸끼리 끌면 서로 자리를 바꾼다. */
export function moveItem(slots: PadSlots, from: number, to: number): PadSlots {
  if (from === to || !slots[from] || to < 0 || to >= PAD_SLOTS) return slots;
  return slots.map((current, i) => (i === to ? slots[from]! : i === from ? slots[to]! : current));
}
export function flipSlots(slots: PadSlots): PadSlots {
  return Array.from({ length: PAD_ROWS }, (_, row) =>
    slots.slice(row * PAD_COLUMNS, (row + 1) * PAD_COLUMNS).reverse(),
  ).flat();
}

/* ---------- 글자 ---------- */
/** short: 100의 배수에서 00을 뺀다(500 → 5). */
export function shortValue(value: number, short: boolean): string {
  return String(short && value !== 0 && value % 100 === 0 ? value / 100 : value);
}
export function stepLabel(amount: number, short = false): string {
  return (amount > 0 ? "+" : "−") + shortValue(Math.abs(amount), short);
}
export function padLabel(item: PadItem, short = false): string {
  if (item.kind === "shield_reset" || item.kind === "fp_reset") return "RESET";
  if (item.kind === "shrink") return "";
  return stepLabel(["damage", "shield_down", "fp_down"].includes(item.kind) ? -item.value : item.value, short);
}
export type PadTone = "damage" | "heal" | "shield" | "fp" | "none";
export function padTone(kind: PadKind): PadTone {
  if (kind.startsWith("fp")) return "fp";
  return kind === "damage" ? "damage" : kind === "heal" ? "heal" : kind === "shrink" ? "none" : "shield";
}
/** 버튼이 보낼 조작. */
export type PadInput = { kind: "hp" | "shield" | "shield_reset" | "fp" | "fp_reset"; amount: number };
export function padInput(item: PadItem): PadInput | null {
  switch (item.kind) {
    case "damage":
      return { kind: "hp", amount: -item.value };
    case "heal":
      return { kind: "hp", amount: item.value };
    case "shield_down":
      return { kind: "shield", amount: -item.value };
    case "shield_up":
      return { kind: "shield", amount: item.value };
    case "shield_reset":
      return { kind: "shield_reset", amount: 0 };
    case "fp_down":
      return { kind: "fp", amount: -item.value };
    case "fp_up":
      return { kind: "fp", amount: item.value };
    case "fp_reset":
      return { kind: "fp_reset", amount: 0 };
    default:
      return null;
  }
}

/* ---------- 병합 도형 ---------- */
export type Rect = { x: number; y: number; w: number; h: number };
/** 둥근 모서리: 왼쪽 위 · 오른쪽 위 · 오른쪽 아래 · 왼쪽 아래. 이어진 쪽은 각지게 둔다. */
export type Piece = Rect & { corners: [boolean, boolean, boolean, boolean] };
export type PadButton = {
  id: string;
  item: PadItem;
  label: string;
  tone: PadTone;
  /** 행마다 하나씩인 조각과, 위아래 조각 사이 틈을 메우는 이음새. */
  pieces: Piece[];
  seams: Rect[];
  /** 글자를 놓을 자리(가장 크게 쓸 수 있는 사각형)와 글자 크기. */
  box: Rect;
  fontSize: number;
};
// 4칸·3칸·2칸 행의 경계를 정수로 비교하기 위한 단위(최소공배수).
const UNITS = 12;
type Run = { row: number; from: number; to: number; item: PadItem; group: number };
const sameItem = (a: PadItem, b: PadItem) => a.kind === b.kind && a.value === b.value;

function padRuns(slots: PadSlots, mirrored: boolean): { runs: Run[]; rows: number } {
  const rows = Array.from({ length: PAD_ROWS }, (_, row) =>
    slots.slice(row * PAD_COLUMNS, (row + 1) * PAD_COLUMNS).filter((item) => item?.kind !== "shrink"),
  ).filter((row) => row.length);
  const runs: Run[] = [];
  rows.forEach((source, row) => {
    const items = mirrored ? [...source].reverse() : source;
    const unit = UNITS / items.length;
    items.forEach((item, index) => {
      if (!item) return;
      const last = runs[runs.length - 1];
      if (last && last.row === row && last.to === index * unit && sameItem(last.item, item)) last.to += unit;
      else runs.push({ row, from: index * unit, to: (index + 1) * unit, item, group: runs.length });
    });
  });
  // 위아래로 겹치는 같은 버튼을 한 묶음으로 잇는다.
  for (const top of runs)
    for (const bottom of runs)
      if (top.row === 0 && bottom.row === 1 && sameItem(top.item, bottom.item) && overlap(top, bottom) > 0) {
        const [keep, drop] = [Math.min(top.group, bottom.group), Math.max(top.group, bottom.group)];
        runs.forEach((run) => {
          if (run.group === drop) run.group = keep;
        });
      }
  return { runs, rows: rows.length };
}
const overlap = (a: Run, b: Run) => Math.min(a.to, b.to) - Math.max(a.from, b.from);

/** 글자 폭(em). 굵은 숫자 기준의 어림값. */
export function labelEms(label: string): number {
  return [...label].reduce((sum, char) => sum + (/[A-Z]/.test(char) ? 0.74 : 0.66), 0) || 1;
}
export function fitFont(label: string, box: { w: number; h: number }, max: number, min = 10): number {
  return Math.max(min, Math.min(max, Math.floor(Math.min((box.w - 8) / labelEms(label), box.h * 0.6))));
}

/** 레이아웃을 주어진 크기에 그릴 버튼 목록으로 바꾼다. 좌표는 px, 왼쪽 위가 원점이다. */
export function padButtons(
  slots: PadSlots,
  options: { width: number; height: number; gap: number; mirrored?: boolean; short?: boolean; maxFont?: number },
): PadButton[] {
  const { width, height, gap, mirrored = false, short = false, maxFont = 40 } = options;
  const { runs, rows } = padRuns(slots, mirrored);
  if (!rows || width <= 0 || height <= 0) return [];
  const rowHeight = (height - gap * (rows - 1)) / rows;
  const rect = (from: number, to: number, row: number): Rect => ({
    x: (from / UNITS) * (width + gap),
    y: row * (rowHeight + gap),
    w: ((to - from) / UNITS) * (width + gap) - gap,
    h: rowHeight,
  });
  const groups = new Map<number, Run[]>();
  runs.forEach((run) => groups.set(run.group, [...(groups.get(run.group) || []), run]));
  return [...groups.values()].map((members) => {
    const item = members[0]!.item;
    const label = padLabel(item, short);
    const links = members.flatMap((top) =>
      members
        .filter((bottom) => top.row === 0 && bottom.row === 1 && overlap(top, bottom) > 0)
        .map((bottom) => ({ from: Math.max(top.from, bottom.from), to: Math.min(top.to, bottom.to) })),
    );
    const linkedAt = (edge: "from" | "to", value: number) => links.some((link) => link[edge] === value);
    const pieces = members.map((run): Piece => {
      const open = [!linkedAt("from", run.from), !linkedAt("to", run.to)] as const;
      return {
        ...rect(run.from, run.to, run.row),
        corners: run.row === 0 ? [true, true, open[1], open[0]] : [open[0], open[1], true, true],
      };
    });
    const seams = links.map((link): Rect => {
      const area = rect(link.from, link.to, 0);
      return { x: area.x, y: rowHeight, w: area.w, h: gap };
    });
    const candidates: Rect[] = [
      ...links.map((link) => ({ ...rect(link.from, link.to, 0), h: height })),
      ...pieces.map(({ x, y, w, h }) => ({ x, y, w, h })),
    ];
    const box = candidates.reduce((best, next) => {
      const [a, b] = [fitFont(label, best, maxFont), fitFont(label, next, maxFont)];
      return b > a || (b === a && next.w * next.h > best.w * best.h) ? next : best;
    });
    return {
      id: `${item.kind}:${item.value}:${members[0]!.row}:${members[0]!.from}`,
      item,
      label,
      tone: padTone(item.kind),
      pieces,
      seams,
      box,
      fontSize: fitFont(label, box, maxFont),
    };
  });
}

/* ---------- 3버튼 텐키 ---------- */
export type OpenerKind = "shield" | "damage" | "heal";
/** fp_up·fp_down은 FP의 +·− 버튼을 끌 때 열린다(그냥 누르면 평소처럼 1씩 바뀐다). */
export type KeypadKind = OpenerKind | "fp_up" | "fp_down";
/** 3버튼 순서. 2P는 바깥쪽부터 −가 오도록 뒤집는다. */
export function keypadOpeners(mirrored: boolean): OpenerKind[] {
  const order: OpenerKind[] = ["damage", "shield", "heal"];
  return mirrored ? order.reverse() : order;
}
export const KEYPAD_SYMBOLS: Record<OpenerKind, string> = { damage: "−", shield: "0", heal: "+" };
export type KeypadKey = { id: string; label: string; item: PadItem; row: number; column: number; span: number };
/** 텐키 배치(위에서부터 789 · 456 · 123). 보호막은 789 자리에, FP는 123 아래에 RESET 하나를 둔다. */
export function keypadKeys(kind: KeypadKind): KeypadKey[] {
  const digits = (kind === "shield" ? [4, 5, 6, 1, 2, 3] : [7, 8, 9, 4, 5, 6, 1, 2, 3]).map((digit): KeypadKey => ({
    id: String(digit),
    label: String(digit),
    item: kind === "fp_up" || kind === "fp_down" ? padItem(kind, digit) : padItem(kind === "shield" ? "shield_up" : kind, digit * 100),
    row: 2 - Math.floor((digit - 1) / 3),
    column: (digit - 1) % 3,
    span: 1,
  }));
  if (kind === "shield") return [{ id: "reset", label: "RESET", item: padItem("shield_reset"), row: 0, column: 0, span: 3 }, ...digits];
  if (kind === "fp_up" || kind === "fp_down") return [...digits, { id: "reset", label: "RESET", item: padItem("fp_reset"), row: 3, column: 0, span: 3 }];
  return digits;
}
type KeyCell = { row: number; column: number; span: number };
export const keyRows = (keys: KeyCell[]) => Math.max(...keys.map((key) => key.row)) + 1;
export function keypadRects(kind: KeypadKind, area: Rect, gap: number): (KeypadKey & Rect)[] {
  return keyRects(keypadKeys(kind), area, gap);
}
function keyRects<T extends KeyCell>(keys: T[], area: Rect, gap: number): (T & Rect)[] {
  const rows = keyRows(keys);
  const [w, h] = [(area.w - gap * 2) / 3, (area.h - gap * (rows - 1)) / rows];
  return keys.map((key) => ({
    ...key,
    x: area.x + key.column * (w + gap),
    y: area.y + key.row * (h + gap),
    w: w * key.span + gap * (key.span - 1),
    h,
  }));
}
export function rectAt<T extends Rect>(rects: T[], x: number, y: number): T | null {
  return rects.find((rect) => x >= rect.x && x <= rect.x + rect.w && y >= rect.y && y <= rect.y + rect.h) || null;
}

/* ---------- 체력 입력 텐키 ---------- */
export type HpKey = KeyCell & { id: string; label: string };
/** 789 · 456 · 123 · 00/000/← */
export const HP_KEYS: HpKey[] = ["7", "8", "9", "4", "5", "6", "1", "2", "3", "00", "000", "back"].map((id, index) => ({
  id,
  label: id === "back" ? "←" : id,
  row: Math.floor(index / 3),
  column: index % 3,
  span: 1,
}));
export const hpKeyRects = (area: Rect, gap: number) => keyRects(HP_KEYS, area, gap);
/** 누른 키를 입력값에 더한다. 최대 체력을 넘으면 최대 체력으로 맞춘다(최대를 모르면 50000까지). */
export function typeHp(text: string, key: string, maximum: number): string {
  if (key === "back") return text.slice(0, -1);
  if (!/^\d+$/.test(key)) return text;
  return String(Math.min(Number(text + key), maximum > 0 ? maximum : 50000));
}
/** 체력을 value로 맞추는 조작. 보호막이 있으면 먼저 깎인 만큼을 되돌려 보호막은 그대로 둔다. */
export function hpSetInputs(hp: number, shield: number, value: number): PadInput[] {
  if (value > hp) return [{ kind: "hp", amount: value - hp }];
  if (value === hp) return [];
  const damage: PadInput = { kind: "hp", amount: value - hp - shield };
  return shield > 0 ? [damage, { kind: "shield", amount: shield }] : [damage];
}
/** 이만큼 움직이면 누르기가 아니라 끌기로 본다(px). */
export const DRAG_DISTANCE = 10;
export const LONG_PRESS_MS = 450;
