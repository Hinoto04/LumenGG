import { tinted, type Rgb } from "./art";
import { effectUrl } from "./boardFx";
import { packCardFx } from "../fx/loader";
import { isRefinedFx, styledArtUrl } from "../fx/style";

/**
 * 신규 연출 스타일(refined) 전용 타격 안무 프로토타입.
 * 카드 자체를 무기처럼 움직이고, 필요하면 동기화된 소품(예: 프라이팬)을 카드의 회전축·궤적에 맞춰 함께 휘두른다.
 * 모든 타이밍은 기존 playStrike(impact = total * 0.3)에 맞춰 데미지 숫자·파티클·효과 타이밍을 깨지 않는다.
 */

export type StrikeKind = "swing" | "slam" | "upper" | "slash" | "pierce" | "dash" | "cast" | "evadeSwing" | "evadeKick" | "grab";

export interface StrikePropSpec {
  name: string;
  color: Rgb;
  /** 카드 높이 배율 */
  size: number;
  /** 카드 중심 대비 오프셋(카드 높이 비율, [x, y]) */
  offset?: [number, number];
  /** 기본 회전 각도(도) */
  angle?: number;
  /** true면 틴트/스크린 블렌드 없이 투명 RGBA 스프라이트를 그대로 그린다 */
  raw?: boolean;
  /** true면 고속 회전감 스쿼시 애니메이션을 건다 */
  spin?: boolean;
}

export interface StrikeSpec {
  kind: StrikeKind;
  /** 좌우 방향 (+1 / -1) */
  dir?: 1 | -1;
  /** 카드의 회전·이동 키프레임에 그대로 묶여 함께 움직이는 소품 */
  prop?: StrikePropSpec;
}

