import { create } from "zustand";
import type { DragPlan } from "./dragMoves";
import type { BoardCard, CardRef, LegalAction, PlayEnvelope, Side, ZoneName } from "./protocol";

export interface InspectTarget {
  card: BoardCard;
  ref: CardRef;
}

interface PlayStore {
  envelope: PlayEnvelope | null;
  inspect: InspectTarget | null;
  openZone: { owner: Side; zone: ZoneName } | null;
  notice: string | null;
  /** 선택 창을 접고 보드를 보는 중 */
  decisionCollapsed: boolean;
  setDecisionCollapsed: (collapsed: boolean) => void;
  /** 효과 선택에서 고른 선택지 id(선택 창과 보드가 함께 쓴다) */
  decisionPicks: string[];
  setDecisionPicks: (ids: string[]) => void;
  /** 설정 · 빠른 확정: 카드 옮기기 선택에서 옮겨야 할 장 수를 다 옮기면 확정 버튼 없이 바로 보낸다. */
  quickConfirm: boolean;
  setQuickConfirm: (on: boolean) => void;
  /** 설정 · 편의성: 일부 효과의 선택을 자동으로 결정한다. 항목별로는 convenienceItems로 켜고 끈다. */
  convenience: boolean;
  setConvenience: (on: boolean) => void;
  /** 설정 · 편의성 세부: 항목별 사용 여부(편의성이 켜져 있을 때만 적용된다) */
  convenienceItems: Record<ConvenienceItem, boolean>;
  setConvenienceItem: (item: ConvenienceItem, on: boolean) => void;
  /** 펼친 더미 패널(ZoneDock)을 가렸는지 */
  dockHidden: boolean;
  setDockHidden: (hidden: boolean) => void;
  /** 수동 모드·훈련장: 더미를 눌러 펼쳐 둔 패널("p1:side" 꼴). 카드를 끌어 다른 영역으로 옮긴다. */
  pinnedPiles: string[];
  /** 훈련장의 게임 바깥("outside")도 펼쳐 둘 수 있다(OutsidePile) */
  togglePinnedPile: (owner: Side, zone: ZoneName | "outside") => void;
  /** 끌고 있는 카드의 계획. active는 출발 영역 밖으로 나가 마스크를 보이는 중 */
  drag: (DragPlan & { active: boolean }) | null;
  setDrag: (drag: (DragPlan & { active: boolean }) | null) => void;
  /** PC: 한 번 누른 카드. 위에 사용 버튼, 왼쪽에 카드 정보가 뜬다. */
  selected: InspectTarget | null;
  setSelected: (target: InspectTarget | null) => void;
  /** PC: 우클릭한 카드. 사용 버튼 없이 왼쪽 정보 패널만 띄운다. */
  peek: InspectTarget | null;
  setPeek: (target: InspectTarget | null) => void;
  /** 수동 모드: HP·FP·패시브 조정 시트를 연 플레이어 */
  playerSheet: Side | null;
  setPlayerSheet: (side: Side | null) => void;
  setEnvelope: (envelope: PlayEnvelope | null) => void;
  setInspect: (target: InspectTarget | null) => void;
  setOpenZone: (zone: { owner: Side; zone: ZoneName } | null) => void;
  flash: (message: string) => void;
}

const QUICK_CONFIRM_KEY = "lumen-play-quick-confirm";
const CONVENIENCE_KEY = "lumen-play-convenience";
const CONVENIENCE_ITEMS_KEY = "lumen-play-convenience-items";

/**
 * 편의성 세부 항목. safety_distance·pandora_box·x05_parts·mujin_skip·providence_auto는 서버가 보내는 pending_decision.convenience_rule과 같다.
 * game_start는 화면이 선택지의 trigger_event로, gwiseom_chain은 catchChain.ts가 직접 처리한다.
 */
export const CONVENIENCE_ITEM_KEYS = ["game_start", "safety_distance", "pandora_box", "x05_parts", "mujin_skip", "providence_auto", "gwiseom_chain"] as const;
export type ConvenienceItem = (typeof CONVENIENCE_ITEM_KEYS)[number];

/** 저장된 적이 없는 항목은 켜진 것으로 본다. */
function storedConvenienceItems(): Record<ConvenienceItem, boolean> {
  let saved: Record<string, unknown> = {};
  try {
    const parsed = JSON.parse(localStorage.getItem(CONVENIENCE_ITEMS_KEY) || "{}");
    if (parsed && typeof parsed === "object") saved = parsed as Record<string, unknown>;
  } catch {
    /* 읽지 못하면 모두 켠다 */
  }
  return Object.fromEntries(
    CONVENIENCE_ITEM_KEYS.map((key) => [key, saved[key] !== false]),
  ) as Record<ConvenienceItem, boolean>;
}

