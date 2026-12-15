import { create } from "zustand";
import type { CardFx, FxPack, FxStep } from "../../fx/types";

/**
 * 연출 편집기의 편집 상태. 편집 대상은 연출 묶음(FxPack) 하나이고, 그 안의 단계 목록 하나를 골라 타임라인에 띄운다.
 * 바꿀 때마다 브라우저 저장소(localStorage)에 자동 저장되어 새로 고쳐도 남는다.
 */

export type CardHook = "judged" | "hit" | "fpLoss" | "moved" | "combo" | "comboOpen";

export const HOOKS: { hook: CardHook; label: string }[] = [
  { hook: "judged", label: "배틀 판정" },
  { hook: "hit", label: "데미지 한 번마다" },
  { hook: "fpLoss", label: "상대 FP 잃음" },
  { hook: "moved", label: "카드 이동" },
  { hook: "combo", label: "콤보로 쓸 때" },
  { hook: "comboOpen", label: "콤보 열 때" },
];

/** 타임라인에 띄운 단계 목록이 묶음 안 어디에 있는지 */
export type TrackPath =
  | { kind: "card"; code: string; hook: CardHook }
  | { kind: "state"; key: string }
  | { kind: "attached" }
  | { kind: "move"; index: number }
  /** 묶음 파티클 프리셋(단계 대신 층(Spec) 목록을 편집한다) */
  | { kind: "preset"; name: string };

export const FILE_FORMAT = "lumen-fxpack";

const STORAGE_KEY = "lumen-fx-studio";
const MAX_HISTORY = 120;

export const emptyPack = (): FxPack => ({ character: "새 캐릭터", theme: { hue: 200 }, presets: {}, cards: {} });

/** 경로가 가리키는 단계 목록(없으면 undefined) */
export function stepsAt(pack: FxPack, path: TrackPath | null): FxStep[] | undefined {
  if (!path) return undefined;
  switch (path.kind) {
    case "card":
      return pack.cards?.[path.code]?.[path.hook]?.steps;
    case "state":
      return pack.states?.[path.key]?.onset;
    case "attached":
      return pack.attached?.steps;
    case "move":
      return pack.moves?.[path.index]?.steps;
    case "preset":
      return undefined;
  }
}

/** 경로의 단계 목록을 바꾼 새 묶음 */
function withSteps(pack: FxPack, path: TrackPath, steps: FxStep[]): FxPack {
  const next = structuredClone(pack);
  switch (path.kind) {
    case "card": {
      const card = next.cards?.[path.code];
      if (!card) return pack;
      const current = (card[path.hook] ?? {}) as { steps: FxStep[] };
      (card as unknown as Record<string, unknown>)[path.hook] = { ...(path.hook === "judged" ? { when: "landed" } : {}), ...current, steps };
      break;
    }
    case "state": {
      const state = next.states?.[path.key];
      if (state) state.onset = steps;
      break;
    }
    case "attached":
      if (next.attached) next.attached.steps = steps;
      break;
    case "move": {
      const rule = next.moves?.[path.index];
      if (rule) rule.steps = steps;
      break;
    }
    case "preset":
      return pack;
  }
  return next;
}

export const samePath = (a: TrackPath | null, b: TrackPath | null) => JSON.stringify(a) === JSON.stringify(b);

interface Saved {
  pack: FxPack;
  path: TrackPath | null;
  /** 직접 넣은 그림: 이름 → data URL(webp) */
  assets?: Record<string, string>;
}

function restore(): Saved {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const saved = JSON.parse(raw) as Saved;
      if (saved?.pack?.character) return saved;
    }
  } catch {
    // 망가진 저장본은 버리고 새로 시작한다
  }
  return { pack: emptyPack(), path: null, assets: {} };
}

interface StudioState {
  pack: FxPack;
  path: TrackPath | null;
  selected: number | null;
  /** 고른 클립 키프레임(번호) */
  selectedKey: number | null;
  assets: Record<string, string>;
  setAsset: (name: string, url: string | null) => void;
  selectKey: (index: number | null) => void;
  past: string[];
  future: string[];
  /** 묶음 전체를 바꾼다(되돌리기에 남는다) */
  setPack: (pack: FxPack, path?: TrackPath | null) => void;
  /** 묶음을 고치는 함수로 바꾼다 */
  edit: (recipe: (draft: FxPack) => void) => void;
  open: (path: TrackPath | null) => void;
  select: (index: number | null) => void;
  setSteps: (steps: FxStep[]) => void;
  patchStep: (index: number, patch: Record<string, unknown>) => void;
  replaceStep: (index: number, step: FxStep) => void;
  addStep: (step: FxStep) => void;
  removeStep: (index: number) => void;
  duplicateStep: (index: number) => void;
  moveStep: (index: number, delta: number) => void;
  undo: () => void;
  redo: () => void;
}

const saved = restore();

