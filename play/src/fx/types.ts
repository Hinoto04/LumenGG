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
 * mid        self와 target 사이 가운데(카드끼리 부딪히는 자리)
 * field      이쪽 필드 전체 / rivalField 상대 필드 전체 / screen 화면 전체
 * fromZone   (이동) 카드가 떠난 영역 / toZone 카드가 들어간 영역
 * battle·hand·lumen·list·break·side·portrait  이쪽 배틀 존 카드·손패·루멘 존·리스트·브레이크 존·사이드 덱·초상의 FP 숫자(rival이 붙으면 상대 것). 카드 한 장 크기로 가운데에.
 *   battle은 콤보로 여러 장이 놓여 있으면 효과를 낸 카드, 그 카드가 없으면 방금 콤보로 쓴 카드.
 *            효과가 무엇을 건드리는지 보여 줄 때 쓴다(상대 패를 고른다, 루멘 존에 놓는다 등)
 */
export type FxAnchor =
  | "self" | "target" | "mid" | "field" | "rivalField" | "screen" | "fromZone" | "toZone"
  | "battle" | "hand" | "lumen" | "list" | "break" | "side" | "portrait"
  | "rivalBattle" | "rivalHand" | "rivalLumen" | "rivalList" | "rivalBreak" | "rivalSide" | "rivalPortrait";

/**
 * 이 효과가 카드를 옮기는 길. 앵커는 카드를 쓴 쪽 기준이고, self는 효과를 낸 카드 자신이다.
 * 예: 리스트에서 가져온다 { from: "list", to: "hand" }, 이 기술을 브레이크한다 { from: "self", to: "break" }
 */
export interface MoveTag {
  from?: FxAnchor;
  to?: FxAnchor;
}

interface StepBase {
  /**
   * (effects·ability) 효과가 발동할 때가 아니라, 그 효과로 카드가 이 길로 실제로 옮겨질 때마다 낸다.
   * 0 = 카드가 떠나는 때. 자리는 fromZone(떠난 자리)·toZone(도착한 자리)으로 적는다(fx/moveSteps.ts)
   */
  move?: MoveTag;
  /**
   * (effects·ability) 이 효과로 그 카운터(passive_state 키)가 실제로 줄어들 때, 사라지는 하나하나의 자리마다 낸다.
   * 그 자리는 fromZone으로 적는다. 사라지는 모습 자체는 묶음의 counters가 맡는다
   */
  spent?: string;
  /**
   * (effects·ability) 이 효과로 데미지가 실제로 들어갈 때마다 낸다. rival은 상대가, self는 효과를 쓴 쪽이 받을 때(체력 지불 포함).
   * 0 = 데미지 숫자가 나오는 순간. 날아가는 그림은 그때 닿게 먼저 쏘고, 숫자도 그만큼 기다린다
   */
  dealt?: "rival" | "self";
  /** 맞는 순간(판정) 또는 켜지는 순간(상태)에서 얼마나 뒤에(ms, ×1). 음수면 먼저. 날아가는 연출은 엔진이 날아가는 시간만큼 알아서 먼저 쏜다 */
  t?: number;
  /** 색상각(도). 주면 프리셋·그림 색 대신 이 색으로 물든다 */
  hue?: number;
  /** 이 단계가 끝날 때까지 다음 이벤트를 기다리게 할 시간(ms, ×1). 체력·FP·콤보 이벤트에서만 쓴다 */
  hold?: number;
  /** 이 조건이 모두 맞을 때만 그린다(fx/conditions.ts) */
  if?: FxCond;
}

/** [최소, 최대]. 한쪽을 null로 두면 그쪽은 열려 있다 */
export type Between = [number | null, number | null];

/**
 * 단계를 그릴 조건. 적은 것이 모두 맞아야 한다. self = 이 카드를 낸 쪽, rival = 그 상대.
 * 상태 키는 passive_state 키(켜고 꺼지는 상태는 켜져 있을 때, 개수 상태는 있을 때 맞다).
 * 카드는 코드(대문자, 정확히) 또는 이름 일부로 찾는다.
 */
