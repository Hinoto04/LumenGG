import { burst } from "./particles";

/**
 * 브레이크: 카드가 실제로 조각난다.
 *
 * 보드에 그려진 카드를 복제해 조각 수만큼 겹쳐 놓고, 조각마다 clip-path 다각형으로 잘라 낸다.
 * 조각은 맞은 자리(카드 가운데 근처)에서 뻗은 금을 따라 나뉜다: 안쪽 삼각형 고리와 바깥 가장자리 조각.
 * 금이 번쩍이며 살짝 벌어졌다가, 조각이 바깥으로 튀며 돌고 떨어지면서 사라진다.
 * 카드는 이 연출을 부른 직후 새 상태에서 보드를 떠나므로(브레이크 존으로), 복제한 조각만 남는다.
 */

/** 전체 길이(×1, ms) */
export const SHATTER_MS = 1250;
/** 금이 간 채로 멈칫하는 시간(×1, ms). 조각이 튀기 전에 갈라진 카드가 보이게 */
const CRACK_MS = 260;

type Point = { x: number; y: number };

let layer: HTMLDivElement | null = null;

function shatterLayer(): HTMLDivElement {
  if (layer && layer.isConnected) return layer;
  layer = document.createElement("div");
  layer.setAttribute("aria-hidden", "true");
  // 카드 이동 그림(.move-layer, z 19)보다 위, 효과 팝업(.fx-layer, z 20)보다 아래
  Object.assign(layer.style, { position: "fixed", inset: "0", zIndex: "19", pointerEvents: "none" });
  document.body.appendChild(layer);
  return layer;
}

function boardCard(instanceId: string): HTMLElement | null {
  for (const element of document.querySelectorAll<HTMLElement>(`[data-instance-id="${CSS.escape(instanceId)}"]`)) {
    if (element.closest(".move-layer, .fx-layer, .stat-layer")) continue;
    const rect = element.getBoundingClientRect();
    if (rect.width > 4 && rect.height > 4) return element;
  }
  return null;
}

function cloneCard(element: HTMLElement, width: number): HTMLElement {
  const copy = element.cloneNode(true) as HTMLElement;
  copy.removeAttribute("data-instance-id");
  copy.removeAttribute("data-select-key");
  copy.classList.remove("is-playable", "is-selected", "is-staged", "is-draggable", "is-clickable");
  copy.style.cssText = "";
  Object.assign(copy.style, { position: "absolute", left: "0", top: "0", width: "100%", height: "100%", margin: "0" });
  copy.style.setProperty("--cw", `${width}px`);
  return copy;
}

/** 시드가 같으면 같은 조각(테스트·재현용). 시드 없이 부르면 매번 다르다. */
function random(seed?: number) {
  let s = seed ?? Math.floor(Math.random() * 2 ** 31);
  return () => {
    s = (s * 1103515245 + 12345) & 0x7fffffff;
    return s / 0x7fffffff;
  };
}

/** 점 p에서 각도 a로 뻗은 반직선이 w×h 사각형 테두리와 만나는 점 */
function rayToEdge(p: Point, a: number, w: number, h: number): Point {
  const dx = Math.cos(a);
  const dy = Math.sin(a);
  const ts = [
    dx > 0 ? (w - p.x) / dx : dx < 0 ? -p.x / dx : Infinity,
    dy > 0 ? (h - p.y) / dy : dy < 0 ? -p.y / dy : Infinity,
  ];
  const t = Math.min(...ts);
  return { x: Math.min(w, Math.max(0, p.x + dx * t)), y: Math.min(h, Math.max(0, p.y + dy * t)) };
}

