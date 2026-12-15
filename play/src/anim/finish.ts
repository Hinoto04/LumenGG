import { playScreen } from "./boardFx";
import { burst } from "./particles";
import { timeWarp } from "./timeWarp";
import type { Side } from "../protocol";

/**
 * 마무리 타격 화면: 상대를 쓰러뜨리는 데미지가 들어가는 순간 화면이 번쩍이고 멈칫한 뒤,
 * 어두운 띠가 양쪽에서 닫혀 들어오며 큰 글자(VICTORY·FINISH·DEFEAT)가 내려꽂힌다.
 * 잠시 뒤 걷히고 결과 창(GameChrome의 GameOver)이 이어진다.
 * 스타일은 이 파일 안에서만 쓴다(styles.css를 건드리지 않는다).
 */

export type FinishWord = "VICTORY" | "FINISH" | "DEFEAT";

/** 게임 결과(승자, 무승부면 null)와 보는 사람으로 글자를 고른다. 관전·리플레이 관전자는 FINISH. */
export function finishWord(winner: Side | null, me: Side, viewer: boolean): FinishWord {
  if (!winner || viewer) return "FINISH";
  return winner === me ? "VICTORY" : "DEFEAT";
}

const TONE: Record<FinishWord, { color: string; edge: string; glow: string; band: string }> = {
  VICTORY: { color: "#fff3c4", edge: "#b8740f", glow: "rgba(255, 196, 64, 0.85)", band: "rgba(28, 16, 2, 0.88)" },
  FINISH: { color: "#ffffff", edge: "#5d6b80", glow: "rgba(210, 228, 255, 0.85)", band: "rgba(8, 10, 16, 0.88)" },
  DEFEAT: { color: "#dfe6f2", edge: "#2d3c58", glow: "rgba(110, 140, 200, 0.7)", band: "rgba(4, 6, 14, 0.9)" },
};

/** 글자가 나와 있는 시간(×1, ms) */
export const FINISH_MS = 2300;

let node: HTMLDivElement | null = null;

/** 남아 있는 마무리 화면을 지운다(초기화·되감기) */
export function clearFinish() {
  node?.remove();
  node = null;
}

/** 마무리 화면을 띄운다. 걸리는 시간(×1, ms)을 돌려준다. */
export function playFinish(word: FinishWord, speed: number): number {
  if (typeof document === "undefined") return 0;
  clearFinish();
  const k = 1 / Math.max(speed, 1);
  const tone = TONE[word];
  // 부딪히는 순간: 번쩍임, 화면 흔들림, 짧은 역경직
  playScreen({ effect: "flash", strength: word === "DEFEAT" ? 0.55 : 0.9 }, speed);
  playScreen({ effect: "shake", ms: 420, strength: 0.8 }, speed);
  timeWarp(0, 110 * k, 0);
  // 대전 화면(보드) 가운데. 보드를 못 찾으면 창 가운데
  const area = document.querySelector<HTMLElement>(".app > .board")?.getBoundingClientRect();
  const box = area && area.width ? area : new DOMRect(0, 0, window.innerWidth, window.innerHeight);
  const cx = box.left + box.width / 2;
  const cy = box.top + box.height / 2;
  if (word !== "DEFEAT") burst("blast", cx, cy, { speed, scale: 1.6, amount: 1.4 });

  const root = document.createElement("div");
  root.setAttribute("aria-hidden", "true");
  Object.assign(root.style, {
    position: "fixed",
    left: `${box.left}px`,
    top: `${box.top}px`,
    width: `${box.width}px`,
    height: `${box.height}px`,
    zIndex: "49",
    pointerEvents: "none",
    display: "grid",
    placeItems: "center",
    overflow: "hidden",
  });
  // 양쪽에서 닫혀 들어오는 어두운 띠(화면 전환)
  const makePanel = (fromLeft: boolean) => {
    const panel = document.createElement("div");
    Object.assign(panel.style, {
      position: "absolute",
      left: "0",
      right: "0",
      top: fromLeft ? "0" : "50%",
      bottom: fromLeft ? "50%" : "0",
      background: tone.band,
    });
    root.appendChild(panel);
    panel.animate(
      [
        { translate: fromLeft ? "-110% 0" : "110% 0" },
        { translate: "0 0", offset: 0.12, easing: "cubic-bezier(.2,.9,.3,1)" },
        { translate: "0 0", offset: 0.8 },
        { translate: fromLeft ? "0 -100%" : "0 100%", opacity: 0.4 },
      ],
      { duration: FINISH_MS * k, fill: "forwards", easing: "cubic-bezier(.7,0,.9,.4)" },
    );
  };
  makePanel(true);
  makePanel(false);
  // 가운데를 가로지르는 빛줄기
  const streak = document.createElement("div");
  Object.assign(streak.style, {
    position: "absolute",
    left: "0",
    right: "0",
    top: "50%",
    height: "3px",
    marginTop: "-1.5px",
    background: `linear-gradient(90deg, transparent, ${tone.glow}, #fff, ${tone.glow}, transparent)`,
    boxShadow: `0 0 24px ${tone.glow}`,
  });
  root.appendChild(streak);
  streak.animate(
    [
      { scale: "0 1", opacity: 0 },
      { scale: "0 1", opacity: 0, offset: 0.08 },
      { scale: "1 1", opacity: 1, offset: 0.2, easing: "ease-out" },
      { scale: "1 1", opacity: 0.8, offset: 0.78 },
      { scale: "1 1", opacity: 0 },
    ],
    { duration: FINISH_MS * k, fill: "forwards" },
  );
  const text = document.createElement("div");
  text.textContent = word;
  Object.assign(text.style, {
    position: "relative",
    // 보드 폭에 맞춘다(일곱 글자가 좁은 화면에서도 넘치지 않게)
    font: `900 ${Math.round(Math.max(36, Math.min(150, box.width * 0.13, box.height * 0.2)))}px/1 'Pretendard', 'Noto Sans KR', system-ui, sans-serif`,
    letterSpacing: "0.08em",
    color: tone.color,
    WebkitTextStroke: `2px ${tone.edge}`,
    textShadow: `0 0 18px ${tone.glow}, 0 0 48px ${tone.glow}, 0 6px 0 ${tone.edge}`,
    fontStyle: "italic",
    whiteSpace: "nowrap",
  });
  root.appendChild(text);
  text.animate(
    [
      { opacity: 0, scale: "2.6", letterSpacing: "0.5em", filter: "blur(10px) brightness(2)" },
      { opacity: 0, scale: "2.6", letterSpacing: "0.5em", filter: "blur(10px) brightness(2)", offset: 0.1 },
      { opacity: 1, scale: "0.94", letterSpacing: "0.08em", filter: "blur(0px) brightness(1.6)", offset: 0.2, easing: "ease-out" },
      { opacity: 1, scale: "1", letterSpacing: "0.08em", filter: "blur(0px) brightness(1)", offset: 0.26 },
      { opacity: 1, scale: "1.04", letterSpacing: "0.1em", filter: "blur(0px) brightness(1)", offset: 0.78 },
      { opacity: 0, scale: "1.12", letterSpacing: "0.16em", filter: "blur(4px) brightness(1.4)" },
    ],
    { duration: FINISH_MS * k, fill: "forwards", easing: "linear" },
  );
  document.body.appendChild(root);
  node = root;
  setTimeout(() => {
    if (node === root) clearFinish();
    else root.remove();
  }, FINISH_MS * k + 100);
  return FINISH_MS;
}
