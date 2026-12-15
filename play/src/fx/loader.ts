import type { PlayEnvelope } from "../protocol";
import { hasPreset, registerPresets, setStudioPresets } from "../anim/particles";
import type { AttachFx, CardFx, FxPack, FxStep, MoveRule, StateFx } from "./types";

/**
 * 캐릭터 연출 묶음 불러오기. 묶음마다 따로 나뉜 파일(chunks/<이름>-<해시>.js)이라
 * 그 판에 나온 두 캐릭터 것만 받는다. 설계: docs/PLAY_FX_PACKS.md
 */

/** 서버가 주는 캐릭터 이름 → 묶음 파일(fx/packs/<이름>.ts) */
const PACK_OF: Record<string, string> = {
  "리타": "rita",
  "루트": "root",
  "레브": "rev",
  "미녕이": "minyeong",
  "이오몽": "iomong",
  "핀프": "finf",
  "이제벨": "jezebel",
  "무영": "muyoung",
  "부쿠키": "bukuki",
  CMYK: "cmyk",
  "니아": "nia",
  "델피": "delphi",
  "키스": "kiss",
  "요한": "yohan",
  "울프": "wolf",
  "린": "rin",
  "비올라": "viola",
};

const LOADERS = import.meta.glob<{ default: FxPack }>("./packs/*.ts");

const requested = new Set<string>();
const packs = new Map<string, FxPack>();
const cardIndex = new Map<string, CardFx>();
const stateIndex = new Map<string, StateFx>();
const moveRules: MoveRule[] = [];
let lastNames = "";
/** 묶음을 새로 받을 때마다 오른다(받기 전에 그려진 화면이 다시 그려지게) */
let version = 0;
const listeners = new Set<() => void>();

function install(slug: string, pack: FxPack) {
  if (packs.has(slug)) return;
  packs.set(slug, pack);
  const skipped = registerPresets(pack.presets ?? {});
  for (const [code, fx] of Object.entries(pack.cards ?? {})) {
    for (const key of [code, ...(fx.aliases ?? [])]) cardIndex.set(key.toUpperCase(), fx);
  }
  for (const [key, fx] of Object.entries(pack.states ?? {})) stateIndex.set(key, fx);
  moveRules.push(...(pack.moves ?? []));
  version += 1;
  for (const listener of listeners) listener();
  if (import.meta.env.DEV) {
    for (const problem of validatePack(slug, pack, skipped)) console.warn(`[fx] ${problem}`);
  }
}

/** 단계가 이름으로 부르는 파티클 프리셋 */
function presetsOf(step: FxStep): (string | null | undefined)[] {
  switch (step.do) {
    case "burst":
    case "along":
      return [step.preset];
    case "missile":
      return [step.trail, step.impact];
    case "sprite":
      return [step.particles];
    case "clip":
      return (step.bursts ?? []).map((pop) => pop.preset);
    default:
      return [];
  }
}

/** 묶음이 이름으로 부르는 프리셋이 실제로 있는지 등을 본다. 문제를 문장으로 돌려준다 */
export function validatePack(slug: string, pack: FxPack, skipped: string[] = []): string[] {
  const problems: string[] = [];
  if (PACK_OF[pack.character] !== slug) problems.push(`${slug}: character "${pack.character}"가 PACK_OF와 맞지 않습니다`);
  for (const name of skipped) problems.push(`${slug}: 프리셋 "${name}"이 공통 프리셋과 겹쳐 무시됩니다`);
  const checkSteps = (where: string, steps: FxStep[] = []) => {
    for (const step of steps) {
      for (const name of presetsOf(step)) if (name && !hasPreset(name)) problems.push(`${slug} ${where}: 프리셋 "${name}"이 없습니다`);
    }
  };
  for (const [code, fx] of Object.entries(pack.cards ?? {})) {
    if (code !== code.toUpperCase()) problems.push(`${slug}: 카드 코드 "${code}"는 대문자로 적습니다`);
    const where = `${code}(${fx.name})`;
    for (const hook of [fx.judged, fx.hit, fx.fpLoss, fx.moved, fx.combo, fx.comboOpen]) checkSteps(where, hook?.steps);
  }
  for (const rule of pack.moves ?? []) checkSteps(`이동(${rule.name})`, rule.steps);
  if (pack.attached) {
    checkSteps(`세트(${pack.attached.name})`, pack.attached.steps);
    if (pack.attached.monoParticles && !hasPreset(pack.attached.monoParticles)) problems.push(`${slug} 세트: 프리셋 "${pack.attached.monoParticles}"이 없습니다`);
  }
  for (const [key, fx] of Object.entries(pack.states ?? {})) {
    checkSteps(`${key}(${fx.name})`, fx.onset);
    for (const emitter of fx.aura ?? []) if (!hasPreset(emitter.preset)) problems.push(`${slug} ${key}: 오라 프리셋 "${emitter.preset}"이 없습니다`);
  }
  return problems;
}