/** 프로토타입 대상 카드(카드 코드 대문자 → 타격 안무) */
const PROTOTYPE_STRIKES: Record<string, StrikeSpec> = {
  // 프라이 스윙: 옆으로 크게 젖혀 후려치는 스윙 + 동기화 프라이팬
  "UNC-AT-048": {
    kind: "swing",
    dir: 1,
    prop: { name: "pan", color: [216, 226, 238], size: 1.55, offset: [0.32, -0.34], angle: -34 },
  },
  // 프라이 엔드: 머리 위로 크게 치켜들었다가 수직으로 내려찍기 + 동기화 프라이팬 + 세로 스쿼시
  "AWL-AT-053": {
    kind: "slam",
    dir: 1,
    prop: { name: "pan", color: [216, 226, 238], size: 1.65, offset: [0.16, -0.46], angle: -18 },
  },
  // 체이싱 팬(하단 회피): 잔상을 남기며 옆으로 피한 뒤 사선 역스윙 + 동기화 프라이팬
  "CRS-AT-050": {
    kind: "evadeSwing",
    dir: -1,
    prop: { name: "pan", color: [216, 226, 238], size: 1.5, offset: [-0.3, -0.32], angle: 30 },
  },
  // 스로킥(하단 회피): 잔상을 남기며 피한 뒤 대각선 도약 발차기
  "AWL-AT-049": { kind: "evadeKick", dir: 1 },
  // 데인저러스 캐치(니아): 붙잡아 당겼다가 꺾으며 내려찍기
  "CB01-AT-007": { kind: "grab", dir: 1 },
  // 리펜지 어퍼(델피): 낮게 웅크렸다 대각선 위로 걷어올리는 어퍼컷
  "ST3-006": { kind: "upper", dir: 1 },
  // 플래티나 임팩트(델피): 묵직한 내려찍기 충격 + 세로 스쿼시
  "CB01-AT-011": { kind: "slam", dir: 1 },
  // 차징 스매시(루트): 거대한 전격 해머 내려찍기
  "ST2-005": { kind: "slam", dir: 1 },
  // 헬프캐쳐(니아): 베기가 아니라 상대를 붙잡아 꺾는 그랩 모션
  "AWL-AT-016": { kind: "grab", dir: 1 },
  // 니 부스팅(니아): 상대에게 고속 돌진하는 킥
  "AWL-AT-017": { kind: "dash", dir: 1 },
  // 랩 캐츠(니아): 잔상을 남기며 상대에게 돌진하는 킥
  "ST1-001": { kind: "dash", dir: 1 },
  // 스트로킹(니아): 상대에게 돌진하는 킥
  "ST1-004": { kind: "dash", dir: -1 },
  // 레피! 파이어!(니아): 팔 궤적을 타고 상대에게 고속 돌진해 부딪히는 강타
  "ST1-008": { kind: "dash", dir: 1 },
  // 레피! 드릴!(니아): 3D 드릴을 카드 앞부분에 달고 함께 돌진!
  "UNC-AT-012": {
    kind: "pierce",
    dir: 1,
    prop: { name: "refined/cut_nia_drill", color: [255, 255, 255], size: 1.55, offset: [0, -0.68], angle: 0, raw: true, spin: true },
  },
  // ── 비올라 타격 안무 (일러스트 기반 춤·찌르기·회피 킥·그랩) ──
  "ST6-001": { kind: "slash", dir: 1 },        // 쉐도우 컷: 쌍리본 사선 참격
  "ST6-002": { kind: "pierce", dir: 1 },       // 스피어 주테: 창처럼 일직선 찌르기
  "UNC-AT-037": { kind: "evadeKick", dir: 1 }, // 나이트메어 주테: 회피 잔상 후 도약 킥
  "ST6-003": { kind: "evadeKick", dir: -1 },   // 플리에 셰이드: 잔상 스텝 후 사선 킥
  "AWL-AT-044": { kind: "swing", dir: 1 },     // 그랑 크레센도: 초승달 대형 회전 킥
  "CB02-AT-026": { kind: "dash", dir: 1 },     // 템포 드 두: 거울 파편 2연타 돌진 킥
  "CRS-AT-037": { kind: "swing", dir: -1 },    // 디베르티스망: 순백 리본 회전 스윙
  "LMI-AT-033": { kind: "upper", dir: 1 },     // 쏜 알레그로: 솟구치는 어퍼 킥
  "ST6-008": { kind: "slam", dir: 1 },         // 레그 돌: 수직 찍기 하이 킥
  "ST6-006": { kind: "swing", dir: 1 },        // 푸에테 앙 루멘: 스포트라이트 피루엣
  "ST6-007": { kind: "grab", dir: 1 },         // 아리나 바트망: 리본 휘감기 그랩
  "ST6-005": { kind: "grab", dir: -1 },        // 배드 캐쳐: 그림자 손 잡기
  "CB01-AT-021": { kind: "grab", dir: 1 },     // 그랑 파 드 되: 왈츠 포옹 그랩
  "AWL-AT-043": { kind: "slam", dir: 1 },      // 포르티시모: 충격파 강타
  "LMI-AT-032": { kind: "slam", dir: -1 },     // 블랑 아다지오: 무대 충격파 착지
  "UNC-AT-038": { kind: "upper", dir: -1 },    // 퀵 악센트: 날카로운 악센트 펄스
};

const SLASH_ART_NAMES = new Set(["arc", "cut", "scythe", "dagger", "claws", "sword"]);
const PIERCE_ART_NAMES = new Set(["thrust", "spear", "trident"]);
const CAST_ART_NAMES = new Set(["beam", "arrow"]);
const SLAM_ART_NAMES = new Set(["crack", "hammer"]);
const GRAB_ART_NAMES = new Set(["fangs", "bite", "chains"]);
const SWING_ART_NAMES = new Set(["swirl", "whirl"]);
const DASH_ART_NAMES = new Set(["sweep", "dust"]);

