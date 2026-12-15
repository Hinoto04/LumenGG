import type { Spec } from "../anim/particles";

/**
 * 캐릭터 연출 묶음(fx/packs/<캐릭터>.ts)의 형식. 설계: docs/PLAY_FX_PACKS.md
 *
 * 묶음은 함수 없이 JSON으로 옮길 수 있는 데이터만 담는다(나중에 DB·관리자 화면으로 옮길 수 있게).
 * 그리는 방법(파티클 엔진, 그림 연출, 자리 찾기, 배속)은 엔진(anim/particles.ts, anim/boardFx.ts, fx/recipe.ts)이 맡는다.
 */

/** 고정값 또는 [최소, 최대] 사이 무작위 */
export type Range = number | [number, number];

/**
 * 연출의 기준 자리. 무엇이 self·target인지는 이벤트마다 다르다(아래 CardFx 참고).
 * self       이 카드. 못 찾으면 그쪽 배틀 존
 * target     상대 카드. 못 찾으면 상대 배틀 존
 * field      이쪽 필드 전체 / rivalField 상대 필드 전체 / screen 화면 전체
 * fromZone   (이동) 카드가 떠난 영역 / toZone 카드가 들어간 영역
 */
export type FxAnchor = "self" | "target" | "field" | "rivalField" | "screen" | "fromZone" | "toZone";

interface StepBase {
  /** 맞는 순간(판정) 또는 켜지는 순간(상태)에서 얼마나 뒤에(ms, ×1). 음수면 먼저. 날아가는 연출은 엔진이 날아가는 시간만큼 알아서 먼저 쏜다 */
  t?: number;
  /** 색상각(도). 주면 프리셋·그림 색 대신 이 색으로 물든다 */
  hue?: number;
  /** 이 단계가 끝날 때까지 다음 이벤트를 기다리게 할 시간(ms, ×1). 체력·FP·콤보 이벤트에서만 쓴다 */
  hold?: number;
}