function storedFlag(key: string): boolean {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

let noticeTimer: ReturnType<typeof setTimeout> | undefined;

export const usePlay = create<PlayStore>((set, get) => ({
  envelope: null,
  inspect: null,
  openZone: null,
  notice: null,
  decisionCollapsed: false,
  setDecisionCollapsed: (decisionCollapsed) => set({ decisionCollapsed }),
  decisionPicks: [],
  setDecisionPicks: (decisionPicks) => set({ decisionPicks }),
  quickConfirm: storedFlag(QUICK_CONFIRM_KEY),
  setQuickConfirm: (quickConfirm) => {
    try {
      localStorage.setItem(QUICK_CONFIRM_KEY, quickConfirm ? "1" : "0");
    } catch {
      /* 저장하지 못해도 이번 접속에는 적용된다 */
    }
    set({ quickConfirm });
  },
  convenience: storedFlag(CONVENIENCE_KEY),
  setConvenience: (convenience) => {
    try {
      localStorage.setItem(CONVENIENCE_KEY, convenience ? "1" : "0");
    } catch {
      /* 저장하지 못해도 이번 접속에는 적용된다 */
    }
    set({ convenience });
  },
  convenienceItems: storedConvenienceItems(),
  setConvenienceItem: (item, on) => {
    const convenienceItems = { ...get().convenienceItems, [item]: on };
    try {
      localStorage.setItem(CONVENIENCE_ITEMS_KEY, JSON.stringify(convenienceItems));
    } catch {
      /* 저장하지 못해도 이번 접속에는 적용된다 */
    }
    set({ convenienceItems });
  },
  dockHidden: false,
  setDockHidden: (dockHidden) => set({ dockHidden }),
  pinnedPiles: [],
  togglePinnedPile: (owner, zone) => {
    const key = `${owner}:${zone}`;
    const current = get().pinnedPiles;
    // 화면이 좁으니 최근 3개까지만 펼쳐 둔다.
    const pinnedPiles = current.includes(key) ? current.filter((item) => item !== key) : [...current, key].slice(-3);
    set({ pinnedPiles, dockHidden: false });
  },
  drag: null,
  setDrag: (drag) => set({ drag }),
  selected: null,
  setSelected: (selected) => set({ selected, peek: null }),
  peek: null,
  setPeek: (peek) => set({ peek }),
  playerSheet: null,
  setPlayerSheet: (playerSheet) => set({ playerSheet }),
  setEnvelope: (envelope) => set({ envelope }),
  setInspect: (inspect) => set({ inspect }),
  setOpenZone: (openZone) => set({ openZone }),
  flash: (notice) => {
    clearTimeout(noticeTimer);
    set({ notice });
    noticeTimer = setTimeout(() => set({ notice: null }), 2200);
  },
}));

/** 화면 아래쪽에 올 플레이어. 관전자는 p1 시점으로 본다. */
export function perspective(envelope: PlayEnvelope): { me: Side; opp: Side } {
  const me: Side = envelope.role === "p2" ? "p2" : "p1";
  return { me, opp: me === "p1" ? "p2" : "p1" };
}

/** 이 행동을 낼 자리. 훈련장은 한 화면이 양쪽 행동을 받으므로 상대 자리의 행동이 있다(LegalAction.seat). */
export function actionSeat(envelope: PlayEnvelope, action: LegalAction): Side {
  return action.seat ?? perspective(envelope).me;
}

export function refKey(ref: Pick<CardRef, "owner" | "zone" | "index">): string {
  return `${ref.owner}:${ref.zone}:${ref.index}`;
}

export interface ActionIndex {
  /** refKey → 그 카드에 묶인 행동들 */
  byCard: Map<string, LegalAction[]>;
  /** 카드 instance id → 그 카드에 묶인 행동들(화면에서 옮겨 둔 카드도 찾을 수 있다) */
  byInstance: Map<string, LegalAction[]>;
  primary: LegalAction[];
  secondary: LegalAction[];
  decision: LegalAction | null;
  system: LegalAction[];
}

export function indexActions(actions: LegalAction[]): ActionIndex {
  const index: ActionIndex = { byCard: new Map(), byInstance: new Map(), primary: [], secondary: [], decision: null, system: [] };
  for (const action of actions) {
    switch (action.ui.kind) {
      case "card":
        for (const ref of action.ui.cards) {
          const key = refKey(ref);
          index.byCard.set(key, [...(index.byCard.get(key) ?? []), action]);
          if (ref.instance_id) {
            const id = String(ref.instance_id);
            index.byInstance.set(id, [...(index.byInstance.get(id) ?? []), action]);
          }
        }
        break;
      case "primary":
        index.primary.push(action);
        break;
      case "decision":
        index.decision = action;
        break;
      case "system":
        index.system.push(action);
        break;
      default:
        index.secondary.push(action);
    }
  }
  return index;
}

/**
 * 모바일 화면: 세로, 760px 이하, 또는 높이 500px 이하(휴대폰 가로). 카드 정보를 모달로 보여 주고
 * 터치 조작을 쓴다. 넓은 화면은 왼쪽 패널로 보여 준다. styles.css의 같은 미디어 쿼리와 맞춘다.
 * 휴대폰 가로는 그 위에 가로 전용 보드 배치(styles.css 끝의 휴대폰 가로 블록)를 덧씌운다.
 */
export const COMPACT_QUERY = "(orientation: portrait), (max-width: 760px), (max-height: 500px)";

/** 카드 우클릭: PC는 왼쪽 정보 패널(사용 버튼 없이), 모바일은 카드 정보 모달 */
export function showCardInfo(target: InspectTarget) {
  if (target.card.hidden) return;
  if (window.matchMedia(COMPACT_QUERY).matches) usePlay.getState().setInspect(target);
  else usePlay.setState({ peek: target });
}

/**
 * 보드 카드에 묶인 행동. 공개 카드는 instance id로 찾는다: 화면에서만 옮겨 둔 카드(콤보 첫 카드, 효과 선택)
 * 때문에 같은 존의 다른 카드 위치(index)가 서버와 달라질 수 있다.
 */
export function cardActions(index: ActionIndex, ref: Pick<CardRef, "owner" | "zone" | "index">, card?: BoardCard | null): LegalAction[] {
  if (card && !card.hidden && card.instance_id) {
    const found = index.byInstance.get(String(card.instance_id));
    if (found) return found;
    if (index.byInstance.size) return [];
  }
  return index.byCard.get(refKey(ref)) ?? [];
}
