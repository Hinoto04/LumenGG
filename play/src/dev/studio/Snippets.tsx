import { useState } from "react";
import { create } from "zustand";
import type { FxStep } from "../../fx/types";
import { stepsAt, useStudio } from "./doc";

/**
 * 연출 조각: 자주 쓰는 단계 묶음을 저장해 두고 다른 카드·시점에 붙인다.
 * 내 조각은 이 브라우저에 따로 저장된다(묶음 파일과 별개, 묶음을 바꿔도 남는다). 기본 조각은 지울 수 없다.
 */

export interface Snippet {
  name: string;
  steps: FxStep[];
  builtin?: boolean;
}

const KEY = "lumen-fx-studio-snippets";

export const BUILTIN_SNIPPETS: Snippet[] = [
  {
    name: "강타(멈춤+흔들림+번쩍)",
    builtin: true,
    steps: [
      { do: "hitstop", ms: 90 },
      { do: "screen", effect: "flash", strength: 0.55, out: 220 },
      { do: "screen", effect: "shake", ms: 320, strength: 0.6, t: 90 },
      { do: "card", at: "target", effect: "flash", t: 0 },
      { do: "burst", at: "target", preset: "impact", scale: 1.3 },
    ],
  },
  {
    name: "마무리(슬로+스포트라이트+글자)",
    builtin: true,
    steps: [
      { do: "slowmo", rate: 0.25, ms: 700, out: 300, t: -80 },
      { do: "screen", effect: "spotlight", at: "target", in: 150, ms: 900, out: 350, t: -150 },
      { do: "screen", effect: "bars", in: 200, ms: 1000, out: 250, t: -150 },
      { do: "hitstop", ms: 140 },
      { do: "burst", at: "target", preset: "explosion", scale: 1.2 },
      { do: "text", text: { ko: "마무리!", en: "FINISH!", ja: "とどめ！" }, at: "target", style: "slam", size: 11, t: 150 },
    ],
  },
  {
    name: "카운터 글자",
    builtin: true,
    steps: [
      { do: "text", text: "COUNTER!", at: "target", style: "slam", hue: 45, size: 10, ms: 900 },
      { do: "screen", effect: "flash", hue: 45, strength: 0.35, out: 260 },
      { do: "card", at: "target", effect: "shake", strength: 1.2 },
    ],
  },
  {
    name: "필살기 컷인(어둡게+띠)",
    builtin: true,
    steps: [
      { do: "screen", effect: "dim", in: 150, ms: 1400, out: 300, strength: 0.55, t: -1700 },
      { do: "cutin", picture: "@character", word: "ULTIMATE", ms: 1400, t: -1600 },
      { do: "screen", effect: "zoom", at: "target", strength: 0.4, in: 120, ms: 200, out: 300 },
      { do: "hitstop", ms: 110 },
    ],
  },
  {
    name: "기 모으기(빛 테두리+가장자리)",
    builtin: true,
    steps: [
      { do: "card", at: "self", effect: "glow", ms: 900, t: -900 },
      { do: "screen", effect: "vignette", in: 300, ms: 500, out: 300, t: -900 },
      { do: "card", at: "self", effect: "pulse", t: -300 },
    ],
  },
];

function load(): Snippet[] {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(list) ? list.filter((item) => item && typeof item.name === "string" && Array.isArray(item.steps)) : [];
  } catch {
    return [];
  }
}

export const useSnippets = create<{ mine: Snippet[]; save: (snippet: Snippet) => void; remove: (name: string) => void }>((set, get) => {
  const write = (mine: Snippet[]) => {
    set({ mine });
    try {
      localStorage.setItem(KEY, JSON.stringify(mine));
    } catch (error) {
      console.warn("[fx-studio] 조각을 저장하지 못했습니다", error);
    }
  };
  return {
    mine: load(),
    save: (snippet) => write([...get().mine.filter((item) => item.name !== snippet.name), { name: snippet.name, steps: snippet.steps }]),
    remove: (name) => write(get().mine.filter((item) => item.name !== name)),
  };
});

/** 조각을 지금 시점 끝에 붙인다. shift(ms)만큼 모든 단계의 시점을 옮긴다 */
export function pasteSnippet(snippet: Snippet, shift = 0) {
  const { pack, path, setSteps } = useStudio.getState();
  if (!path) return false;
  const now = stepsAt(pack, path) ?? [];
  const added = structuredClone(snippet.steps).map((step) => (shift ? ({ ...step, t: (step.t ?? 0) + shift } as FxStep) : step));
  setSteps([...now, ...added]);
  return true;
}

export function SnippetPanel() {
  const pack = useStudio((s) => s.pack);
  const path = useStudio((s) => s.path);
  const selected = useStudio((s) => s.selected);
  const mine = useSnippets((s) => s.mine);
  const save = useSnippets((s) => s.save);
  const remove = useSnippets((s) => s.remove);
  const [shift, setShift] = useState(0);
  const steps = path && path.kind !== "preset" ? (stepsAt(pack, path) ?? []) : [];
  const usable = !!path && path.kind !== "preset";

  const ask = (list: FxStep[], fallback: string) => {
    if (!list.length) return;
    const name = window.prompt("조각 이름", fallback)?.trim();
    if (!name) return;
    if (BUILTIN_SNIPPETS.some((item) => item.name === name)) {
      window.alert("기본 조각과 같은 이름은 쓸 수 없습니다");
      return;
    }
    if (mine.some((item) => item.name === name) && !window.confirm(`"${name}" 조각을 덮어쓸까요?`)) return;
    save({ name, steps: structuredClone(list) });
  };

  const row = (snippet: Snippet) => (
    <li key={`${snippet.builtin ? "b" : "m"}:${snippet.name}`} className="fxs-snippet">
      <span className="fxs-snippet-name" title={snippet.steps.map((step) => step.do).join(", ")}>
        {snippet.name} <span className="fxs-muted">{snippet.steps.length}</span>
      </span>
      <button type="button" disabled={!usable} onClick={() => pasteSnippet(snippet, shift)} title="지금 시점 끝에 붙인다">
        붙이기
      </button>
      {!snippet.builtin && (
        <button type="button" onClick={() => window.confirm(`"${snippet.name}" 조각을 지울까요?`) && remove(snippet.name)}>
          ×
        </button>
      )}
    </li>
  );

  return (
    <section className="fxs-section">
      <h4>연출 조각</h4>
      <div className="fxs-snippet-tools">
        <button type="button" disabled={!usable || selected == null} onClick={() => selected != null && ask([steps[selected]], "")}>
          고른 단계 저장
        </button>
        <button type="button" disabled={!usable || !steps.length} onClick={() => ask(steps, "")}>
          이 시점 전체 저장
        </button>
        <label className="fxs-inline" title="붙일 때 모든 단계의 시점(t)을 이만큼 옮긴다">
          시점 +
          <input type="number" step={10} value={shift} onChange={(event) => setShift(Number(event.target.value) || 0)} />
        </label>
      </div>
      <ul className="fxs-snippets">
        {mine.map(row)}
        {BUILTIN_SNIPPETS.map(row)}
      </ul>
    </section>
  );
}