/** 한 자리에서 파티클 프리셋을 터뜨린다. scale은 기준 카드 크기에 곱한다. dy는 기준 높이 배율만큼 아래로 */
export interface BurstStep extends StepBase {
  do: "burst";
  at: FxAnchor;
  preset: string;
  scale?: number;
  amount?: number;
  dy?: number;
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

/** 기준 자리를 가로지르는 선을 따라 뿌린다. y: 높이 배율(0 위, 1 아래), reach: 양옆으로 더 뻗는 너비 배율, tilt: 오른쪽 끝을 높이 배율만큼 올린다, sweep: 그어지는 시간(ms) */
export interface AlongStep extends StepBase {
  do: "along";
  at: FxAnchor;
  preset: string;
  y?: number;
  reach?: number;
  tilt?: number;
  density?: number;
  sweep?: number;
  scale?: number;
}

/** 그림(play/public/effects/<name>.webp)이 카드 위에서 터지듯 커졌다 사라진다. 그림 없이 파티클만 쓰는 이름도 있다(boardFx PARTICLE_ONLY) */
export interface SpriteStep extends StepBase {
  do: "sprite";
  name: string;
  at: FxAnchor;
  scale?: number;
  ms?: number;
  spin?: boolean;
  shake?: boolean;
  /** 함께 터뜨릴 파티클 프리셋(기본은 그림마다 정해진 것) */
  particles?: string;
}

/** 도장처럼 찍힌다. ratio: 기준 크기 배율 */
export interface StampStep extends StepBase {
  do: "stamp";
  name: string;
  at: FxAnchor;
  ratio?: number;
  className?: string;
}

/** 화면을 가로지르는 그림(베기 등) */
export interface StrokeStep extends StepBase {
  do: "stroke";
  name: string;
  ms?: number;
  angle?: number;
  height?: number;
  sweep?: boolean;
}

/** 화면을 쓸고 지나가는 눈보라 */
export interface SnowstormStep extends StepBase {
  do: "snowstorm";
  ms?: number;
}

/** self 카드에서 target 카드로 그림이 날아가 꽂힌다(연타면 조금씩 비껴). 걸리는 시간만큼 다음 이벤트를 기다린다 */
export interface ProjectileStep extends StepBase {
  do: "projectile";
  name: string;
  spin?: boolean;
  glow?: boolean;
  sparkHue?: number;
}

/** 그림이 from에서 to로 기어간다 */
export interface CrawlStep extends StepBase {
  do: "crawl";
  name: string;
  from: FxAnchor;
  to: FxAnchor;
}

/** target 카드를 발톱으로 긁는다(x: X자, up: 아래에서 위로) */
export interface ClawStep extends StepBase {
  do: "claw";
  pattern: "x" | "up";
}

/** 키프레임 사이를 잇는 움직임 */
export type ClipEase = "linear" | "in" | "out" | "inOut" | "backOut" | "backIn" | "elastic" | "hold";

/**
 * 클립 키프레임 하나. 값을 빼면 앞 키의 값을 이어 쓴다(첫 키는 x·y 0, travel 0, scale 1, rotate 0, opacity 1).
 * x·y: 기준 자리 가운데에서 기준 너비·높이 배율만큼 옮긴다. travel: at(0)에서 to(1)까지 얼마나 갔나.
 */
export interface ClipKey {
  /** 클립 시작에서 몇 ms(×1) */
  at: number;
  x?: number;
  y?: number;
  travel?: number;
  scale?: number;
  /** 도 */
  rotate?: number;
  opacity?: number;
  /** 이 키에서 다음 키로 가는 움직임(기본 inOut) */
  ease?: ClipEase;
}

/**
 * 그림 하나를 키프레임으로 움직인다(연출 편집기에서 만든다). 크기는 기준 자리 높이 × size가 1배다.
 * to를 주면 travel 값으로 at → to 사이를 날아간다. glow: 검은 바탕 그림(screen 합성)
 */
export interface ClipStep extends StepBase {
  do: "clip";
  name: string;
  at: FxAnchor;
  to?: FxAnchor;
  size?: number;
  /** 그림 가로세로 비(너비/높이, 기본 1) */
  aspect?: number;
  glow?: boolean;
  flip?: boolean;
  keys: ClipKey[];
  /** 클립 시작에서 at ms에 파티클을 터뜨린다(그 순간 그림 자리에서) */
  bursts?: { at: number; preset: string; scale?: number; hue?: number }[];
}

export type FxStep =
  | ClipStep
  | BurstStep
  | MissileStep
  | BoltStep
  | AlongStep
  | SpriteStep
  | StampStep
  | StrokeStep
  | SnowstormStep
  | ProjectileStep
  | CrawlStep
  | ClawStep;

/**
 * 카드 한 장의 연출. 이벤트마다 self·target이 다르다.
 * judged     배틀 판정. self = 이 카드, target = 상대 배틀 카드. 맞는 순간 기준
 * hit        이 카드가 준 데미지 한 번마다(연타면 여러 번). self = 이 카드, target = 맞은 쪽 배틀 카드
 * fpLoss     이 카드로 상대가 FP를 잃을 때. self = 이 카드, target = 잃은 쪽 배틀 카드
 * moved      이 카드가 옮겨질 때. self = 이 카드, fromZone·toZone = 떠난·들어간 영역
 * combo      콤보로 쓸 때 / comboOpen 이 카드로 콤보를 열 때. self = 이 카드, target = 상대 배틀 카드
 */
export interface CardFx {
  /** 사람이 읽는 이름(미리보기 버튼에도 쓴다) */
  name: string;
  /** 같은 카드의 다른 코드(재판) */
  aliases?: string[];
  judged?: {
    /** landed: 내 결과가 히트·카운터일 때만. any: 판정마다 */
    when: "landed" | "any";
    /** 카드끼리 부딪히는 돌진 대신 이 연출로 맞힌다 */
    replaceClash?: boolean;
    steps: FxStep[];
  };
  hit?: {
    /** 첫 타격(기술 자체의 데미지)은 빼고 그 뒤 타격만 */
    skipFirst?: boolean;
    steps: FxStep[];
  };
  fpLoss?: { steps: FxStep[] };
  moved?: MoveMatch & { steps: FxStep[] };
  combo?: { steps: FxStep[] };
  comboOpen?: { steps: FxStep[] };
}

/** 카드 이동 조건 */
export interface MoveMatch {
  /** 떠난 영역 / 들어간 영역(없으면 아무 곳) */
  from?: string;
  to?: string;
  /** 들어간 영역이 이것이 아니어야 한다 */
  notTo?: string;
  /** 다른 플레이어 쪽으로 옮겨질 때만 */
  crossSide?: boolean;
  /** 카드가 날아가 도착한 뒤에 낸다(기본은 바로) */
  afterLanding?: boolean;
}

/** 이름·카운터로 고르는 카드 이동 연출(여러 카드에 걸치는 것: 핀프 파츠, 이제벨 거미) */
export interface MoveRule extends MoveMatch {
  name: string;
  /** 카드 이름이 이 정규식(대소문자 무시)에 맞을 때 */
  namePattern?: string;
  /** 이 카운터 토큰이 옮겨질 때 */
  counterKey?: string;
  /** 연달아 많이 옮겨지면 after번째부터는 every개 중 하나만 그린다 */
  throttle?: { after: number; every: number };
  steps: FxStep[];
}

/** 패시브 상태가 켜져 있는 동안 계속 뿜는 파티클 */
export interface AuraEmitter {
  preset: string;
  /** 초당 개수(자리마다) */
  rate: number;
  /**
   * edge   배틀 카드 둘레
   * lower  배틀 카드 아래 변과 양옆 아래쪽
   * inside 배틀 카드 안(band: 높이 범위)
   * field  필드 안(band: 높이 범위, 0 위 ~ 1 아래)
   */
  where: "edge" | "lower" | "inside" | "field";
  band?: [number, number];
}

/** 패시브 상태 하나의 연출 */
export interface StateFx {
  name: string;
  /** 켜지는 순간 한 번. self = 그쪽 배틀 카드 */
  onset?: FxStep[];
  /** 켜져 있는 동안 */
  aura?: AuraEmitter[];
  /** 켜져 있는 동안 가끔 배틀 카드 둘레에서 튀는 작은 번개 */
  arcs?: { every: number; ms?: number; scale?: number; hues?: number[] };
}

/** 카드를 세트(card_attached)할 때. self = 세트된 카드(호스트) */
export interface AttachFx {
  name: string;
  /** 세트할 때마다 차례로 바꿔 쓰는 색상각. null이면 색을 입히지 않고 monoParticles 프리셋을 쓴다 */
  cycle?: (number | null)[];
  monoParticles?: string;
  steps: FxStep[];
}

export interface FxPack {
  /** 서버가 주는 캐릭터 이름(fx/loader.ts의 PACK_OF와 같아야 한다) */
  character: string;
  /** 캐릭터 테마. 2단계에서 전용 연출이 없는 카드의 기본 연출 색으로 쓴다 */
  theme?: { hue: number };
  /** 이 묶음에서만 쓰는 파티클 프리셋. 공통 프리셋과 이름이 겹치면 무시된다 */
  presets?: Record<string, Spec[]>;
  /** 카드 코드(대문자) → 연출 */
  cards?: Record<string, CardFx>;
  /** 이름·카운터로 고르는 이동 연출 */
  moves?: MoveRule[];
  /** 이 캐릭터가 카드를 세트할 때 */
  attached?: AttachFx;
  /** passive_state 키 → 연출 */
  states?: Record<string, StateFx>;
}

/** 묶음 정의를 형식 검사만 하고 그대로 돌려준다 */
export const definePack = (pack: FxPack): FxPack => pack;
