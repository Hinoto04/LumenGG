import { act, art, blazeSpin, hit, kick, type Opt, punch, seal, slash, smash, sway, wall } from "../kit";
import * as E from "../effectKit";
import { definePack } from "../types";

/** 키메라: 붉고 흰 파편. 남의 캐릭터 기술은 그 캐릭터 묶음의 연출을 키메라의 색으로 쓴다(fx/loader.ts) */

const ARK: [number, number, number] = [240, 240, 255];
const broken = (size = 2.2, o: Opt = {}) => art("shards", { size, grow: [0.4, 1.3], spin: 30, ms: 660, fade: 0.35, ...o });

export default definePack({
  character: "키메라",
  theme: { hue: 354, color: [255, 45, 65] },
  base: {
    attack: [...punch({ size: 1.7 }), broken(2.1)],
    hand: [slash(35), broken(1.8, { t: 40 })],
    foot: [kick(-20), broken(1.8, { t: 40 })],
    heavy: [art("lines", { size: 3.4, grow: [1.15, 0.95], ms: 380, alpha: 0.7 })],
    guard: [...wall(), broken(1.7, { at: "self", alpha: 0.7 })],
    dodge: [...sway(1), broken(1.5, { at: "self", alpha: 0.6 })],
    deflected: [broken(1.2, { at: "mid", ms: 420 })],
    ability: [seal("dark_seal", { at: "self", size: 1.6 })],
    place: [seal("dark_seal", { at: "self", size: 1.7 })],
    extra: [...punch({ size: 1.3 }), broken(1.5)],
  },
  cards: {
    "CB02-AT-001": E.on(hit("야나르타쉬", art("dark_seal", { aim: false, size: 3.4, spin: 90, wipe: "turn", reveal: 0.25, ms: 1000, t: -160 }), blazeSpin({ size: 3.1, ms: 860 }), ...smash({ size: 3 }), broken(3, { t: 60 }), broken(2.4, { c: ARK, t: 100 })), { n1: [blazeSpin({ at: "self", aim: false, size: 2.2, ms: 700 }), E.up("battle", { size: 1.9 }), E.spot("battle", "flame", { size: 2.4, spin: 180, ms: 620, t: 360 })], n2: [seal("dark_seal", { at: "self", size: 2 }), ...E.breaking(), ...E.bind("battle", { t: 480 }), ...E.bind("rivalBattle", { t: 480 }), { do: "screen", effect: "dim", t: 420, in: 200, ms: 360, out: 320, strength: 0.4 }] }),
    "CB02-AT-002": act("섭리의 궤", { ab: [art("beam", { at: "self", aim: false, size: 3.2, y: -0.6, stretch: 0.8, wipe: "down", ms: 900, c: ARK, alpha: 0.7 }), seal("seal", { at: "self", size: 1.8, c: ARK, ms: 1000 })], place: [seal("seal", { at: "self", size: 1.8, c: ARK, ms: 900 })] }),
  },
});