export const useStudio = create<StudioState>((set, get) => {
  /** 지금 상태를 되돌리기 목록에 남기고 바꾼다 */
  const commit = (pack: FxPack, extra: Partial<StudioState> = {}) => {
    const { pack: before, past } = get();
    set({ pack, past: [...past, JSON.stringify(before)].slice(-MAX_HISTORY), future: [], ...extra });
  };
  const steps = () => stepsAt(get().pack, get().path) ?? [];
  const writeSteps = (next: FxStep[], selected?: number | null) => {
    const { pack, path } = get();
    if (!path) return;
    commit(withSteps(pack, path, next), selected === undefined ? {} : { selected });
  };
  return {
    pack: saved.pack,
    path: saved.path,
    selected: null,
    selectedKey: null,
    assets: saved.assets ?? {},
    setAsset: (name, url) => {
      const assets = { ...get().assets };
      if (url) assets[name] = url;
      else delete assets[name];
      set({ assets });
    },
    selectKey: (selectedKey) => set({ selectedKey }),
    past: [],
    future: [],
    setPack: (pack, path = null) => commit(pack, { path, selected: null }),
    edit: (recipe) => {
      const draft = structuredClone(get().pack);
      recipe(draft);
      commit(draft);
    },
    open: (path) => set({ path, selected: null }),
    select: (selected) => set(selected === get().selected ? { selected } : { selected, selectedKey: null }),
    setSteps: (next) => writeSteps(next),
    patchStep: (index, patch) => {
      const list = steps().slice();
      const step = { ...(list[index] as unknown as Record<string, unknown>) };
      for (const [key, value] of Object.entries(patch)) {
        if (value === undefined) delete step[key];
        else step[key] = value;
      }
      list[index] = step as unknown as FxStep;
      writeSteps(list);
    },
    replaceStep: (index, step) => {
      const list = steps().slice();
      list[index] = step;
      writeSteps(list);
    },
    addStep: (step) => {
      const list = [...steps(), step];
      writeSteps(list, list.length - 1);
    },
    removeStep: (index) => {
      const list = steps().filter((_, i) => i !== index);
      writeSteps(list, list.length ? Math.min(index, list.length - 1) : null);
    },
    duplicateStep: (index) => {
      const list = steps().slice();
      list.splice(index + 1, 0, structuredClone(list[index]));
      writeSteps(list, index + 1);
    },
    moveStep: (index, delta) => {
      const list = steps().slice();
      const to = index + delta;
      if (to < 0 || to >= list.length) return;
      [list[index], list[to]] = [list[to], list[index]];
      writeSteps(list, to);
    },
    undo: () => {
      const { past, future, pack } = get();
      const last = past[past.length - 1];
      if (!last) return;
      set({ pack: JSON.parse(last) as FxPack, past: past.slice(0, -1), future: [JSON.stringify(pack), ...future], selected: null });
    },
    redo: () => {
      const { past, future, pack } = get();
      const nextRaw = future[0];
      if (!nextRaw) return;
      set({ pack: JSON.parse(nextRaw) as FxPack, past: [...past, JSON.stringify(pack)], future: future.slice(1), selected: null });
    },
  };
});

// 바뀔 때마다 자동 저장(잦은 입력은 묶어서)
let saveTimer: ReturnType<typeof setTimeout> | undefined;
useStudio.subscribe((state) => {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ pack: state.pack, path: state.path, assets: state.assets } satisfies Saved));
    } catch {
      // 저장소가 가득 차도 편집은 계속한다(그림이 너무 많을 때). 내보내기로 따로 저장해야 한다
      console.warn("[fx-studio] 자동 저장 실패: 브라우저 저장 공간이 모자랍니다. 내보내기로 저장하세요");
    }
  }, 300);
});

/** 새 카드 연출 */
export const newCard = (name: string): CardFx => ({ name, judged: { when: "landed", steps: [] } });

/** 묶음 단계들이 이름으로 부르는 그림 */
export function imageNames(pack: FxPack): Set<string> {
  const names = new Set<string>();
  const visit = (steps: FxStep[] | undefined) => {
    for (const step of steps ?? []) if ("name" in step && typeof step.name === "string") names.add(step.name);
  };
  for (const card of Object.values(pack.cards ?? {})) {
    for (const hook of HOOKS) visit(card[hook.hook]?.steps);
  }
  for (const state of Object.values(pack.states ?? {})) visit(state.onset);
  visit(pack.attached?.steps);
  for (const rule of pack.moves ?? []) visit(rule.steps);
  return names;
}

/** 내보낼 파일 내용. 직접 넣은 그림 중 묶음이 쓰는 것만 담는다 */
export function exportFile(pack: FxPack, assets: Record<string, string> = {}) {
  const used = imageNames(pack);
  const images = Object.fromEntries(Object.entries(assets).filter(([name]) => used.has(name)));
  return JSON.stringify({ format: FILE_FORMAT, version: 2, pack, ...(Object.keys(images).length ? { assets: images } : {}) }, null, 2);
}

/** 불러온 파일에서 묶음(과 그림)을 꺼낸다. 묶음 자체(JSON)도 받는다 */
export function parseFile(text: string): { pack: FxPack; assets: Record<string, string> } {
  const data = JSON.parse(text) as { format?: string; pack?: FxPack; assets?: Record<string, string> } & Partial<FxPack>;
  const pack = data.format === FILE_FORMAT ? data.pack : (data as FxPack);
  if (!pack || typeof pack.character !== "string") throw new Error("연출 묶음 파일이 아닙니다");
  return { pack, assets: data.format === FILE_FORMAT ? (data.assets ?? {}) : {} };
}