const norm = (a: number) => ((a % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);

/**
 * 조각 다각형들. 맞은 점 p에서 금을 count개 뻗고, 중간에 고리 금을 하나 둔다.
 * 안쪽 조각은 (p, 고리i, 고리i+1) 삼각형, 바깥 조각은 (고리i, 테두리i, 사이 모서리들, 테두리i+1, 고리i+1).
 */
function pieces(w: number, h: number, rand: () => number): Point[][] {
  const p = { x: w * (0.4 + rand() * 0.2), y: h * (0.38 + rand() * 0.24) };
  const count = 9 + Math.floor(rand() * 3);
  const angles: number[] = [];
  const offset = rand() * Math.PI * 2;
  for (let i = 0; i < count; i++) angles.push(norm(offset + ((i + 0.2 + rand() * 0.6) / count) * Math.PI * 2));
  angles.sort((a, b) => a - b);
  const corners: Point[] = [
    { x: 0, y: 0 },
    { x: w, y: 0 },
    { x: w, y: h },
    { x: 0, y: h },
  ];
  const cornerAngles = corners.map((c) => ({ c, a: norm(Math.atan2(c.y - p.y, c.x - p.x)) }));
  const edges = angles.map((a) => rayToEdge(p, a, w, h));
  const ring = angles.map((a, i) => {
    const e = edges[i];
    const k = 0.3 + rand() * 0.25;
    // 금이 곧게만 뻗지 않도록 고리 점을 옆으로 조금 비튼다
    const side = (rand() - 0.5) * 0.25;
    const x = p.x + (e.x - p.x) * k - Math.sin(a) * side * Math.min(w, h) * 0.3;
    const y = p.y + (e.y - p.y) * k + Math.cos(a) * side * Math.min(w, h) * 0.3;
    return { x: Math.min(w, Math.max(0, x)), y: Math.min(h, Math.max(0, y)) };
  });
  const list: Point[][] = [];
  for (let i = 0; i < count; i++) {
    const j = (i + 1) % count;
    list.push([p, ring[i], ring[j]]);
    const a0 = angles[i];
    const a1 = j === 0 ? angles[j] + Math.PI * 2 : angles[j];
    const between = cornerAngles
      .map(({ c, a }) => ({ c, a: a < a0 ? a + Math.PI * 2 : a }))
      .filter(({ a }) => a > a0 && a < a1)
      .sort((x, y) => x.a - y.a)
      .map(({ c }) => c);
    // 바깥 조각이 크면 한 번 더 가른다(가장자리를 따라 중간 점에서 고리 쪽으로 금)
    const outer = [ring[i], edges[i], ...between, edges[j], ring[j]];
    if (between.length && rand() < 0.7) {
      const mid = between[0];
      const inner = { x: (ring[i].x + ring[j].x) / 2, y: (ring[i].y + ring[j].y) / 2 };
      list.push([ring[i], edges[i], mid, inner]);
      list.push([inner, mid, ...between.slice(1), edges[j], ring[j]]);
    } else list.push(outer);
  }
  return list;
}

function centroid(points: Point[]): Point {
  const sum = points.reduce((acc, q) => ({ x: acc.x + q.x, y: acc.y + q.y }), { x: 0, y: 0 });
  return { x: sum.x / points.length, y: sum.y / points.length };
}

/**
 * 이 카드를 조각낸다. 카드가 보드에 보이지 않으면 false(부른 쪽은 파편 알갱이만 뿌린다).
 * 카드가 떠나기 전, 옛 화면일 때 불러야 한다.
 */
export function playCardShatter(instanceId: string | undefined, speed: number, options: { seed?: number } = {}): boolean {
  if (typeof document === "undefined" || !instanceId) return false;
  const source = boardCard(instanceId);
  if (!source || typeof source.animate !== "function") return false;
  const rect = source.getBoundingClientRect();
  const w = rect.width;
  const h = rect.height;
  const k = 1 / Math.max(speed, 1);
  const total = SHATTER_MS * k;
  const crack = CRACK_MS / SHATTER_MS;
  const rand = random(options.seed);
  const shapes = pieces(w, h, rand);
  const impact = shapes[0][0];
  const box = document.createElement("div");
  Object.assign(box.style, { position: "fixed", left: `${rect.left}px`, top: `${rect.top}px`, width: `${w}px`, height: `${h}px` });
  // 원래 카드의 흑백(맞은 카드) 같은 그림 상태를 조각에도 입힌다
  const filter = getComputedStyle(source).filter;
  const unit = Math.min(w, h);

  for (const shape of shapes) {
    const piece = document.createElement("div");
    const clip = `polygon(${shape.map((q) => `${q.x.toFixed(1)}px ${q.y.toFixed(1)}px`).join(", ")})`;
    const c = centroid(shape);
    Object.assign(piece.style, {
      position: "absolute",
      inset: "0",
      clipPath: clip,
      transformOrigin: `${c.x}px ${c.y}px`,
      filter: filter && filter !== "none" ? filter : "",
    });
    piece.appendChild(cloneCard(source, w));
    // 금: 조각 테두리를 따라 하얗게 빛나는 선(잘린 면)
    const edge = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    edge.setAttribute("width", String(w));
    edge.setAttribute("height", String(h));
    Object.assign(edge.style, { position: "absolute", left: "0", top: "0", overflow: "visible" });
    const line = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
    line.setAttribute("points", shape.map((q) => `${q.x},${q.y}`).join(" "));
    line.setAttribute("fill", "none");
    line.setAttribute("stroke", "rgba(255,248,235,0.95)");
    line.setAttribute("stroke-width", String(Math.max(1, unit * 0.025)));
    edge.appendChild(line);
    piece.appendChild(edge);
    box.appendChild(piece);

    // 맞은 점에서 조각 가운데로 향하는 방향으로 튄다. 가까운 조각일수록 빠르다.
    const dx = c.x - impact.x;
    const dy = c.y - impact.y;
    const dist = Math.hypot(dx, dy) || 1;
    const ux = dx / dist;
    const uy = dy / dist;
    const near = 1 - Math.min(1, dist / (unit * 0.9));
    const power = unit * (0.9 + near * 0.9 + rand() * 0.6);
    const spin = (rand() - 0.5) * 520;
    const gravity = unit * (1.6 + rand() * 0.8);
    const frames: Keyframe[] = [
      { translate: "0px 0px", rotate: "0deg", opacity: 1, offset: 0 },
      // 금이 가며 조각이 살짝 벌어진다
      { translate: `${ux * unit * 0.03}px ${uy * unit * 0.03}px`, rotate: `${spin * 0.01}deg`, opacity: 1, offset: crack },
    ];
    const steps = 8;
    for (let s = 1; s <= steps; s++) {
      const t = s / steps;
      const x = ux * unit * 0.03 + ux * power * (1 - (1 - t) ** 2);
      const y = uy * unit * 0.03 + uy * power * (1 - (1 - t) ** 2) - unit * 0.25 * t + gravity * t * t;
      frames.push({
        translate: `${x.toFixed(1)}px ${y.toFixed(1)}px`,
        rotate: `${(spin * t).toFixed(1)}deg`,
        opacity: t < 0.55 ? 1 : Math.max(0, 1 - (t - 0.55) / 0.45),
        offset: crack + (1 - crack) * t,
      });
    }
    piece.animate(frames, { duration: total, easing: "linear", fill: "forwards" });
    edge.animate(
      [
        { opacity: 0 },
        { opacity: 1, offset: crack * 0.35 },
        { opacity: 0.9, offset: crack },
        { opacity: 0, offset: Math.min(1, crack + 0.3) },
        { opacity: 0 },
      ],
      { duration: total, fill: "forwards" },
    );
  }
  shatterLayer().appendChild(box);
  // 금이 가는 순간 번쩍, 갈라질 때 파편 알갱이와 먼지
  const cx = rect.left + impact.x;
  const cy = rect.top + impact.y;
  const scale = Math.max(0.6, Math.min(1.6, w / 90));
  // 진짜 조각이 주인공이므로 알갱이는 작게: 금이 가는 순간 작은 섬광, 갈라질 때 먼지와 잔 파편
  burst("impact", cx, cy, { speed, scale: scale * 0.45, amount: 0.35 });
  setTimeout(() => burst("shatter", cx, cy, { speed, scale: scale * 0.8, amount: 0.45 }), CRACK_MS * k);
  setTimeout(() => box.remove(), total + 80);
  return true;
}
