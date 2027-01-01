import { later, showCutIn, useFx } from "../anim/fx";
import { timeWarp } from "../anim/timeWarp";
import { LANGUAGE } from "../i18n";
import { bodyRect, cardRectAnywhere, playBurst, playCardMotion, playClip, effectUrl, playText, playClaw, playCrawl, playProjectile, playScreen, playScreenStroke, playStamp, POPUP_ID, PROJECTILE_MS, sideZoneRect } from "../anim/boardFx";
import { artColor, playArt, spotsOn, tinted, type Rgb } from "../anim/art";
import { cometOf, lookOf } from "../anim/looks";
import { along, bolt, burst, missile, snowstorm } from "../anim/particles";
import type { Side, VisibleCard } from "../protocol";
import { condMet, type FxCondContext } from "./conditions";
import { hasSyncedProp, isPanCard } from "../anim/strikeChoreo";
import { consumeNabiRound } from "../components/UltimateFx";
import { imageSource } from "../net/appImages";
import { playFxSound, type FxSoundName } from "../sound/sfx";
import { isRefinedFx, refinedArtAdjust, refinedCardTint, rgbToHex, styledArtUrl } from "./style";
import type { ArtStep, FxAnchor, FxStep, FxText, Range } from "./types";

/**
 * 연출 묶음의 단계(steps)를 실제로 그린다. 자리는 그리는 순간에 찾는다(카드가 움직였어도 맞게).
 */

export interface FxZone {
  owner: Side;
  zone: string;
  field: "me" | "opp";
}

export interface FxPlace {
  /** self 쪽 필드 */
  field: "me" | "opp";
  /** self 카드 */
  source?: string;
  /** target 카드 */
  target?: string;
  /** (이동) 떠난·들어간 영역 */
  fromZone?: FxZone;
  toZone?: FxZone;
  /** (이동) 옮겨지는 카드가 떠나기 직전에 있던 자리. 없으면 fromZone 가운데 */
  fromRect?: DOMRect | null;
  /** (이동) 옮겨지는 카드. 도착 영역에 그려져 있으면 toZone 대신 그 카드 자리를 쓴다 */
  movedId?: string;
  /** 같은 카드가 연달아 주는 타격 순번(날아오는 그림을 조금씩 비껴 쏜다) */
  index?: number;
  /** 세트 색 순환: 숫자면 이 색, null이면 색 없이 monoParticles */
  hue?: number | null;
  monoParticles?: string;
  /** 색을 적지 않은 빛 그림이 쓸 색(카드를 쓴 캐릭터의 테마) */
  theme?: Rgb;
  /** 단계 조건(step.if)을 볼 판 정보. 없으면 조건을 보지 않는다(확률만) */
  cond?: FxCondContext;
  /** 컷인이 쓸 판 정보(캐릭터 그림·카드). 없으면 cond를 쓴다 */
  info?: FxCondContext;
}

const vmin = () => Math.min(window.innerWidth, window.innerHeight) / 100;
const pick = (value: Range | undefined, fallback: number) =>
  value == null ? fallback : typeof value === "number" ? value : value[0] + Math.random() * (value[1] - value[0]);