const SLAM_NAME_RE = /스매시|임팩트|브레이커|해머|슬램|기요틴|폴\s*램|폭격|일격|스톰프|낙화|지옹|크래시|블로우/;
const GRAB_NAME_RE = /캐치|캐쳐|도저|그랩|바이트|팽스|하켄|헌팅\s*헤드/;
const PIERCE_NAME_RE = /스피어|트라이던트|찌르기|피어스|비격/;
const SWING_NAME_RE = /스윙|스피너|롤링|회전|와이드|사이클론/;
const DASH_NAME_RE = /킥|슬라이드|돌진|부스트|스텝|러시|차기|허슬/;
const UPPER_NAME_RE = /어퍼|라이징|어센드|악센트|텐션/;

/** 카드가 프라이팬(프라이 스윙·프라이 엔드·체이싱 팬·다운 가드) 기술인지 판정한다(refined 전용, 맑은 깡! 소리 재생) */
export function isPanCard(code: string | null | undefined): boolean {
  if (!isRefinedFx() || !code) return false;
  const upper = code.toUpperCase();
  return upper === "UNC-AT-048" || upper === "AWL-AT-053" || upper === "CRS-AT-050" || upper === "ST1-012";
}

/** 카드가 베기(검·단검·낫·발톱 등) 기술인지 판정한다(refined 전용, 타격 둔탁음 생략·베기 모션 자동 적용) */
export function isSlashCard(code: string | null | undefined): boolean {
  if (!isRefinedFx() || !code) return false;
  const upper = code.toUpperCase();
  if (upper === "RFS-AT-001") return true;
  if (PROTOTYPE_STRIKES[upper]) return PROTOTYPE_STRIKES[upper].kind === "slash";
  const steps = packCardFx(upper)?.judged?.steps ?? [];
  return steps.some((step) => step.do === "claw" || (step.do === "art" && SLASH_ART_NAMES.has(step.name)));
}

function inferStrikeKind(code: string): StrikeSpec | null {
  const fx = packCardFx(code);
  const steps = fx?.judged?.steps ?? [];
  const name = fx?.name ?? "";

  // 1) 투사체 / 빔: 제자리에서 발사 반동만 준다
  if (steps.some((step) => step.do === "missile" || step.do === "projectile" || (step.do === "art" && CAST_ART_NAMES.has(step.name)))) {
    return { kind: "cast", dir: 1 };
  }
  // 2) 큰 타격: 묵직하게 치켜들었다 내려찍는 슬램
  if (
    steps.some(
      (step) =>
        step.do === "bolt" ||
        (step.do === "burst" && step.preset === "blast") ||
        (step.do === "art" && SLAM_ART_NAMES.has(step.name)),
    ) ||
    SLAM_NAME_RE.test(name)
  ) {
    return { kind: "slam", dir: 1 };
  }
  // 3) 잡기 / 물기: 붙잡아 당긴 뒤 내려찍는 그랩
  if (steps.some((step) => step.do === "art" && GRAB_ART_NAMES.has(step.name)) || GRAB_NAME_RE.test(name)) {
    return { kind: "grab", dir: 1 };
  }
  // 4) 참격: 칼날처럼 기울여 사선으로 베는 슬래시
  if (steps.some((step) => step.do === "claw" || (step.do === "art" && SLASH_ART_NAMES.has(step.name)))) {
    return { kind: "slash", dir: 1 };
  }
  // 5) 찌르기: 일직선으로 날카롭게 꿰뚫는 피어스
  if (steps.some((step) => step.do === "art" && PIERCE_ART_NAMES.has(step.name)) || PIERCE_NAME_RE.test(name)) {
    return { kind: "pierce", dir: 1 };
  }
  // 6) 회전 / 휩쓸기: 크게 젖혀 후려치는 스윙
  if (steps.some((step) => step.do === "art" && SWING_ART_NAMES.has(step.name)) || SWING_NAME_RE.test(name)) {
    return { kind: "swing", dir: 1 };
  }
  // 7) 고속 킥 / 돌진: 잔상을 남기며 일직선으로 꽂는 대시
  if (steps.some((step) => step.do === "art" && DASH_ART_NAMES.has(step.name)) || DASH_NAME_RE.test(name)) {
    return { kind: "dash", dir: 1 };
  }
  // 8) 올려치기: 낮게 웅크렸다 솟구치는 어퍼
  if (UPPER_NAME_RE.test(name)) {
    return { kind: "upper", dir: 1 };
  }
  return null;
}

