import type { Spec } from "../anim/particles";

/**
 * 캐릭터 연출 묶음(fx/packs/<캐릭터>.ts)의 형식. 설계: docs/PLAY_FX_PACKS.md
 *
 * 묶음은 함수 없이 JSON으로 옮길 수 있는 데이터만 담는다(나중에 DB·관리자 화면으로 옮길 수 있게).
 * 그리는 방법(파티클 엔진, 자리 찾기, 배속)은 엔진(anim/particles.ts, fx/recipe.ts)이 맡는다.
 */

/** 고정값 또는 [최소, 최대] 사이 무작위 */
export type Range = number | [number, number];

/**
 * 연출의 기준 자리.
 * self       이 카드(판정이면 낸 카드, 상태면 그쪽 배틀 카드). 못 찾으면 그쪽 배틀 존
 * target     상대 카드(판정의 상대 카드, 상태면 상대 배틀 카드). 못 찾으면 상대 배틀 존
 * field      이쪽 필드 전체 / rivalField 상대 필드 전체 / screen 화면 전체
 */
export type FxAnchor = "self" | "target" | "field" | "rivalField" | "screen";

interface StepBase {
  /** 맞는 순간(판정) 또는 켜지는 순간(상태)에서 얼마나 뒤에(ms, ×1). 음수면 먼저. 날아가는 연출은 엔진이 날아가는 시간만큼 알아서 먼저 쏜다 */
  t?: number;
  /** 색상각(도). 주면 프리셋 색 대신 이 색으로 물든다 */
  hue?: number;
}

/** 한 자리에서 프리셋을 터뜨린다. scale은 기준 카드 크기에 곱한다 */
export interface BurstStep extends StepBase {
  do: "burst";
  at: FxAnchor;
  preset: string;
  scale?: number;
  amount?: number;
}

/**
 * 꼬리를 끌며 날아가 닿으면 터진다. from이 "sky"면 to 위쪽 화면 밖에서 떨어진다(skew: 화면 너비 배율만큼 옆에서).
 * count가 2 이상이면 gap 간격으로 연달아 쏘고, 마지막 하나만 to 가운데에 크게(lastScale) 닿는다.
 * 나머지는 to 둘레 scatter(카드 너비·높이 배율) 안 아무 곳에 떨어진다.
 */
export interface MissileStep extends StepBase {
  do: "missile";
  from: FxAnchor | "sky";
  to: FxAnchor;
  count?: number;
  gap?: number;
  scatter?: [number, number];
  skew?: Range;
  ms?: number;
  arc?: Range;
  lift?: number;
  scale?: Range;
  lastScale?: number;
  head?: number;
  trail?: string;
  impact?: string | null;
}

/** 번개가 내리꽂힌다. from이 "sky"면 to 위쪽(카드 높이의 rise배)에서 */
export interface BoltStep extends StepBase {
  do: "bolt";
  from: FxAnchor | "sky";
  to: FxAnchor;
  rise?: number;
  ms?: number;
  scale?: number;
  branches?: number;
}

export type FxStep = BurstStep | MissileStep | BoltStep;

/** 카드 한 장의 연출. 배틀 판정 때 낸다 */
export interface CardFx {
  /** 사람이 읽는 이름(미리보기 버튼에도 쓴다) */
  name: string;
  /** 같은 카드의 다른 코드(재판) */
  aliases?: string[];
  /** landed: 내 결과가 히트·카운터일 때만. any: 판정마다 */
  on: "landed" | "any";
  /** 카드끼리 부딪히는 돌진 대신 이 연출로 맞힌다 */
  replaceClash?: boolean;
  steps: FxStep[];
}

/** 패시브 상태 하나의 연출. 켜지는 순간 한 번(onset). 켜져 있는 동안의 연출은 아직 components/StateAuras.tsx */
export interface StateFx {
  name: string;
  onset?: FxStep[];
}

export interface FxPack {
  /** 서버가 주는 캐릭터 이름(fx/loader.ts의 PACK_OF와 같아야 한다) */
  character: string;
  /** 캐릭터 테마. 2단계에서 전용 연출이 없는 카드의 기본 연출 색으로 쓴다 */
  theme?: { hue: number };
  /** 이 묶음에서만 쓰는 파티클 프리셋. 공통 프리셋과 이름이 겹치면 무시된다 */
  presets?: Record<string, Spec[]>;
  /** 카드 코드(대문자) → 연출 */
  cards: Record<string, CardFx>;
  /** passive_state 키 → 연출 */
  states?: Record<string, StateFx>;
}

/** 묶음 정의를 형식 검사만 하고 그대로 돌려준다 */
export const definePack = (pack: FxPack): FxPack => pack;