const centerOf = (rect: DOMRect) => ({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
/** 카드 높이 12vmin을 1로 */
const cardScale = (rect: DOMRect) => Math.max(0.6, Math.min(1.4, rect.height / (vmin() * 12)));
const rival = (field: "me" | "opp") => (field === "me" ? "opp" : "me");

/** 화면에 보이는 첫 요소(이동·효과 층의 그림은 뺀다) */
function shown(selector: string): HTMLElement | null {
  for (const element of document.querySelectorAll<HTMLElement>(selector)) {
    if (element.closest(".move-layer, .fx-layer")) continue;
    const rect = element.getBoundingClientRect();
    if (rect.width > 4 && rect.height > 4) return element;
  }
  return null;
}
const visible = (selector: string): DOMRect | null => shown(selector)?.getBoundingClientRect() ?? null;

/**
 * 그쪽 배틀 존에서 지금 쓰는 카드. 콤보 중에는 여러 장이 놓여 있고 맨 앞은 늘 1콤보 기술이므로,
 * 효과를 낸 카드(세트 카드면 그것을 세트한 카드) → 콤보로 방금 쓴 카드 → 맨 앞 카드 순으로 찾는다.
 */
function battleCard(field: "me" | "opp", cause?: VisibleCard): HTMLElement | null {
  const zone = `.field-${field} .battle-zone`;
  for (const id of [cause?.attached_to ?? cause?.instance_id, useFx.getState().combo?.current]) {
    const card = id ? shown(`${zone} [data-instance-id="${CSS.escape(id)}"]`) : null;
    if (card) return card;
  }
  return shown(`${zone} .card`);
}

/** 그쪽 배틀 존에서 지금 쓰는 카드의 자리(없으면 배틀 존) */
export const battleOf = (field: "me" | "opp", cause?: VisibleCard) => battleCard(field, cause)?.getBoundingClientRect() ?? visible(`.field-${field} .battle-zone`);

/** 쏘는 그림이 나가는 자리: 돌진해 나간 카드가 아니라 그 카드가 놓여 있던 곳(크기는 배틀 존) */
function launchRect(place: FxPlace): DOMRect | null {
  const zone = visible(`.field-${place.field} .battle-zone`);
  const card = battleCard(place.field, place.cond?.cause);
  const parent = card?.offsetParent;
  if (!zone || !card || !(parent instanceof HTMLElement) || !parent.classList.contains("battle-zone")) return zone;
  const x = zone.left + parent.clientLeft + card.offsetLeft + card.offsetWidth / 2;
  const y = zone.top + parent.clientTop + card.offsetTop + card.offsetHeight / 2;
  return new DOMRect(x - zone.width / 2, y - zone.height / 2, zone.width, zone.height);
}

export const fieldRect = (field: "me" | "opp") => visible(`.field-${field}`);

/** 그쪽 플레이어(p1·p2) */
const ownerOf = (field: "me" | "opp") => document.querySelector<HTMLElement>(`.field-${field} [data-drop-owner]`)?.dataset.dropOwner;

/** 영역 가운데에 카드 한 장 크기로 놓은 자리(효과가 건드리는 곳). 없으면 그쪽 배틀 존 */
function spotOf(kind: "hand" | "lumen" | "list" | "break" | "side" | "portrait", field: "me" | "opp"): DOMRect | null {
  const owner = ownerOf(field);
  const battle = battleOf(field);
  if (!owner) return battle;
  if (kind === "hand") return bodyRect(owner) ?? battle;
  const rect = kind === "portrait" ? (visible(`.portrait.side-${owner} .fp`) ?? visible(`.portrait.side-${owner}`)) : visible(`.field-${field} [data-drop-owner="${owner}"][data-drop-zone="${kind}"]`);
  if (!rect) return battle;
  const c = centerOf(rect);
  const h = battle?.height ?? vmin() * 12;
  const w = battle?.width ?? h * 0.72;
  return new DOMRect(c.x - w / 2, c.y - h / 2, w, h);
}

const zoneOf = (zone: FxZone | undefined) => (zone ? sideZoneRect(zone.owner, zone.zone, zone.field) : null);

/** 옮겨진 카드가 도착 영역에 그려져 있으면 그 자리(더미로 들어갔으면 null) */
function landedRect({ movedId, toZone }: FxPlace): DOMRect | null {
  if (!movedId || !toZone) return null;
  return visible(`[data-drop-owner="${toZone.owner}"][data-drop-zone="${toZone.zone}"] [data-instance-id="${CSS.escape(movedId)}"]`);
}

function rectOf(anchor: FxAnchor, place: FxPlace): DOMRect | null {
  switch (anchor) {
    case "self":
      return cardRectAnywhere(place.source) ?? zoneOf(place.toZone) ?? zoneOf(place.fromZone) ?? battleOf(place.field, place.cond?.cause);
    case "target":
      return cardRectAnywhere(place.target) ?? battleOf(rival(place.field));
    case "mid": {
      const a = rectOf("self", place);
      const b = rectOf("target", place);
      if (!a || !b) return a ?? b;
      const ca = centerOf(a);
      const cb = centerOf(b);
      return new DOMRect((ca.x + cb.x - a.width) / 2, (ca.y + cb.y - a.height) / 2, a.width, a.height);
    }
    case "field":
      return fieldRect(place.field);
    case "rivalField":
      return fieldRect(rival(place.field));
    case "screen":
      return new DOMRect(0, 0, window.innerWidth, window.innerHeight);
    case "fromZone":
      return place.fromRect ?? zoneOf(place.fromZone);
    case "toZone":
      return landedRect(place) ?? zoneOf(place.toZone);
    case "battle":
      return battleOf(place.field, place.cond?.cause);
    case "rivalBattle":
      return battleOf(rival(place.field));
    case "hand":
    case "lumen":
    case "list":
    case "break":
    case "side":
    case "portrait":
      return spotOf(anchor, place.field);
    case "rivalHand":
      return spotOf("hand", rival(place.field));
    case "rivalLumen":
      return spotOf("lumen", rival(place.field));
    case "rivalList":
      return spotOf("list", rival(place.field));
    case "rivalBreak":
      return spotOf("break", rival(place.field));
    case "rivalSide":
      return spotOf("side", rival(place.field));
    case "rivalPortrait":
      return spotOf("portrait", rival(place.field));
  }
}

/** 화면 언어의 글자(없으면 한국어, 그다음 아무거나) */
export function textOf(text: FxText | undefined): string {
  if (text == null) return "";
  if (typeof text === "string") return text;
  return text[LANGUAGE as "ko" | "en" | "ja"] ?? text.ko ?? text.en ?? text.ja ?? "";
}

/** 이 단계가 맞는 순간보다 얼마나 먼저 시작해야 하는지(ms, ×1) */
export function leadOf(step: FxStep): number {
  if (step.do === "art") return step.to && !step.beam ? (step.ms ?? 260) + ((Math.max(1, step.n ?? 1) - 1) * (step.gap ?? 60)) / 2 : 0;
  if (step.do === "projectile") return PROJECTILE_MS;
  if (step.do === "missile") return (step.ms ?? 420) + Math.max(0, (step.count ?? 1) - 1) * (step.gap ?? 85);
  return 0;
}

const DEFAULT_ART: Rgb = [150, 205, 255];

/** self 쪽에서 상대를 보는 방향(도). 그림의 위쪽이 상대를 향하게 돌릴 각도 */
function aimOf(place: FxPlace): number {
  const from = launchRect(place);
  const to = rectOf("target", place);
  const fallback = place.field === "me" ? 0 : 180;
  if (!from || !to) return fallback;
  const a = centerOf(from);
  const b = centerOf(to);
  if (Math.hypot(b.x - a.x, b.y - a.y) < 8) return fallback;
  return (Math.atan2(b.x - a.x, a.y - b.y) * 180) / Math.PI;
}

/** refined 모드에서 무기·속성 그림 이름에 맞춰 실제 녹음된 효과음(Sonniss)을 재생한다 */
const WEAPON_SOUND_MAP: Record<string, FxSoundName> = {
  arc: "wpn_slash",
  sweep: "wpn_slash",
  cut: "wpn_slash",
  scythe: "wpn_slash",
  dagger: "wpn_slash",
  claws: "wpn_slash",
  sword: "wpn_slash",
  fist: "wpn_punch",
  foot: "wpn_punch",
  thrust: "wpn_pierce",
  spear: "wpn_pierce",
  trident: "wpn_pierce",
  arrow: "wpn_pierce",
  rocket: "wpn_pierce",
  shield: "wpn_clash",
  flame: "wpn_fire",
  blaze: "wpn_fire",
  dragon: "wpn_fire",
  lightning: "wpn_lightning",
  volt: "wpn_lightning",
  snowflake: "wpn_ice",
  shards: "wpn_ice",
  crack: "wpn_ice",
  splinter: "wpn_ice",
  beam: "wpn_magic",
  seal: "wpn_magic",
  dark_seal: "wpn_magic",
  bloom_seal: "wpn_magic",
  taiji: "wpn_magic",
};

const lastWpnSound = new Map<string, number>();

function playWeaponSfx(name: string, size = 1.8) {
  let sfx = WEAPON_SOUND_MAP[name];
  if (!sfx) return;
  if (sfx === "wpn_slash" && size >= 2.6) sfx = "wpn_heavy_slash";
  const now = performance.now();
  if (now - (lastWpnSound.get(sfx) ?? -Infinity) < 160) return;
  lastWpnSound.set(sfx, now);
  playFxSound(sfx, { gain: 0.72 });
}

function runArt(step: ArtStep, place: FxPlace, speed: number): boolean {
  const popup = step.at === "self" && place.source === POPUP_ID;
  // 쏘는 것은 돌진해 나간 카드가 아니라 이쪽 배틀 존에서 나간다
  const rect = (step.to && step.at === "self" && !popup ? launchRect(place) : null) ?? rectOf(step.at, place);
  if (!rect) return false;
  const c = centerOf(rect);
  // 효과 발동으로 떠 있는 카드는 판 위 카드보다 훨씬 커서, 배율을 그대로 쓰면 화면을 덮는다
  const unit = rect.height * (popup ? 0.66 : 1);
  const refined = isRefinedFx();
  // 신규 스타일 타격 안무가 카드에 묶어 직접 그리는 소품(예: 프라이팬)은 중복 정지 그림을 생략한다
  if (refined && !step.to && step.at === "target" && hasSyncedProp(place.cond?.selfCard?.code, step.name)) return true;
  const hue = place.hue ?? step.hue;
  const rawColor = step.color ?? (hue != null ? artColor(hue) : (place.theme ?? DEFAULT_ART));
  const color = refined && step.color ? refinedCardTint(place.cond?.selfCard?.code, rawColor) : rawColor;
  const adjust = refined ? refinedArtAdjust(step.name, !!step.to) : { size: 1, alpha: 1 };
  const common = {
    name: step.name,
    url: styledArtUrl(step.name, effectUrl),
    wipe: step.wipe,
    reveal: step.reveal,
    fade: step.fade,
    trail: step.trail,
    color,
    core: step.core,
    solid: step.solid,
    // 떠 있는 카드의 그림을 가리지 않게 옅게
    alpha: (step.alpha ?? 1) * (popup ? 0.62 : 1) * adjust.alpha,
    flip: step.flip,
    grow: step.grow,
    spin: step.spin,
    ease: step.ease,
    speed,
  };
  if (step.to) {
    const end = rectOf(step.to, place);
    if (!end) return false;
    const e = centerOf(end);
    const dx = e.x - c.x;
    const dy = e.y - c.y;
    // aim: false면 날아가면서도 그림을 똑바로 세운다(고양이·음표처럼 위아래가 있는 그림)
    const angle = (step.aim === false && !step.beam ? 0 : (Math.atan2(dx, -dy) * 180) / Math.PI) + (step.angle ?? 0);
    if (step.beam) {
      const length = Math.hypot(dx, dy) + end.height * 0.4;
      // 그림 비(1:2)를 두께에 맞춘다. size가 두께(카드 높이 배율)
      playArt({ ...common, x: c.x + dx / 2, y: c.y + dy / 2, height: length, stretch: ((step.size ?? 1) * unit * 2) / Math.max(1, length), angle, ms: step.ms ?? 420, wipe: step.wipe ?? "up" });
      return true;
    }
    // 그림을 옮기지 않고 미사일처럼 쏜다: 머리의 빛, 속성마다 다른 꼬리, 닿는 순간의 착탄(anim/looks.ts)
    const n = Math.max(1, step.n ?? 1);
    const comet = cometOf(step.name);
    const size = unit * (step.size ?? 1);
    const scale = Math.max(0.5, Math.min(1.5, 0.55 + size / (vmin() * 15))) * (popup ? 0.85 : 1);
    const picture = comet.sprite ? tinted(common.url, color) : null;
    const length = Math.hypot(dx, dy);
    for (let i = 0; i < n; i++) {
      const [sx, sy] = step.scatter ?? [0, 0];
      const ox = n > 1 ? (Math.random() - 0.5) * sx * unit : 0;
      const oy = n > 1 ? (Math.random() - 0.5) * sy * unit : 0;
      const delay = i * (step.gap ?? 60);
      // 번갈아 좌우로 휘어, 여럿이면 부챗살처럼 퍼졌다 모인다
      const side = i % 2 ? 1 : -1;
      const arc = side * comet.arc * (0.55 + Math.random() * 0.7) * (length < unit * 1.5 ? 0.5 : 1);
      missile(c, { x: e.x + ox, y: e.y + oy }, {
        speed,
        ms: step.ms ?? 260,
        delay,
        arc,
        lift: comet.lift,
        color,
        scale,
        head: comet.head * (step.alpha ?? 1),
        trail: comet.trail,
        impact: comet.impact,
        gap: Math.max(1, Math.sqrt(n) * 0.9),
        sprite: picture && comet.sprite ? { image: picture, height: Math.max(vmin() * 3.2, size * 0.8), mode: comet.sprite, angle: comet.sprite === "up" ? ((step.angle ?? 0) * Math.PI) / 180 : 0 } : undefined,
      });
    }
    return true;
  }
  const aim = step.aim === false ? 0 : aimOf(place);
  const rad = (aim * Math.PI) / 180;
  const turn = (x: number, y: number): [number, number] => [(x * Math.cos(rad) - y * Math.sin(rad)) * unit, (x * Math.sin(rad) + y * Math.cos(rad)) * unit];
  const n = Math.max(1, step.n ?? 1);
  for (let i = 0; i < n; i++) {
    const [sx, sy] = step.scatter ?? [0, 0];
    const spread = n > 1 && step.fan ? step.fan * (i / (n - 1) - 0.5) : 0;
    const [ox, oy] = turn((step.x ?? 0) + (n > 1 ? (Math.random() - 0.5) * sx : 0), (step.y ?? 0) + (n > 1 ? (Math.random() - 0.5) * sy : 0));
    const [dx, dy] = step.drift ? turn(step.drift[0], step.drift[1]) : [0, 0];
    const height = unit * (step.size ?? 1.8) * adjust.size;
    const look = lookOf(step.name);
    // 화면 위 끝에 붙은 자리(상대 손패)로 떨어지는 그림은 화면 밖에서 끝나지 않게 내려 앉힌다
    const sink = step.aim === false && step.drift ? Math.max(0, height * 0.38 - (c.y + oy + dy)) : 0;
    const art = {
      ...common,
      x: c.x + ox,
      y: c.y + oy + sink,
      dx,
      dy,
      height,
      stretch: step.stretch,
      angle: aim + (step.angle ?? 0) + spread,
      // 번갈아 뒤집어 좌우로 오가는 베기처럼 보이게
      flip: n > 1 && step.trail ? !!step.flip !== (i % 2 === 1) : step.flip,
      ms: step.ms ?? 460,
      delay: i * (step.gap ?? 70),
    };
    playArt(art);
    const panCode = place.info?.cause?.card_code ?? place.cond?.cause?.card_code ?? place.cond?.selfCard?.card_code;
    const panCard = isPanCard(typeof panCode === "string" ? panCode : undefined);
    if (refined && speed < 4 && i === 0 && !popup && !panCard) playWeaponSfx(step.name, step.size);
    // 그림에서 떨어져 나가는 불티·조각·빛가루. 여럿을 한꺼번에 그리면 나눠 가진다
    const scale = Math.max(0.55, Math.min(1.25, height / (vmin() * 20))) * (popup ? 0.8 : 1);
    if (look.pop) burst(look.pop[0], art.x, art.y, { color, scale: scale * look.pop[1], speed, delay: art.delay, amount: 1 / Math.sqrt(n) });
    if (look.shed && !step.solid && !(refined && (look.solid ?? 0) >= 0.7)) {
      const [preset, count] = look.shed;
      for (const spot of spotsOn(art, Math.ceil((count * (step.alpha ?? 1)) / Math.sqrt(n)))) burst(preset, spot.x, spot.y, { color, scale, speed, delay: spot.at, angle: spot.out, spread: 110 });
    }
  }
  return true;
}

/** 단계 하나를 지금 그린다. 기다려야 할 시간(ms, ×1)을 돌려준다 */
function runStep(step: FxStep, place: FxPlace, speed: number): number {
  const hold = step.hold ?? 0;
  switch (step.do) {
    case "art":
      return runArt(step, place, speed) ? hold : 0;
    case "burst": {
      const rect = rectOf(step.at, place);
      if (!rect) return 0;
      const c = centerOf(rect);
      burst(step.preset, c.x, c.y + rect.height * (step.dy ?? 0), { speed, hue: step.hue, amount: step.amount, scale: (step.scale ?? 1) * cardScale(rect) });
      return hold;
    }
    case "missile": {
      const to = rectOf(step.to, place);
      const fromRect = step.from === "sky" ? null : rectOf(step.from, place);
      if (!to || (step.from !== "sky" && !fromRect)) return 0;
      const center = centerOf(to);
      const size = cardScale(to);
      const count = Math.max(1, step.count ?? 1);
      const [sx, sy] = step.scatter ?? [0, 0];
      for (let i = 0; i < count; i++) {
        const last = i === count - 1;
        const point = last ? center : { x: center.x + (Math.random() - 0.5) * to.width * sx, y: center.y + (Math.random() - 0.5) * to.height * sy };
        const from = fromRect ? centerOf(fromRect) : { x: point.x + window.innerWidth * pick(step.skew, 0.2), y: -vmin() * 8 };
        missile(from, point, {
          speed,
          ms: step.ms ?? 420,
          delay: i * (step.gap ?? 85),
          arc: pick(step.arc, 0.05),
          lift: step.lift,
          hue: step.hue,
          scale: size * pick(step.scale, 1) * (last && count > 1 ? (step.lastScale ?? 1) : 1),
          head: step.head,
          trail: step.trail,
          impact: step.impact,
        });
      }
      return hold;
    }
    case "bolt": {
      const to = rectOf(step.to, place);
      if (!to) return 0;
      const c = centerOf(to);
      const fromRect = step.from === "sky" ? null : rectOf(step.from, place);
      const from = fromRect
        ? centerOf(fromRect)
        : { x: c.x + (Math.random() - 0.5) * to.width * 0.8, y: Math.max(-vmin() * 4, c.y - to.height * (step.rise ?? 2.6)) };
      bolt(from, c, { speed, scale: (step.scale ?? 1) * cardScale(to), ms: step.ms, hue: step.hue, branches: step.branches });
      if (isRefinedFx() && speed < 4) playWeaponSfx("lightning", 2);
      return hold;
    }
    case "along": {
      const rect = rectOf(step.at, place);
      if (!rect) return 0;
      const y = rect.top + rect.height * (step.y ?? 0.5);
      const reach = rect.width * (step.reach ?? 0);
      along(
        step.preset,
        { x: rect.left - reach, y },
        { x: rect.right + reach, y: y - rect.height * (step.tilt ?? 0) },
        { speed, hue: step.hue, scale: (step.scale ?? 1) * cardScale(rect), density: step.density, delayMs: step.sweep },
      );
      return hold;
    }
    case "sprite": {
      const rect = rectOf(step.at, place);
      if (!rect) return 0;
      const mono = place.hue === null;
      const ok = playBurst(step.name, rect, place.field, speed, {
        scale: step.scale,
        hue: place.hue ?? step.hue,
        ms: step.ms,
        spin: step.spin,
        shake: step.shake,
        particles: mono ? (place.monoParticles ?? step.particles) : step.particles,
      });
      return ok ? hold : 0;
    }
    case "stamp":
      return playStamp(step.name, rectOf(step.at, place), speed, step.className, step.ratio) ? hold : 0;
    case "stroke":
      return playScreenStroke(step.name, speed, { ms: step.ms, angle: step.angle, height: step.height, sweep: step.sweep }) ? hold : 0;
    case "snowstorm":
      snowstorm(step.ms ?? 1800, { speed });
      return hold;
    case "projectile":
      return Math.max(
        hold,
        playProjectile(step.name, place.source, place.target, rival(place.field), speed, {
          index: place.index ?? 0,
          hue: step.hue,
          spin: step.spin,
          glow: step.glow,
          sparkHue: step.sparkHue,
        }),
      );
    case "crawl":
      return playCrawl(step.name, rectOf(step.from, place), rectOf(step.to, place), speed, 0) ? hold : 0;
    case "claw":
      if (isRefinedFx() && speed < 4) playWeaponSfx("claws", 2.6);
      return playClaw(place.target, rival(place.field), speed, step.pattern) ? hold : 0;
    case "clip": {
      const from = rectOf(step.at, place);
      if (!from) return 0;
      playClip(
        {
          name: step.name,
          from,
          to: step.to ? rectOf(step.to, place) : null,
          size: step.size,
          aspect: step.aspect,
          glow: step.glow,
          flip: step.flip,
          hue: place.hue ?? step.hue,
          keys: step.keys,
          bursts: step.bursts,
        },
        speed,
      );
      return hold;
    }
    case "screen": {
      const center = step.effect === "spotlight" || step.effect === "zoom" ? rectOf(step.at ?? "target", place) : null;
      const total = playScreen(
        {
          effect: step.effect,
          in: step.in,
          ms: step.ms,
          out: step.out,
          strength: step.strength,
          hue: place.hue ?? step.hue,
          center,
          radius: step.radius,
          count: step.count,
          gap: step.gap,
          dark: step.dark,
        },
        speed,
      );
      return total ? hold : 0;
    }
    case "hitstop": {
      const ms = Math.max(0, step.ms ?? 90);
      timeWarp(0, ms / Math.max(speed, 0.05));
      return hold;
    }
    case "slowmo": {
      const ms = Math.max(0, step.ms ?? 600);
      const out = Math.max(0, step.out ?? 250);
      const k = 1 / Math.max(speed, 0.05);
      timeWarp(Math.max(0.05, Math.min(1, step.rate ?? 0.3)), ms * k, out * k);
      return hold;
    }
    case "text": {
      const shown = playText(textOf(step.text), rectOf(step.at ?? "target", place), speed, {
        style: step.style,
        size: step.size,
        hue: place.hue ?? step.hue,
        ms: step.ms,
        dy: step.dy,
        angle: step.angle,
        glow: step.glow,
      });
      return shown ? hold : 0;
    }
    case "cutin": {
      const info = place.info ?? place.cond;
      const self = info?.self;
      const card = info?.selfCard;
      const picture = step.picture === "@character" ? (self?.character?.img ? imageSource(String(self.character.img)) : undefined) : step.picture ? effectUrl(step.picture) : undefined;
      const ms = Math.max(400, step.ms ?? 1400);
      if (step.word?.startsWith("@sig:") && !isRefinedFx()) return hold;
      if (step.word === "@sig:nabi_bang_rival" || step.word === "@sig:nabi_bang_self") consumeNabiRound();
      const hue = place.hue ?? step.hue;
      const cutColor = isRefinedFx()
        ? hue != null
          ? rgbToHex(artColor(hue))
          : place.theme
            ? rgbToHex(place.theme)
            : (self?.character?.color ?? undefined) || undefined
        : hue != null
          ? `hsl(${hue} 80% 60%)`
          : (self?.character?.color ?? undefined) || undefined;
      showCutIn(
        {
          side: (card?.owner ?? "p1") as "p1" | "p2",
          kind: "custom",
          mine: place.field === "me",
          title: textOf(step.title) || String(card?.name ?? ""),
          sub: textOf(step.sub) || undefined,
          word: step.word,
          picture: picture || undefined,
          card: picture ? undefined : card,
          color: cutColor,
        },
        ms / Math.max(speed, 0.05),
      );
      return step.word?.startsWith("@sig:") ? hold : Math.max(hold, ms);
    }
    case "card": {
      const id = step.at === "self" ? place.source : place.target;
      return playCardMotion(id, step.effect, speed, { ms: step.ms, strength: step.strength, hue: place.hue ?? step.hue }) ? hold : 0;
    }
  }
}

/**
 * 단계를 moment(ms ×1, 지금부터) 기준으로 예약한다. 날아가는 단계는 그만큼 먼저 쏴서 moment에 닿게 한다.
 * dur는 배속을 반영해 ms를 줄이는 함수(재생기의 dur).
 */
export function runSteps(steps: FxStep[], place: FxPlace, moment: number, speed: number, dur: (ms: number) => number) {
  for (const step of steps) {
    if (!condMet(step.if, place.cond)) continue;
    const at = Math.max(0, moment + (step.t ?? 0) - leadOf(step));
    if (at <= 0) runStep(step, place, speed);
    else later(dur(at), () => runStep(step, place, speed));
  }
}

/** 단계를 지금 그리고(t가 있으면 그만큼 뒤에), 다음 이벤트가 기다릴 시간(ms, ×1)을 돌려준다 */
export function runStepsNow(steps: FxStep[], place: FxPlace, speed: number, dur: (ms: number) => number): number {
  let wait = 0;
  for (const step of steps) {
    if (!condMet(step.if, place.cond)) continue;
    const at = step.t ?? 0;
    if (at <= 0) wait = Math.max(wait, runStep(step, place, speed));
    else {
      later(dur(at), () => runStep(step, place, speed));
      wait = Math.max(wait, at + (step.hold ?? 0));
    }
  }
  return wait;
}
