import { create } from "zustand";
import type { Side, VisibleCard } from "../protocol";
import { clearClash } from "./clash";
import { clearBoardFx } from "./boardFx";

/** 화면 가운데 큰 알림 */
export type Banner =
  | { id: number; kind: "phase"; title: string; sub?: string }
  /** big: 콤보·캐치처럼 크게 터뜨리는 알림(충격파 고리와 화면 가장자리 빛이 함께 나온다) */
  | { id: number; kind: "text"; title: string; tone?: Tone; big?: boolean; sub?: string; scale?: number }
  /** 효과로 고른 패를 양쪽이 함께 확인하는 연출(요한 선언 등). side를 주면 가운데가 아니라 그쪽 효과 발동 카드가 뜨는 자리에 띄운다 */
  | { id: number; kind: "card"; title: string; sub?: string; card: VisibleCard; tone?: Tone; backdrop?: string; side?: Side };

export type Tone = "good" | "bad" | "neutral";

/** 초상 위로 떠오르는 숫자 */
export interface Float {
  id: number;
  side: Side;
  text: string;
  tone: "damage" | "heal" | "fp" | "info";
}

/** 발동한 효과 한 줄(위쪽 띠) */
export interface Ribbon {
  id: number;
  side: Side | "system";
  card: string;
  text: string;
}

/**
 * 효과가 발동한 카드를 잠깐 크게 띄우는 연출. 발동한 쪽 편에 카드와 효과문을 보여 준다.
 * from은 보드 위 그 카드의 가운데·너비(화면 좌표)로, 있으면 그 자리에서 날아오른다.
 */
export interface Activation {
  id: number;
  side: Side | "system";
  card: VisibleCard;
  label: string;
  text: string;
  from?: { x: number; y: number; width: number };
}

/**
 * 화면 전체를 쓰는 카드 연출(anim/cardFx.ts가 고른다).
 * - ultimate: 얼티밋이 배틀 존에 공개될 때 카드가 띠를 타고 들어오는 컷인
 * - night_veil: 레브 「밤의 장막」 발동(화면에 밤이 내려앉는다)
 * - execution: 리타 「이단처형」 마무리(+300) 적중(초승달 참격)
 * - last_word: 핀프 「라스트 워드」 사용 후 파츠 해제(장갑이 터져 나간다)
 * - combo_start / combo_end: 콤보 시작 띠, 콤보가 끝나면 쓴 카드를 띠 위에 늘어놓는다
 */
/**
 * 효과로 여러 장의 손패가 한꺼번에 공개될 때(샤프 마인드 등) 시작 패 확인처럼 한 창에 모아 보여 준다.
 * groups는 손패 주인별 공개된 카드.
 */
export interface Reveal {
  id: number;
  groups: { side: Side; cards: VisibleCard[] }[];
}

export type CutInKind = "ultimate" | "night_veil" | "execution" | "last_word" | "combo_start" | "combo_end" | "custom";

export interface CutIn {
  id: number;
  side: Side;
  kind: CutInKind;
  /** 연출을 본 사람 기준으로 내 쪽인지(띠가 들어오는 방향·색) */
  mine: boolean;
  title: string;
  sub?: string;
  card?: VisibleCard;
  /** 콤보 종료 때 늘어놓을 카드(시작 카드부터 쓴 순서대로) */
  cards?: VisibleCard[];
  /** 콤보 종료: 콤보 수(카드를 여러 줄로 나눌지 정한다) */
  comboCount?: number;
  /** 캐릭터 색(초상 테두리와 같은 값) */
  color?: string;
  /** 함께 비칠 배경 그림(backdrops의 이름) */
  image?: string;
  /** custom: 띠 바탕에 흐르는 글자(기본 title) */
  word?: string;
  /** custom: 카드 대신 띠 위에 올릴 그림 주소(effects 그림, 캐릭터 그림 등) */
  picture?: string;
}

/** 콤보 중 쌓이는 횟수와 데미지. 콤보가 끝나면 종료 띠(combo_end)가 이어받는다. */
export interface ComboMeter {
  id: number;
  side: Side;
  mine: boolean;
  count: number;
  /** 히트·카운터로 콤보 타임을 연 공격 기술을 1콤보로 센 몫(0 또는 1). 이어진 기술이 없으면 종료 띠를 띄우지 않는다. */
  base: number;
  damage: number;
  /** 시작 카드와 콤보로 쓴 카드(순서대로). 종료 띠에 늘어놓는다. */
  cards: VisibleCard[];
  /** 지금 처리 중인 콤보 기술 */
  current?: string;
}