export interface FxCond {
  /** 이쪽에 이 상태가 모두 켜져 있다 / 하나도 없다 */
  selfState?: string[];
  selfNoState?: string[];
  /** 상대에게 이 상태가 모두 켜져 있다 / 하나도 없다 */
  rivalState?: string[];
  rivalNoState?: string[];
  /** 상대 배틀 카드가 이 중 하나다(코드 또는 이름 일부) / 이 중 하나도 아니다 */
  rivalCard?: string[];
  rivalNotCard?: string[];
  /** 상대 배틀 카드 분류(공격·수비 등, 카드의 type 원문) / 판정 위치(상·중·하 등, pos에 들어 있으면) */
  rivalType?: string[];
  rivalPos?: string[];
  /** 이 카드의 판정 위치 */
  selfPos?: string[];
  /** 이쪽 판정 결과가 이 중 하나다(판정 연출에서만: hit, counter, guard, guarded, dodge, clash ...) */
  result?: string[];
  /** 체력·FP 범위 */
  selfHp?: Between;
  rivalHp?: Between;
  selfFp?: Between;
  rivalFp?: Between;
  /** 같은 카드의 연타 순번(0부터) 범위 */
  hitIndex?: Between;
  /** 이쪽이 화면 아래(내 쪽)일 때 me, 위(상대 쪽)일 때 opp */
  viewer?: "me" | "opp";
  /** 0~1 확률로만 */
  chance?: number;
  /** true: 이 공격·데미지로 상대 체력이 0 이하가 될 때만(마무리) / false: 마무리가 아닐 때만 */
  lethal?: boolean;
  /** 이번에 준 데미지 범위(판정은 뒤따르는 데미지 합, 데미지·FP는 그 한 번) */
  damage?: Between;
  /** 이 중 하나라도 맞으면(또는) */
  any?: FxCond[];
  /** 이 조건이 맞지 않을 때(아니면) */
  not?: FxCond;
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

/**
 * 화면 전체 연출.
 * dim 어둡게 / flash 밝게 번쩍 / blink 점멸(count번) / tint 색 물들이기 / vignette 가장자리 어둡게
 * spotlight at 자리만 밝게 남기고 어둡게 / bars 영화 같은 위아래 띠 / shake 화면 흔들림 / zoom at 쪽으로 당겨 보기
 * gray 흑백 / blur 흐리게 / invert 색 반전
 * 시간: in(나타나는 시간) → ms(유지) → out(사라지는 시간). strength 0~1 세기
 */
export type ScreenEffect = "dim" | "flash" | "blink" | "tint" | "vignette" | "spotlight" | "bars" | "shake" | "zoom" | "gray" | "blur" | "invert";

export interface ScreenStep extends StepBase {
  do: "screen";
  effect: ScreenEffect;
  in?: number;
  ms?: number;
  out?: number;
  strength?: number;
  /** spotlight·zoom 중심(기본 target) */
  at?: FxAnchor;
  /** spotlight 밝은 구멍 크기(자리 크기 배율, 기본 1.2) */
  radius?: number;
  /** blink 횟수와 한 번 주기(ms). 빛 과민 반응을 막으려고 밝은 점멸은 초당 3번을 넘지 않게 늦춘다 */
  count?: number;
  gap?: number;
  /** blink를 어둡게 깜박인다 */
  dark?: boolean;
}

/**
 * 카드 하나(self·target)에 거는 움직임.
 * shake 흔들림 / flash 하얗게 번쩍 / glow 빛 테두리 / pulse 콩닥 커졌다 작아짐 / float 위로 떠올랐다 내려옴
 * dark 어두워짐 / spin 한 바퀴 / squash 눌렸다 튐
 */
export type CardEffect = "shake" | "flash" | "glow" | "pulse" | "float" | "dark" | "spin" | "squash";

export interface CardStep extends StepBase {
  do: "card";
  at: "self" | "target";
  effect: CardEffect;
  ms?: number;
  strength?: number;
}

/** 맞는 순간 모든 그림·파티클이 ms 동안 멈췄다 간다(타격감). 예약된 다음 단계는 늦추지 않는다 */
export interface HitstopStep extends StepBase {
  do: "hitstop";
  ms?: number;
}

/** ms 동안 그림·파티클을 rate 배속으로 느리게 하고 out ms 동안 원래 속도로 돌아온다 */
export interface SlowmoStep extends StepBase {
  do: "slowmo";
  rate?: number;
  ms?: number;
  out?: number;
}

/** 화면 언어별 글자. 문자열 하나면 모든 언어에 쓴다 */
export type FxText = string | { ko?: string; en?: string; ja?: string };

/** 큰 글자가 자리 위에 나타난다. style: pop 튀어나옴, slam 내리꽂힘, slide 미끄러져 지나감, rise 떠오름, shake 떨림, type 한 글자씩 */
export interface TextStep extends StepBase {
  do: "text";
  text: FxText;
  at?: FxAnchor;
  style?: "pop" | "slam" | "slide" | "rise" | "shake" | "type";
  /** vmin(기본 9) */
  size?: number;
  ms?: number;
  dy?: number;
  angle?: number;
  glow?: boolean;
}

/**
 * 화면을 가로지르는 띠 컷인. 띠 위에 그림(picture: effects 그림 이름, "@character"면 그쪽 캐릭터 그림)이나 이 카드,
 * 제목(title, 비우면 카드 이름)과 부제(sub)가 들어온다. word는 띠 바탕에 흐르는 글자
 */
export interface CutinStep extends StepBase {
  do: "cutin";
  title?: FxText;
  sub?: FxText;
  word?: string;
  picture?: string;
  ms?: number;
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

/**
 * 빛 그림: 흑백 그림(effects/fx_<name>.webp, scripts/draw_effects.py)에 색을 입혀 그린다(anim/art.ts).
 * 크기·거리는 모두 기준 자리의 높이 배율이다. aim이면(기본) 그림의 위쪽이 상대를 향하게 돌리고, x·y·drift도 그 방향을 따른다
 * (y가 음수면 상대 쪽). 색을 적지 않으면 그 카드를 쓴 캐릭터의 테마 색이다.
 */
export interface ArtStep extends StepBase {
  do: "art";
  name: string;
  at: FxAnchor;
  /** 주면 at에서 여기까지 ms 동안 날아간다(맞는 순간에 닿게 먼저 쏜다). aim: false면 그림을 돌리지 않는다. beam이면 두 자리를 잇는 길이로 늘인다 */
  to?: FxAnchor;
  beam?: boolean;
  /** 높이(기준 자리 높이 배율, 기본 1.8) */
  size?: number;
  /** 가로만 더 늘이는 배율 */
  stretch?: number;
  angle?: number;
  aim?: boolean;
  x?: number;
  y?: number;
  drift?: [number, number];
  ease?: "out" | "in" | "linear";
  /** 크기 배율 [처음, 끝] */
  grow?: [number, number];
  /** 사는 동안 도는 각도 */
  spin?: number;
  ms?: number;
  wipe?: "none" | "right" | "left" | "up" | "down" | "out" | "turn";
  /** 나타나는 데 쓰는 비율 / 흩어지기 시작하는 비율(0~1) */
  reveal?: number;
  fade?: number;
  /** 지나간 자리부터 지워진다(베기) */
  trail?: boolean;
  /** hue 대신 색을 그대로. core는 밝은 속 색(기본 흰색) */
  color?: [number, number, number];
  core?: [number, number, number];
  /** 0 빛(기본) ~ 1 물감(어두운 색을 쓸 때) */
  solid?: number;
  alpha?: number;
  flip?: boolean;
  /** 여러 장: 개수, 간격(ms), 부채꼴 각도(전체), 자리 흩어짐 */
  n?: number;
  gap?: number;
  fan?: number;
  scatter?: [number, number];
}

export type FxStep =
  | ArtStep
  | ClipStep
  | ScreenStep
  | CardStep
  | HitstopStep
  | SlowmoStep
  | TextStep
  | CutinStep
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
  /** 이 카드의 효과가 발동해 카드가 크게 떠 있을 때. self = 떠 있는 카드. only: 효과 id 끝(n1, n2…)이 이것일 때만 */
  ability?: { only?: string[]; steps: FxStep[] };
  /**
   * 효과마다 다른 연출. 키는 효과 id에서 카드 코드를 뺀 나머지("n1", "guard-catch"). ability보다 먼저 본다.
   * self = 떠 있는 카드, target = 상대 배틀 카드. 카드가 다 뜬 때가 0이고, 다음 이벤트는 약 1100ms 뒤에 온다
   */
  effects?: Record<string, FxStep[]>;
  /** 이 카드의 효과로 자신의 체력이 올랐을 때 / FP를 얻었을 때 / 자신이 데미지를 받았을 때. self = 이 카드, target = 자신의 몸(손패 쪽) */
  healed?: { steps: FxStep[] };
  fpGained?: { steps: FxStep[] };
  backlash?: { steps: FxStep[] };
  /** 카드 맞히기(요한)의 결과가 나왔을 때. self = 이 카드, target = 상대 손패 쪽 */
  guessed?: { right?: FxStep[]; wrong?: FxStep[] };
}

/** 카드의 모든 단계(검사·미리 받기용) */
export function cardSteps(fx: CardFx): FxStep[] {
  const hooks = [fx.judged, fx.hit, fx.fpLoss, fx.moved, fx.combo, fx.comboOpen, fx.ability, fx.healed, fx.fpGained, fx.backlash];
  return [...hooks.flatMap((hook) => hook?.steps ?? []), ...Object.values(fx.effects ?? {}).flat(), ...(fx.guessed?.right ?? []), ...(fx.guessed?.wrong ?? [])];
}

/**
 * 캐릭터 공통 연출: 전용 연출(cards)이 없는 카드에 쓴다. 전용이 없는 순간만 채우므로 겹치지 않는다.
 * 어느 것을 쓸지는 카드 분류·신체 판정(손·발)·판정 결과로 정한다(anim/charFx.ts).
 */
export interface BaseFx {
  /** 공격이 들어갔다(판정·콤보·캐치). hand·foot은 손·발 기술일 때 attack 대신 */
  attack?: FxStep[];
  hand?: FxStep[];
  foot?: FxStep[];
  /** 데미지 700 이상인 공격이면 위에 더한다 */
  heavy?: FxStep[];
  /** 내 공격이 막히거나 빗나가거나 상쇄됐다(target = 상대 카드) */
  deflected?: FxStep[];
  /** 막아 냈다 / 피했다(self = 이 카드) */
  guard?: FxStep[];
  dodge?: FxStep[];
  /** 효과가 상대에게 데미지를 줬다 */
  extra?: FxStep[];
  /** 효과가 발동해 카드가 크게 떠 있다(self = 떠 있는 카드) */
  ability?: FxStep[];
  /** 특수 기술이 루멘 존에 놓였다(self = 그 카드) */
  place?: FxStep[];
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
  /** 캐릭터 테마 색. 빛 그림(art)에 색을 적지 않으면 이 색이다. 공용 카드도 쓰는 캐릭터의 색을 입는다 */
  theme?: { hue: number; color?: [number, number, number] };
  /** 전용 연출이 없는 카드의 공통 연출 */
  base?: BaseFx;
  /** 이 묶음에서만 쓰는 파티클 프리셋. 공통 프리셋과 이름이 겹치면 무시된다 */
  presets?: Record<string, Spec[]>;
  /** 카드 코드(대문자) → 연출 */
  cards?: Record<string, CardFx>;
  /** 이름·카운터로 고르는 이동 연출 */
  moves?: MoveRule[];
  /** 이 캐릭터가 카드를 세트할 때 */
  attached?: AttachFx;
  /** 카운터·토큰(passive_state 키)이 줄어들 때, 배경이나 개수 표시에서 사라지는 하나하나의 자리(fromZone)에 내는 연출 */
  counters?: Record<string, FxStep[]>;
  /** passive_state 키 → 연출 */
  states?: Record<string, StateFx>;
}

/** 묶음 정의를 형식 검사만 하고 그대로 돌려준다 */
export const definePack = (pack: FxPack): FxPack => pack;
