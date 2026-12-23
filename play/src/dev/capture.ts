import { useCatalog } from "../catalog";
import { loadAllFxPacks } from "../fx/loader";
import type { CardMeta, PlayEnvelope } from "../protocol";
import { usePlay } from "../store";
import { playShot, type Shot } from "./shot";

/** 연출 스크린샷용(개발 서버, 주소에 ?fixtures&capture). scripts/capture_play_fx.mjs가 window.__fxCapture를 부른다. */

let base: PlayEnvelope | null = null;

async function ready(cards: Record<string, CardMeta>) {
  useCatalog.getState().merge(cards);
  await loadAllFxPacks();
  base = structuredClone(usePlay.getState().envelope);
  return !!base;
}

function play(shot: Shot) {
  if (!base) throw new Error("ready를 먼저 부르세요");
  playShot(base, shot);
}

Object.assign(window, { __fxCapture: { ready, play } });