/** 연출은 끌 수 없다(카드 이동이 안 보이면 게임을 따라갈 수 없다). */
export type PlaybackSpeed = 1 | 2;

interface FxStore {
  banner: Banner | null;
  floats: Float[];
  ribbon: Ribbon | null;
  activation: Activation | null;
  cutin: CutIn | null;
  combo: ComboMeter | null;
  reveal: Reveal | null;
  /** side → 마지막으로 맞은 시각 id. 값이 바뀌면 초상이 흔들린다. */
  shake: Partial<Record<Side, number>>;
  /**
   * "p1.hp"처럼 플레이어·수치별로, 날아가는 숫자가 도착하기 전까지 초상에 보여 줄 값(anim/stats.ts).
   * pending은 아직 도착하지 않은 숫자 개수.
   */
  statHold: Record<string, { value: number; pending: number }>;
  /** 재생 중인지(조작을 막고 '진행 중' 표시) */
  playing: boolean;
  /** 화면에 올릴 더 새 서버 상태가 기다리는 중(이벤트 재생 전후). 이 동안 보이는 타이머는 지난 것이다. */
  behind: boolean;
  /** 재생 속도 */
  speed: PlaybackSpeed;
  setSpeed: (speed: PlaybackSpeed) => void;
  /** 카드 전용 연출(얼티밋 컷인, 밤의 장막 같은 효과 연출, 블랙 다트·니들 스파이크, 매혹 하트 연기). 기본 켬 */
  cardFx: boolean;
  setCardFx: (on: boolean) => void;
}

const CARD_FX_KEY = "lumen-play-card-fx";

function storedCardFx(): boolean {
  try {
    return localStorage.getItem(CARD_FX_KEY) !== "0";
  } catch {
    return true;
  }
}

function storedSpeed(): PlaybackSpeed {
  try {
    const raw = localStorage.getItem("lumen-play-speed");
    // 예전에 저장한 "연출 끔"(0)은 ×1로 되돌린다.
    return raw === "2" ? 2 : 1;
  } catch {
    return 1;
  }
}

export const useFx = create<FxStore>((set) => ({
  banner: null,
  floats: [],
  ribbon: null,
  activation: null,
  cutin: null,
  reveal: null,
  combo: null,
  shake: {},
  statHold: {},
  playing: false,
  behind: false,
  speed: storedSpeed(),
  setSpeed: (speed) => {
    try {
      localStorage.setItem("lumen-play-speed", String(speed));
    } catch {
      /* 저장 못 해도 이번 접속에는 적용된다 */
    }
    set({ speed });
  },
  cardFx: storedCardFx(),
  setCardFx: (cardFx) => {
    try {
      localStorage.setItem(CARD_FX_KEY, cardFx ? "1" : "0");
    } catch {
      /* 저장 못 해도 이번 접속에는 적용된다 */
    }
    set({ cardFx });
  },
}));

let nextId = 1;
export const fxId = () => nextId++;

const timers = new Set<ReturnType<typeof setTimeout>>();

export function later(ms: number, run: () => void) {
  const timer = setTimeout(() => {
    timers.delete(timer);
    run();
  }, ms);
  timers.add(timer);
}

type WithoutId<T> = T extends unknown ? Omit<T, "id"> : never;

const atSide = (banner: WithoutId<Banner> | null) => banner?.kind === "card" && !!banner.side;

export function showBanner(banner: WithoutId<Banner>, ms: number) {
  const id = fxId();
  // 효과 발동 카드와 같은 자리에 뜨는 배너는 아직 떠 있는 발동 카드를 대신한다
  useFx.setState({ banner: { ...banner, id } as Banner, ...(atSide(banner) ? { activation: null } : {}) });
  later(ms, () => {
    if (useFx.getState().banner?.id === id) useFx.setState({ banner: null });
  });
}

export function showRibbon(ribbon: Omit<Ribbon, "id">, ms: number) {
  const id = fxId();
  useFx.setState({ ribbon: { ...ribbon, id } });
  later(ms, () => {
    if (useFx.getState().ribbon?.id === id) useFx.setState({ ribbon: null });
  });
}

export function showActivation(activation: Omit<Activation, "id">, ms: number) {
  const id = fxId();
  useFx.setState((state) => ({ activation: { ...activation, id }, ribbon: null, ...(atSide(state.banner) ? { banner: null } : {}) }));
  later(ms, () => {
    if (useFx.getState().activation?.id === id) useFx.setState({ activation: null });
  });
}

export function showCutIn(cutin: Omit<CutIn, "id">, ms: number) {
  const id = fxId();
  useFx.setState({ cutin: { ...cutin, id } });
  later(ms, () => {
    if (useFx.getState().cutin?.id === id) useFx.setState({ cutin: null });
  });
}