export function strikeSpecOf(code: string | null | undefined): StrikeSpec | null {
  if (!isRefinedFx() || !code) return null;
  const upper = code.toUpperCase();
  return PROTOTYPE_STRIKES[upper] ?? inferStrikeKind(upper);
}

/** 타격 안무가 카드에 묶어 직접 그리는 소품인지(recipe.ts에서 중복 정지 그림을 생략한다) */
export function hasSyncedProp(code: string | null | undefined, artName: string): boolean {
  const spec = strikeSpecOf(code);
  return !!spec?.prop && spec.prop.name === artName;
}

function px(x: number, y: number) {
  return `${Math.round(x)}px ${Math.round(y)}px`;
}

export interface StrikePlanResult {
  frames: Keyframe[];
  transformOrigin: string;
  /** 피격 방향·반응 힌트 */
  hitstop?: number;
  /** 카드가 맞는 순간 상대 쪽에 줄 연출 벡터(px) */
  hitPush: { x: number; y: number; tilt: number; squash?: boolean };
  /** evade/grab처럼 중간 시점에 추가로 실행할 연출 시각(전체 대비 비율) */
  evadeAt?: { offset: number; dx: number; dy: number }[];
  tugAt?: number;
}

/** 카드 회전·이동 키프레임을 계산한다(impact = offset 0.30 고정). */
export function buildStrikePlan(
  spec: StrikeSpec,
  dx: number,
  dy: number,
  reach: number,
  aim: number,
  cardH: number,
): StrikePlanResult {
  const sign = dy <= 0 ? 1 : -1;
  const dir = (spec.dir ?? 1) * sign;
  const back = (k: number) => px(-dx * k, -dy * k);
  const toward = (k: number) => px(dx * k, dy * k);
  const shift = (x: number, y: number) => px(x, y);
  const turn = (deg: number) => `${aim + deg}deg`;
  const rush = "cubic-bezier(.55,0,.95,.55)";

  switch (spec.kind) {
    case "swing": {
      const origin = dir > 0 ? "24% 88%" : "76% 88%";
      return {
        transformOrigin: origin,
        hitPush: { x: -dir * 16, y: dy * 0.04, tilt: -dir * 9 },
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.2,.7,.3,1)" },
          { translate: shift(dir * cardH * 0.32, -dy * 0.08), rotate: turn(dir * 52), scale: "1.14", offset: 0.14, easing: rush },
          { translate: shift(dx * reach, dy * reach), rotate: turn(-dir * 28), scale: "1.15", offset: 0.3, easing: "ease-out" },
          { translate: shift(dx * reach * 0.96 - dir * cardH * 0.24, dy * reach * 0.96), rotate: turn(-dir * 46), scale: "1.06", offset: 0.4, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
    case "slam": {
      return {
        transformOrigin: "50% 92%",
        hitstop: 55,
        hitPush: { x: 0, y: sign > 0 ? -10 : 10, tilt: dir * 3, squash: true },
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.2,.75,.3,1)" },
          { translate: back(0.18), rotate: turn(-dir * 28), scale: "1.28", offset: 0.16, easing: "cubic-bezier(.7,0,.95,.45)" },
          { translate: toward(reach), rotate: turn(dir * 14), scale: "1.1 1.02", offset: 0.3, easing: "ease-out" },
          { translate: toward(reach * 0.95), rotate: turn(dir * 9), scale: "1.16 0.88", offset: 0.39, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
    case "upper": {
      return {
        transformOrigin: "50% 65%",
        hitPush: { x: -dir * 6, y: sign > 0 ? -18 : 18, tilt: -dir * 8 },
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.2,.8,.3,1)" },
          { translate: shift(dir * cardH * 0.14, -dy * 0.14), rotate: turn(dir * 16), scale: "0.9", offset: 0.13, easing: rush },
          { translate: toward(reach), rotate: turn(-dir * 16), scale: "1.18", offset: 0.3, easing: "ease-out" },
          { translate: toward(Math.min(1, reach + 0.08)), rotate: turn(-dir * 24), scale: "1.12", offset: 0.42, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
    case "slash": {
      // 카드를 칼날처럼 기울여 옆으로 뺀 뒤 상대 몸을 사선으로 스치듯 베고 지나간다
      const startX = -dir * cardH * 0.56;
      const endX = dir * cardH * 0.62;
      return {
        transformOrigin: "50% 50%",
        hitPush: { x: dir * 18, y: dy * 0.03, tilt: dir * 11 },
        evadeAt: [
          { offset: 0.16, dx: startX * 0.45, dy: dy * 0.12 },
          { offset: 0.24, dx: 0, dy: dy * reach * 0.55 },
        ],
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.2,.8,.3,1)" },
          { translate: shift(startX, dy * 0.18), rotate: turn(-dir * 34), scale: "1.1 0.98", offset: 0.14, easing: "cubic-bezier(.65,0,.95,.4)" },
          { translate: shift(dx * reach, dy * reach), rotate: turn(dir * 18), scale: "1.18 0.94", offset: 0.3, easing: "cubic-bezier(.16,.9,.28,1)" },
          { translate: shift(dx * reach * 0.92 + endX, dy * reach * 0.86 - sign * cardH * 0.14), rotate: turn(dir * 42), scale: "1.06 0.98", offset: 0.42, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
    case "pierce": {
      // 창·송곳처럼 길게 당겼다가 일직선으로 날카롭게 꿰뚫고 빠진다
      return {
        transformOrigin: "50% 50%",
        hitPush: { x: 0, y: sign > 0 ? -18 : 18, tilt: 0 },
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.2,.7,.3,1)" },
          { translate: back(0.16), rotate: turn(0), scale: "0.92 1.08", offset: 0.15, easing: "cubic-bezier(.72,0,.96,.38)" },
          { translate: toward(Math.min(1.04, reach + 0.08)), rotate: turn(0), scale: "0.88 1.24", offset: 0.3, easing: "ease-out" },
          { translate: toward(reach * 0.94), rotate: turn(0), scale: "0.98 1.06", offset: 0.4, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
    case "cast": {
      // 투사체·광선: 돌진하지 않고 제자리에서 응축 후 발사 반동만 준다
      return {
        transformOrigin: "50% 55%",
        hitPush: { x: 0, y: sign > 0 ? -12 : 12, tilt: 0 },
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.2,.7,.3,1)" },
          { translate: back(0.08), rotate: "0deg", scale: "0.94", offset: 0.16, easing: "cubic-bezier(.65,0,.95,.4)" },
          { translate: toward(0.09), rotate: "0deg", scale: "1.18", offset: 0.3, easing: "ease-out" },
          { translate: back(0.04), rotate: "0deg", scale: "1.05", offset: 0.44, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
    case "dash": {
      // 잔상을 남기며 몸을 숙이고 상대에게 일직선으로 폭발적으로 돌진하는 킥·부스트
      return {
        transformOrigin: "50% 60%",
        hitstop: 35,
        hitPush: { x: dir * 10, y: sign > 0 ? -20 : 20, tilt: dir * 8 },
        evadeAt: [
          { offset: 0.14, dx: dx * reach * 0.25, dy: dy * reach * 0.25 },
          { offset: 0.22, dx: dx * reach * 0.62, dy: dy * reach * 0.62 },
        ],
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: "cubic-bezier(.2,.8,.3,1)" },
          { translate: back(0.18), rotate: turn(-dir * 12), scale: "0.94 0.96", offset: 0.12, easing: "cubic-bezier(.72,0,.98,.38)" },
          { translate: toward(Math.min(1.06, reach + 0.09)), rotate: turn(dir * 10), scale: "0.9 1.22", offset: 0.3, easing: "ease-out" },
          { translate: toward(reach * 0.96), rotate: turn(dir * 14), scale: "1.12 0.92", offset: 0.4, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
    case "evadeSwing": {
      const side = -dir * cardH * 0.56;
      return {
        transformOrigin: dir > 0 ? "76% 88%" : "24% 88%",
        hitPush: { x: dir * 18, y: dy * 0.04, tilt: dir * 10 },
        evadeAt: [
          { offset: 0.03, dx: side * 0.35, dy: -dy * 0.03 },
          { offset: 0.08, dx: side * 0.78, dy: -dy * 0.06 },
        ],
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", opacity: 1, easing: "cubic-bezier(.15,.85,.35,1)" },
          { translate: shift(side, -dy * 0.08), rotate: turn(-dir * 32), scale: "1.06", opacity: 0.82, offset: 0.13, easing: rush },
          { translate: toward(reach), rotate: turn(dir * 30), scale: "1.14", opacity: 1, offset: 0.3, easing: "ease-out" },
          { translate: shift(dx * reach * 0.94 + dir * cardH * 0.24, dy * reach * 0.94), rotate: turn(dir * 46), scale: "1.05", offset: 0.42, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1", opacity: 1 },
        ],
      };
    }
    case "evadeKick": {
      const side = -dir * cardH * 0.54;
      return {
        transformOrigin: "50% 60%",
        hitPush: { x: dir * 16, y: dy * 0.05, tilt: dir * 9 },
        evadeAt: [
          { offset: 0.03, dx: side * 0.35, dy: -dy * 0.02 },
          { offset: 0.08, dx: side * 0.75, dy: -dy * 0.05 },
        ],
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", opacity: 1, easing: "cubic-bezier(.15,.85,.35,1)" },
          { translate: shift(side, -dy * 0.06), rotate: turn(-dir * 18), scale: "0.96", opacity: 0.82, offset: 0.13, easing: rush },
          { translate: toward(reach), rotate: turn(dir * 36), scale: "1.12", opacity: 1, offset: 0.3, easing: "ease-out" },
          { translate: shift(dx * reach * 0.94 + dir * cardH * 0.16, dy * reach * 0.94), rotate: turn(dir * 26), scale: "1.05", offset: 0.42, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1", opacity: 1 },
        ],
      };
    }
    case "grab": {
      return {
        transformOrigin: "50% 50%",
        tugAt: 0.16,
        hitstop: 40,
        hitPush: { x: 0, y: sign > 0 ? -12 : 12, tilt: dir * 5, squash: true },
        frames: [
          { translate: "0px 0px", rotate: "0deg", scale: "1", easing: rush },
          { translate: toward(reach * 0.86), rotate: turn(-dir * 6), scale: "1.12", offset: 0.15, easing: "ease-out" },
          { translate: toward(reach * 0.62), rotate: turn(-dir * 18), scale: "1.14", offset: 0.22, easing: "cubic-bezier(.65,0,.95,.45)" },
          { translate: toward(reach * 1.03), rotate: turn(dir * 13), scale: "1.08", offset: 0.3, easing: "ease-out" },
          { translate: toward(reach * 0.97), rotate: turn(dir * 7), scale: "1.02", offset: 0.42, easing: "ease-in-out" },
          { translate: "0px 0px", rotate: "0deg", scale: "1" },
        ],
      };
    }
  }
}

/** 카드와 정확히 같은 키프레임·회전축으로 함께 움직이는 소품(프라이팬 등)을 띄운다 */
export function spawnSyncedProp(
  attacker: HTMLElement,
  prop: StrikePropSpec,
  plan: StrikePlanResult,
  duration: number,
  track: (anim: Animation) => void,
): HTMLElement | null {
  const rect = attacker.getBoundingClientRect();
  if (rect.width < 4 || rect.height < 4) return null;
  const url = prop.raw ? effectUrl(prop.name) : styledArtUrl(prop.name, effectUrl);
  const painted = prop.raw ? null : tinted(url, prop.color);
  const wrap = document.createElement("div");
  wrap.className = "fx-strike-prop";
  wrap.setAttribute("aria-hidden", "true");
  Object.assign(wrap.style, {
    position: "fixed",
    left: `${rect.left}px`,
    top: `${rect.top}px`,
    width: `${rect.width}px`,
    height: `${rect.height}px`,
    transformOrigin: plan.transformOrigin,
    pointerEvents: "none",
    zIndex: "43",
  });
  const height = rect.height * prop.size;
  const [ox, oy] = prop.offset ?? [0, -0.35];
  const node = painted ?? Object.assign(document.createElement("img"), { src: url, alt: "", draggable: false });
  if (prop.spin) node.classList.add("fx-rai-sprite", "is-spin");
  const ratio = prop.raw ? 1 : painted ? painted.width / Math.max(1, painted.height) : 0.5;
  const width = height * ratio;
  Object.assign(node.style, {
    position: "absolute",
    left: `${rect.width / 2 + ox * rect.height - width / 2}px`,
    top: `${rect.height / 2 + oy * rect.height - height / 2}px`,
    width: `${width}px`,
    height: `${height}px`,
    rotate: `${prop.angle ?? 0}deg`,
    filter: prop.raw
      ? "drop-shadow(0 8px 18px rgba(0,0,0,0.48)) drop-shadow(0 0 14px rgba(102,232,255,0.65))"
      : painted
        ? `drop-shadow(0 0 8px rgba(${prop.color.join(",")},0.55))`
        : "brightness(1.1) contrast(1.1)",
    mixBlendMode: prop.raw || painted ? "normal" : "screen",
    pointerEvents: "none",
  });
  wrap.appendChild(node);
  document.body.appendChild(wrap);
  const anim = wrap.animate(plan.frames, { duration, easing: "linear" });
  const fade = wrap.animate(
    [{ opacity: 0 }, { opacity: 1, offset: 0.08 }, { opacity: 1, offset: 0.5 }, { opacity: 0 }],
    { duration, easing: "ease-out", fill: "forwards" },
  );
  track(anim);
  track(fade);
  anim.onfinish = anim.oncancel = () => wrap.remove();
  return wrap;
}

/** 회피·회피 공격 시 카드가 지나온 자리에 남는 옅은 잔상 카드 */
export function spawnGhost(
  element: HTMLElement,
  dx: number,
  dy: number,
  ms: number,
  track: (anim: Animation) => void,
  color = "rgba(218,188,120,0.45)",
): HTMLElement | null {
  const rect = element.getBoundingClientRect();
  if (rect.width < 4 || rect.height < 4) return null;
  const clone = element.cloneNode(true) as HTMLElement;
  clone.removeAttribute("data-instance-id");
  clone.querySelectorAll("[data-instance-id]").forEach((node) => node.removeAttribute("data-instance-id"));
  clone.classList.add("fx-ghost-card");
  clone.setAttribute("aria-hidden", "true");
  Object.assign(clone.style, {
    position: "fixed",
    left: `${rect.left + dx}px`,
    top: `${rect.top + dy}px`,
    width: `${rect.width}px`,
    height: `${rect.height}px`,
    margin: "0",
    zIndex: "38",
    pointerEvents: "none",
    filter: `brightness(1.3) saturate(0.55) drop-shadow(0 0 8px ${color})`,
  });
  document.body.appendChild(clone);
  const anim = clone.animate(
    [
      { opacity: 0.48, scale: "1" },
      { opacity: 0.24, scale: "0.97", offset: 0.5 },
      { opacity: 0, scale: "0.93" },
    ],
    { duration: ms, easing: "ease-out", fill: "forwards" },
  );
  track(anim);
  anim.onfinish = anim.oncancel = () => clone.remove();
  return clone;
}
