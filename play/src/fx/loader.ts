import type { PlayEnvelope } from "../protocol";
import { artColor, preloadArt, type Rgb } from "../anim/art";
import { effectUrl } from "../anim/boardFx";
import { hasPreset, registerPresets, setStudioPresets } from "../anim/particles";
import { useCatalog } from "../catalog";
import { isRefinedFx, REFINED_THEMES, styledArtUrl, useFxStyle } from "./style";
import { refinedCardOverride } from "./refinedOverrides";
import { cardSteps, type AttachFx, type BaseFx, type CardFx, type FxPack, type FxStep, type MoveRule, type StateFx } from "./types";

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
  "타오": "tao",
  "키메라": "chimera",
  "세츠메이": "setsumei",
};

/** 모든 캐릭터가 쓰는 공용 카드의 묶음(늘 받는다) */
const COMMON_SLUG = "setsumei";

/** 카드의 캐릭터 번호(card-metadata의 character_id) → 묶음. 키메라처럼 남의 기술을 쓰는 캐릭터의 카드도 찾는다 */
const PACK_OF_ID: Record<number, string> = {
  1: "setsumei", 2: "nia", 3: "root", 4: "delphi", 5: "kiss", 6: "wolf", 7: "viola", 8: "tao", 9: "rita", 10: "rev", 11: "rin",
  12: "yohan", 13: "jezebel", 14: "iomong", 15: "chimera", 16: "muyoung", 17: "finf", 19: "cmyk", 20: "minyeong", 24: "bukuki",
};
const BORROWER = "키메라";

const LOADERS = import.meta.glob<{ default: FxPack }>("./packs/*.ts");

const requested = new Set<string>();
const packs = new Map<string, FxPack>();
const cardIndex = new Map<string, CardFx>();
const stateIndex = new Map<string, StateFx>();
const counterIndex = new Map<string, FxStep[]>();
const moveRules: MoveRule[] = [];
let lastNames = "";
/** 묶음을 새로 받을 때마다 오른다(받기 전에 그려진 화면이 다시 그려지게) */
let version = 0;
const listeners = new Set<() => void>();

function preloadPackArts(pack: FxPack) {
  for (const name of artsOf(pack)) preloadArt(styledArtUrl(name, effectUrl));
}

useFxStyle.subscribe((next, prev) => {
  if (next.style === prev.style) return;
  for (const pack of packs.values()) preloadPackArts(pack);
});

function install(slug: string, pack: FxPack) {
  if (packs.has(slug)) return;
  packs.set(slug, pack);
  const skipped = registerPresets(pack.presets ?? {});
  for (const [code, fx] of Object.entries(pack.cards ?? {})) {
    for (const key of [code, ...(fx.aliases ?? [])]) cardIndex.set(key.toUpperCase(), fx);
  }
  for (const [key, fx] of Object.entries(pack.states ?? {})) stateIndex.set(key, fx);
  for (const [key, steps] of Object.entries(pack.counters ?? {})) counterIndex.set(key, steps);
  moveRules.push(...(pack.moves ?? []));
  // 이 묶음이 쓰는 빛 그림을 미리 받아 둔다(처음 쓸 때 늦지 않게)
  preloadPackArts(pack);
  version += 1;
  for (const listener of listeners) listener();
  if (import.meta.env.DEV) {
    for (const problem of validatePack(slug, pack, skipped)) console.warn(`[fx] ${problem}`);
  }
}

/** 묶음의 모든 단계 */
function* stepsOf(pack: FxPack): Generator<FxStep> {
  for (const fx of Object.values(pack.cards ?? {})) yield* cardSteps(fx);
  for (const steps of Object.values(pack.base ?? {})) yield* (steps as FxStep[] | undefined) ?? [];
  for (const rule of pack.moves ?? []) yield* rule.steps;
  yield* pack.attached?.steps ?? [];
  for (const steps of Object.values(pack.counters ?? {})) yield* steps;
  for (const fx of Object.values(pack.states ?? {})) yield* fx.onset ?? [];
}

function artsOf(pack: FxPack): Set<string> {
  const names = new Set<string>();
  for (const step of stepsOf(pack)) if (step.do === "art") names.add(step.name);
  return names;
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
    checkSteps(where, cardSteps(fx));
  }
  for (const [key, steps] of Object.entries(pack.base ?? {})) checkSteps(`공통(${key})`, steps as FxStep[] | undefined);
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
  void load(COMMON_SLUG);
  borrowPacks(envelope);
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

/** 남의 기술을 쓰는 캐릭터(키메라)가 있으면 보이는 카드의 원래 캐릭터 묶음도 받는다 */
function borrowPacks(envelope: PlayEnvelope) {
  for (const player of Object.values(envelope.state.players ?? {})) {
    if (String(player?.character?.name ?? "").trim() !== BORROWER) continue;
    for (const cards of Object.values(player?.zones ?? {})) {
      for (const card of cards) {
        if (card.hidden || card.card_id == null) continue;
        const slug = PACK_OF_ID[Number(useCatalog.getState().cards[String(card.card_id)]?.character_id)];
        if (slug && !requested.has(slug)) void load(slug);
      }
    }
  }
}

/** 그 플레이어 캐릭터의 묶음(공통 연출·테마 색을 찾는다) */
function packOfPlayer(character: { name?: unknown; id?: unknown } | null | undefined): FxPack | undefined {
  const slug = PACK_OF[String(character?.name ?? "").trim()] ?? PACK_OF_ID[Number(character?.id)];
  return slug ? packs.get(slug) : undefined;
}

export function packBaseFx(character: { name?: unknown; id?: unknown } | null | undefined): BaseFx | undefined {
  return packOfPlayer(character)?.base;
}

/** 캐릭터 테마 색(신규 스타일은 보드 톤·카드 일러스트에 맞춘 색을 우선 쓴다) */
export function packTheme(character: { name?: unknown; id?: unknown } | null | undefined): Rgb | undefined {
  const pack = packOfPlayer(character);
  if (pack && isRefinedFx()) {
    const refined = REFINED_THEMES[pack.character];
    if (refined) return refined.color;
  }
  const theme = pack?.theme;
  return theme ? (theme.color ?? artColor(theme.hue)) : undefined;
}

/** 개발 미리보기용: 모든 묶음을 받는다 */
export function loadAllFxPacks(): Promise<FxPack[]> {
  return Promise.all(Object.values(PACK_OF).map(load)).then((list) => list.filter((pack): pack is FxPack => !!pack));
}

export function packCardFx(code: string): CardFx | undefined {
  if (!code) return undefined;
  const key = code.toUpperCase();
  const studio = studioCards?.get(key);
  if (studio) return studio;
  if (isRefinedFx()) {
    const over = refinedCardOverride(key);
    if (over) return over;
  }
  return cardIndex.get(key);
}

export function packStateFx(key: string): StateFx | undefined {
  const studio = studioStates?.get(key);
  if (studio) return studio;
  return stateIndex.get(key);
}

/** 그 카운터가 줄어드는 모습 */
export function packCounterFx(key: string): FxStep[] | undefined {
  return counterIndex.get(key);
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