/**
 * 콤보 미터: 히트·카운터로 콤보 타임을 연 공격 기술이 1콤보이므로 그 기술이 있으면 1부터 센다.
 * 효과로 연 특수 콤보는 시작 카드가 콤보 기술이 아니므로 0부터 센다. 콤보 기술마다 +1·데미지 누적.
 */
export function comboStart(side: Side, mine: boolean, starter?: VisibleCard, starterIsCombo = false, starterDamage = 0) {
  const base = starter && starterIsCombo ? 1 : 0;
  const damage = base ? Math.max(0, starterDamage) : 0;
  useFx.setState({ combo: { id: fxId(), side, mine, count: base, base, damage, cards: starter ? [starter] : [] } });
}

/** 콤보 기술 하나를 더 센다. 데미지는 실제로 깎인 체력으로 comboDamage가 더한다. */
export function comboHit(side: Side, mine: boolean, card?: VisibleCard) {
  useFx.setState((state) => {
    const current = state.combo && state.combo.side === side ? state.combo : { id: fxId(), side, mine, count: 0, base: 0, damage: 0, cards: [] };
    const cards = card && !current.cards.some((item) => item.instance_id === card.instance_id) ? [...current.cards, card] : current.cards;
    return { combo: { ...current, count: current.count + 1, cards, current: card?.instance_id } };
  });
}

/**
 * 지금 처리 중인 콤보 기술의 수치가 바뀌면 종료 띠에 보일 카드도 바꾼다.
 * "콤보 시, 이 기술의 데미지+300"(에어 슬래시 킥)은 콤보에 쓴 뒤에 적용된다.
 */
export function comboCardChanged(find: (instanceId: string) => VisibleCard | undefined) {
  useFx.setState((state) => {
    const combo = state.combo;
    const card = combo?.current ? find(combo.current) : undefined;
    if (!combo || !card) return {};
    return { combo: { ...combo, cards: combo.cards.map((item) => (item.instance_id === card.instance_id ? card : item)) } };
  });
}

/** 콤보 중 상대 체력이 깎이면(기술 데미지든 효과 피해든) 합계에 더한다. */
export function comboDamage(victim: Side, amount: number) {
  if (amount <= 0) return;
  useFx.setState((state) => (state.combo && state.combo.side !== victim ? { combo: { ...state.combo, damage: state.combo.damage + amount } } : {}));
}

/** 콤보 미터를 내리고, 이어진 콤보였으면 그 기록을 돌려준다(종료 띠를 띄우는 데 쓴다). */
export function comboEnd(): ComboMeter | null {
  const combo = useFx.getState().combo;
  useFx.setState({ combo: null });
  return combo && combo.count > combo.base ? combo : null;
}

export function addFloat(float: Omit<Float, "id">, ms = 1400) {
  const id = fxId();
  useFx.setState((state) => ({ floats: [...state.floats, { ...float, id }] }));
  later(ms, () => useFx.setState((state) => ({ floats: state.floats.filter((item) => item.id !== id) })));
}

export function shake(side: Side) {
  useFx.setState((state) => ({ shake: { ...state.shake, [side]: fxId() } }));
}

/** 초기화(첫 접속, 시점 전환 등) 때 남은 연출을 모두 지운다. */
let revealDone: (() => void) | null = null;

/**
 * 공개 창을 띄우고, 확인을 누르거나 ms가 지나 창이 닫히면 끝나는 약속을 돌려준다.
 * 재생기는 이 약속을 기다렸다가 다음 이벤트로 넘어간다.
 */
export function showReveal(groups: Reveal["groups"], ms: number): Promise<void> {
  closeReveal();
  const id = fxId();
  useFx.setState({ reveal: { id, groups }, activation: null });
  const done = new Promise<void>((resolve) => {
    revealDone = resolve;
  });
  later(ms, () => {
    if (useFx.getState().reveal?.id === id) closeReveal();
  });
  return done;
}

/** 공개 창을 닫는다(확인 버튼, 시간 초과, 재생 초기화). */
export function closeReveal() {
  const done = revealDone;
  revealDone = null;
  if (useFx.getState().reveal) useFx.setState({ reveal: null });
  done?.();
}

export function clearFx() {
  timers.forEach(clearTimeout);
  timers.clear();
  closeReveal();
  clearClash();
  clearBoardFx();
  useFx.setState({ banner: null, floats: [], ribbon: null, activation: null, cutin: null, combo: null, statHold: {} });
  if (typeof document !== "undefined") document.querySelectorAll(".stat-fly").forEach((element) => element.remove());
}