function load(slug: string): Promise<FxPack | null> {
  const loader = LOADERS[`./packs/${slug}.ts`];
  if (!loader || requested.has(slug)) return Promise.resolve(packs.get(slug) ?? null);
  requested.add(slug);
  return loader().then(
    (module) => {
      install(slug, module.default);
      return module.default;
    },
    () => {
      // 못 받으면 연출 없이 진행하고, 다음 기회에 다시 받는다
      requested.delete(slug);
      return null;
    },
  );
}

/** 판에 나온 캐릭터들의 묶음을 받기 시작한다(이미 받았으면 아무것도 안 한다). 이벤트마다 불러도 된다 */
export function ensureFxPacks(envelope: PlayEnvelope | null | undefined) {
  if (!envelope) return;
  const names = Object.values(envelope.state.players ?? {})
    .map((player) => String(player?.character?.name ?? "").trim())
    .join("|");
  if (names === lastNames) return;
  lastNames = names;
  for (const name of names.split("|")) {
    const slug = PACK_OF[name];
    if (slug) void load(slug);
  }
}

/** 개발 미리보기용: 모든 묶음을 받는다 */
export function loadAllFxPacks(): Promise<FxPack[]> {
  return Promise.all(Object.values(PACK_OF).map(load)).then((list) => list.filter((pack): pack is FxPack => !!pack));
}

export function packCardFx(code: string): CardFx | undefined {
  if (!code) return undefined;
  return studioCards?.get(code.toUpperCase()) ?? cardIndex.get(code.toUpperCase());
}

export function packStateFx(key: string): StateFx | undefined {
  const studio = studioStates?.get(key);
  if (studio) return studio;
  return stateIndex.get(key);
}

/** 받은 묶음들의 이름·카운터 이동 연출 */
export function packMoveRules(): readonly MoveRule[] {
  return moveRules;
}

/** 그 캐릭터의 세트 연출 */
export function packAttachFx(characterName: unknown): AttachFx | undefined {
  const slug = PACK_OF[String(characterName ?? "").trim()];
  return slug ? packs.get(slug)?.attached : undefined;
}

/** useSyncExternalStore용: 묶음을 받을 때마다 알린다 */
export function subscribeFxPacks(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function fxPacksVersion(): number {
  return version;
}

// ---------------------------------------------------------------- 연출 편집기(dev/studio)
let studioCards: Map<string, CardFx> | null = null;
let studioStates: Map<string, StateFx> | null = null;

/**
 * 개발용: 편집 중인 묶음을 실제 재생 경로(판정·데미지·상태 오라)에 먼저 쓰게 한다. null이면 끈다.
 * 묶음의 프리셋은 공통·다른 묶음 이름과 겹치지 않을 때만 더해진다.
 */
export function setStudioPack(pack: FxPack | null) {
  if (!pack) {
    studioCards = studioStates = null;
  } else {
    setStudioPresets(pack.presets ?? {});
    studioCards = new Map();
    for (const [code, fx] of Object.entries(pack.cards ?? {})) {
      for (const key of [code, ...(fx.aliases ?? [])]) studioCards.set(key.toUpperCase(), fx);
    }
    studioStates = new Map(Object.entries(pack.states ?? {}));
  }
  version += 1;
  for (const listener of listeners) listener();
}

/** 개발용: 묶음 이름(fx/packs/<slug>.ts) → 캐릭터 이름 */
export const PACK_SLUGS: Readonly<Record<string, string>> = PACK_OF;
