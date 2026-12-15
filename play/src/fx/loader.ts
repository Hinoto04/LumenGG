import type { PlayEnvelope } from "../protocol";
import { hasPreset, registerPresets } from "../anim/particles";
import type { CardFx, FxPack, FxStep, StateFx } from "./types";

/**
 * 캐릭터 연출 묶음 불러오기. 묶음마다 따로 나뉜 파일(chunks/<이름>-<해시>.js)이라
 * 그 판에 나온 두 캐릭터 것만 받는다. 설계: docs/PLAY_FX_PACKS.md
 */

/** 서버가 주는 캐릭터 이름 → 묶음 파일(fx/packs/<이름>.ts) */
const PACK_OF: Record<string, string> = {
  "리타": "rita",
};

const LOADERS = import.meta.glob<{ default: FxPack }>("./packs/*.ts");

const requested = new Set<string>();
const packs = new Map<string, FxPack>();
const cardIndex = new Map<string, CardFx>();
const stateIndex = new Map<string, StateFx>();
let lastNames = "";

function install(slug: string, pack: FxPack) {
  if (packs.has(slug)) return;
  packs.set(slug, pack);
  const skipped = registerPresets(pack.presets ?? {});
  for (const [code, fx] of Object.entries(pack.cards)) {
    for (const key of [code, ...(fx.aliases ?? [])]) cardIndex.set(key.toUpperCase(), fx);
  }
  for (const [key, fx] of Object.entries(pack.states ?? {})) stateIndex.set(key, fx);
  if (import.meta.env.DEV) {
    for (const problem of validatePack(slug, pack, skipped)) console.warn(`[fx] ${problem}`);
  }
}

/** 묶음이 이름으로 부르는 프리셋이 실제로 있는지 등을 본다. 문제를 문장으로 돌려준다 */
export function validatePack(slug: string, pack: FxPack, skipped: string[] = []): string[] {
  const problems: string[] = [];
  if (PACK_OF[pack.character] !== slug) problems.push(`${slug}: character "${pack.character}"가 PACK_OF와 맞지 않습니다`);
  for (const name of skipped) problems.push(`${slug}: 프리셋 "${name}"이 공통 프리셋과 겹쳐 무시됩니다`);
  const checkSteps = (where: string, steps: FxStep[] = []) => {
    for (const step of steps) {
      const names = step.do === "burst" ? [step.preset] : step.do === "missile" ? [step.trail, step.impact] : [];
      for (const name of names) if (name && !hasPreset(name)) problems.push(`${slug} ${where}: 프리셋 "${name}"이 없습니다`);
    }
  };
  for (const [code, fx] of Object.entries(pack.cards)) {
    if (code !== code.toUpperCase()) problems.push(`${slug}: 카드 코드 "${code}"는 대문자로 적습니다`);
    checkSteps(`${code}(${fx.name})`, fx.steps);
  }
  for (const [key, fx] of Object.entries(pack.states ?? {})) checkSteps(`${key}(${fx.name})`, fx.onset);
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
  return cardIndex.get(code.toUpperCase());
}

export function packStateFx(key: string): StateFx | undefined {
  return stateIndex.get(key);
}
