import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import { presetNames } from "../../anim/particles";
import { PACK_SLUGS, fxPacksVersion, loadAllFxPacks, setStudioPack, subscribeFxPacks } from "../../fx/loader";
import type { FxPack, FxStep } from "../../fx/types";
import { usePlay } from "../../store";
import { HOOKS, emptyPack, exportFile, parseFile, stepsAt, useStudio, type TrackPath } from "./doc";
import { hueColor } from "./fields";
import { StepInspector, TargetSettings, Tree } from "./Inspector";
import { board, playHits, playJudged, playSteps, spanOf, stateOn, stopAll, toggleState, type PreviewSetup } from "./preview";
import { KINDS, leadMs, summary, tailMs } from "./schema";
import "./studio.css";

/**
 * 연출 편집기(?fixtures&studio). 픽스처 대전 판 위에서 연출 묶음을 타임라인으로 만들고 바로 재생해 본다.
 * 결과는 연출 묶음 파일(.fxpack.json)로 내보내 Claude에게 넘기면 play/src/fx/packs/에 반영된다. 설명: docs/PLAY_FX_STUDIO.md
 */

const SPEEDS = [0.25, 0.5, 1, 1.5, 2];

function slugOf(character: string) {
  return Object.entries(PACK_SLUGS).find(([name]) => name === character)?.[1] ?? (character.replace(/[^a-z0-9]+/gi, "-").toLowerCase() || "pack");
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function pathLabel(pack: FxPack, path: TrackPath | null): string {
  if (!path) return "편집할 대상을 오른쪽 목록에서 고르세요";
  switch (path.kind) {
    case "card":
      return `${pack.cards?.[path.code]?.name ?? path.code} · ${HOOKS.find((h) => h.hook === path.hook)?.label}`;
    case "state":
      return `상태 ${pack.states?.[path.key]?.name ?? path.key} · 켜질 때`;
    case "attached":
      return `세트 · ${pack.attached?.name ?? ""}`;
    case "move":
      return `이동 규칙 · ${pack.moves?.[path.index]?.name ?? ""}`;
  }
}

export function FxStudio() {
  const pack = useStudio((s) => s.pack);
  const path = useStudio((s) => s.path);
  const selected = useStudio((s) => s.selected);
  const { setPack, addStep, removeStep, duplicateStep, undo, redo, select } = useStudio.getState();
  const envelope = usePlay((s) => s.envelope);
  const packsVersion = useSyncExternalStore(subscribeFxPacks, fxPacksVersion);
  const [packs, setPacks] = useState<FxPack[]>([]);
  const [images, setImages] = useState<string[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    document.body.classList.add("fx-studio-on");
    void loadAllFxPacks().then(setPacks);
    void fetch("/__fx-assets/effects")
      .then((res) => res.json() as Promise<string[]>)
      .then(setImages)
      .catch(() => setImages([]));
    return () => {
      document.body.classList.remove("fx-studio-on", "fx-studio-collapsed");
      setStudioPack(null);
    };
  }, []);

  // 편집 중인 묶음을 실제 재생 경로에도 쓴다(실전처럼 재생·상태 오라)
  useEffect(() => {
    const timer = setTimeout(() => setStudioPack(pack), 150);
    return () => clearTimeout(timer);
  }, [pack]);

  const presets = useMemo(() => presetNames(), [packsVersion, pack.presets]);

  useEffect(() => {
    document.body.classList.toggle("fx-studio-collapsed", collapsed);
    window.dispatchEvent(new Event("resize"));
  }, [collapsed]);

  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(null), 4000);
    return () => clearTimeout(timer);
  }, [message]);

  const importText = (text: string) => {
    try {
      const next = parseFile(text);
      setPack(next);
      setMessage(`불러왔습니다: ${next.character}`);
    } catch (error) {
      setMessage(`불러오지 못했습니다: ${(error as Error).message}`);
    }
  };

  const fileInput = useRef<HTMLInputElement>(null);

  return (
    <div
      className={`fxs ${collapsed ? "is-collapsed" : ""}`}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        const file = event.dataTransfer.files[0];
        if (!file) return;
        event.preventDefault();
        void file.text().then(importText);
      }}
    >
      <aside className="fxs-side" aria-label="연출 편집기">
        <header className="fxs-head">
          <b>Fx Studio</b>
          <button type="button" className="fxs-mini" onClick={() => setCollapsed(!collapsed)} title="접기/펴기">
            {collapsed ? "◀" : "▶"}
          </button>
        </header>
        {!collapsed && (
          <div className="fxs-side-body">
            <section className="fxs-section">
              <div className="fxs-buttons">
                <select
                  value=""
                  onChange={(event) => {
                    const value = event.target.value;
                    if (!value) return;
                    if (value === "__new") {
                      if (confirm("새 묶음을 시작할까요? 지금 묶음은 되돌리기로만 돌아올 수 있습니다.")) setPack(emptyPack());
                      return;
                    }
                    const source = packs.find((p) => p.character === value);
                    if (source) setPack(structuredClone(source));
                  }}
                >
                  <option value="">열기…</option>
                  <option value="__new">새 묶음</option>
                  {packs.map((p) => (
                    <option key={p.character} value={p.character}>
                      {p.character} (지금 게임 묶음)
                    </option>
                  ))}
                </select>
                <button type="button" onClick={() => fileInput.current?.click()}>
                  파일 열기
                </button>
                <button type="button" className="is-primary" onClick={() => download(`${slugOf(pack.character)}.fxpack.json`, exportFile(pack))}>
                  내보내기
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void navigator.clipboard
                      .writeText(exportFile(pack))
                      .then(() => setMessage("클립보드에 복사했습니다"))
                      .catch(() => setMessage("복사하지 못했습니다"))
                  }
                >
                  복사
                </button>
                <input
                  ref={fileInput}
                  type="file"
                  accept=".json,application/json"
                  hidden
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) void file.text().then(importText);
                    event.target.value = "";
                  }}
                />
              </div>
              <label className="fxs-row">
                <span className="fxs-row-label">캐릭터</span>
                <span className="fxs-row-input">
                  <input
                    type="text"
                    value={pack.character}
                    onChange={(event) => useStudio.getState().edit((draft) => void (draft.character = event.target.value))}
                  />
                </span>
                <span className="fxs-clear-gap" />
              </label>
              <label className="fxs-row">
                <span className="fxs-row-label">테마 색</span>
                <span className="fxs-row-input fxs-hue">
                  <input
                    type="range"
                    min={0}
                    max={360}
                    value={pack.theme?.hue ?? 0}
                    onChange={(event) => useStudio.getState().edit((draft) => void (draft.theme = { hue: Number(event.target.value) }))}
                  />
                  <span className="fxs-swatch" style={{ background: hueColor(pack.theme?.hue ?? 0) }}>
                    {pack.theme?.hue ?? 0}
                  </span>
                </span>
                <span className="fxs-clear-gap" />
              </label>
              {message && <p className="fxs-message">{message}</p>}
            </section>
            <Tree />
            <TargetSettings />
            <StepInspector presets={presets} images={images} />
          </div>
        )}
      </aside>
      <Timeline
        pack={pack}
        path={path}
        selected={selected}
        hasBoard={!!envelope?.state?.players}
        onAdd={(step) => addStep(step)}
        onRemove={() => selected != null && removeStep(selected)}
        onDuplicate={() => selected != null && duplicateStep(selected)}
        onUndo={undo}
        onRedo={redo}
        onSelect={select}
        setMessage={setMessage}
      />
    </div>
  );
}

interface TimelineProps {
  pack: FxPack;
  path: TrackPath | null;
  selected: number | null;
  hasBoard: boolean;
  onAdd: (step: FxStep) => void;
  onRemove: () => void;
  onDuplicate: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onSelect: (index: number | null) => void;
  setMessage: (message: string) => void;
}

const LABEL_W = 210;

function Timeline({ pack, path, selected, hasBoard, onAdd, onRemove, onDuplicate, onUndo, onRedo, onSelect, setMessage }: TimelineProps) {
  const steps = stepsAt(pack, path) ?? [];
  const [zoom, setZoom] = useState(0.3); // px / ms
  const [speed, setSpeed] = useState(1);
  const [loop, setLoop] = useState(false);
  const [side, setSide] = useState<"me" | "opp">("me");
  const [fromZone, setFromZone] = useState("list");
  const [toZone, setToZone] = useState("lumen");
  const [hitCount, setHitCount] = useState(3);
  const [playhead, setPlayhead] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ index: number; startX: number; t0: number; t: number } | null>(null);
  const playToken = useRef(0);
  const [, rerender] = useState(0);

  const shown = drag ? steps.map((step, i) => (i === drag.index ? ({ ...step, t: drag.t } as FxStep) : step)) : steps;
  const span = spanOf(shown);
  const origin = Math.floor((span.start - 200) / 100) * 100;
  const end = Math.ceil((span.end + 400) / 100) * 100;
  const x = (ms: number) => (ms - origin) * zoom;
  const width = (end - origin) * zoom;

  const setup = (): PreviewSetup => {
    const attached = path?.kind === "attached" ? pack.attached : undefined;
    const first = attached?.cycle?.[0];
    return { side, fromZone, toZone, hue: attached?.cycle?.length ? first : undefined, monoParticles: attached?.monoParticles };
  };

  /** 단계만 재생하고 재생 위치를 움직인다 */
  const play = () => {
    if (!steps.length) return;
    if (!board()) {
      setMessage("대전 판이 없습니다. 위 픽스처 막대에서 단계를 고르세요");
      return;
    }
    stopAll();
    const token = ++playToken.current;
    const moment = playSteps(steps, setup(), speed);
    const started = performance.now();
    const tick = () => {
      if (token !== playToken.current) return;
      const at = (performance.now() - started) * speed - moment;
      if (at > span.end + 150) {
        if (loop) {
          play();
          return;
        }
        setPlayhead(null);
        return;
      }
      setPlayhead(at);
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };
  const stop = () => {
    playToken.current += 1;
    setPlayhead(null);
    stopAll();
  };

  const playReal = () => {
    if (!path) return;
    if (path.kind === "card" && path.hook === "judged") {
      const problem = playJudged(path.code);
      if (problem) setMessage(problem);
    } else if (path.kind === "card" && path.hook === "hit") {
      const problem = playHits(path.code, hitCount);
      if (problem) setMessage(problem);
    } else if (path.kind === "state") {
      toggleState(path.key);
      rerender((n) => n + 1);
    }
  };
  const realLabel =
    path?.kind === "card" && path.hook === "judged"
      ? "실전 판정"
      : path?.kind === "card" && path.hook === "hit"
        ? "실전 데미지"
        : path?.kind === "state"
          ? stateOn(path.key)
            ? "상태 끄기"
            : "상태 켜기"
          : null;

  // 단축키: Space 재생, Delete 지우기, Ctrl+Z/Y 되돌리기, Ctrl+D 복제
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (target.closest("input, textarea, select")) return;
      if (event.code === "Space") {
        event.preventDefault();
        play();
      } else if ((event.key === "Delete" || event.key === "Backspace") && selected != null) {
        onRemove();
      } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) onRedo();
        else onUndo();
      } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
        event.preventDefault();
        onRedo();
      } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "d" && selected != null) {
        event.preventDefault();
        onDuplicate();
      } else if (event.key === "ArrowUp" && steps.length) {
        onSelect(Math.max(0, (selected ?? 1) - 1));
      } else if (event.key === "ArrowDown" && steps.length) {
        onSelect(Math.min(steps.length - 1, (selected ?? -1) + 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const startDrag = (event: ReactPointerEvent, index: number) => {
    event.preventDefault();
    (event.target as HTMLElement).setPointerCapture(event.pointerId);
    onSelect(index);
    const t0 = steps[index].t ?? 0;
    setDrag({ index, startX: event.clientX, t0, t: t0 });
  };
  const moveDrag = (event: ReactPointerEvent) => {
    if (!drag) return;
    const snap = event.shiftKey ? 50 : event.altKey ? 1 : 10;
    const t = Math.round((drag.t0 + (event.clientX - drag.startX) / zoom) / snap) * snap;
    if (t !== drag.t) setDrag({ ...drag, t });
  };
  const endDrag = () => {
    if (!drag) return;
    if (drag.t !== drag.t0) useStudio.getState().patchStep(drag.index, { t: drag.t === 0 ? undefined : drag.t });
    setDrag(null);
  };

  const ticks = [];
  for (let ms = origin; ms <= end; ms += 100) ticks.push(ms);

  return (
    <section className="fxs-timeline" aria-label="타임라인">
      <div className="fxs-toolbar">
        <button type="button" className="is-primary" disabled={!steps.length || !hasBoard} onClick={play} title="Space">
          ▶ 재생
        </button>
        <button type="button" onClick={stop}>
          ■
        </button>
        {realLabel && (
          <button type="button" disabled={!hasBoard} onClick={playReal} title="가짜 이벤트를 실제 재생기에 넣어 대전 때와 같은 경로로 본다">
            {realLabel}
          </button>
        )}
        {path?.kind === "card" && path.hook === "hit" && (
          <label className="fxs-inline">
            ×<input type="number" min={1} max={12} value={hitCount} onChange={(event) => setHitCount(Math.max(1, Number(event.target.value)))} />
          </label>
        )}
        <label className="fxs-inline">
          <input type="checkbox" checked={loop} onChange={(event) => setLoop(event.target.checked)} />
          반복
        </label>
        <select value={speed} onChange={(event) => setSpeed(Number(event.target.value))} title="재생 배속">
          {SPEEDS.map((value) => (
            <option key={value} value={value}>
              ×{value}
            </option>
          ))}
        </select>
        <select value={side} onChange={(event) => setSide(event.target.value as "me" | "opp")} title="self가 될 쪽">
          <option value="me">내 카드가 쓴다</option>
          <option value="opp">상대 카드가 쓴다</option>
        </select>
        {(path?.kind === "move" || (path?.kind === "card" && path.hook === "moved")) && (
          <span className="fxs-inline" title="미리보기용 떠난·들어간 영역">
            <select value={fromZone} onChange={(event) => setFromZone(event.target.value)}>
              {["list", "hand", "battle", "lumen", "side", "break"].map((z) => (
                <option key={z}>{z}</option>
              ))}
            </select>
            →
            <select value={toZone} onChange={(event) => setToZone(event.target.value)}>
              {["lumen", "battle", "side", "break", "hand", "list"].map((z) => (
                <option key={z}>{z}</option>
              ))}
            </select>
          </span>
        )}
        <span className="fxs-sep" />
        <select
          value=""
          disabled={!path}
          onChange={(event) => {
            const kind = KINDS.find((entry) => entry.kind === event.target.value);
            if (kind) onAdd(kind.make());
          }}
        >
          <option value="">+ 단계 추가</option>
          {KINDS.map((kind) => (
            <option key={kind.kind} value={kind.kind}>
              {kind.label}
            </option>
          ))}
        </select>
        <button type="button" disabled={selected == null} onClick={onDuplicate} title="Ctrl+D">
          복제
        </button>
        <button type="button" disabled={selected == null} onClick={() => selected != null && useStudio.getState().moveStep(selected, -1)}>
          ↑
        </button>
        <button type="button" disabled={selected == null} onClick={() => selected != null && useStudio.getState().moveStep(selected, 1)}>
          ↓
        </button>
        <button type="button" disabled={selected == null} onClick={onRemove} title="Delete">
          지우기
        </button>
        <button type="button" onClick={onUndo} title="Ctrl+Z">
          ↶
        </button>
        <button type="button" onClick={onRedo} title="Ctrl+Y">
          ↷
        </button>
        <label className="fxs-inline" title="확대">
          🔍
          <input type="range" min={0.08} max={1.2} step={0.01} value={zoom} onChange={(event) => setZoom(Number(event.target.value))} />
        </label>
      </div>
      <div className="fxs-track-title">{pathLabel(pack, path)}</div>
      <div className="fxs-tracks">
        <div className="fxs-grid" style={{ width: LABEL_W + width }}>
          <div className="fxs-ruler" style={{ marginLeft: LABEL_W, width }}>
            {ticks.map((ms) => (
              <span key={ms} className={`fxs-tick ${ms % 500 === 0 ? "is-major" : ""} ${ms === 0 ? "is-zero" : ""}`} style={{ left: x(ms) }}>
                {ms % 500 === 0 ? (ms === 0 ? "0 맞는 순간" : `${ms}`) : ""}
              </span>
            ))}
          </div>
          {shown.map((step, index) => {
            const t = step.t ?? 0;
            const lead = leadMs(step);
            const left = x(t - lead);
            const barWidth = Math.max(10, (lead + tailMs(step)) * zoom);
            const hue = (step as { hue?: number }).hue;
            return (
              <div key={index} className={`fxs-lane ${selected === index ? "is-on" : ""}`} onPointerDown={() => onSelect(index)}>
                <span className="fxs-lane-label" style={{ width: LABEL_W }} title={summary(step)}>
                  <span className="fxs-muted">{index + 1}</span> {summary(step)}
                </span>
                <span className="fxs-lane-body" style={{ width }}>
                  <span
                    className={`fxs-bar is-${step.do}`}
                    style={{ left, width: barWidth, ...(hue != null ? { "--bar": hueColor(hue) } : {}) } as CSSProperties}
                    onPointerDown={(event) => {
                      event.stopPropagation();
                      startDrag(event, index);
                    }}
                    onPointerMove={moveDrag}
                    onPointerUp={endDrag}
                    onPointerCancel={endDrag}
                    title={`t=${t}ms${lead ? ` · ${lead}ms 먼저 출발` : ""}${step.hold ? ` · 대기 ${step.hold}ms` : ""}\n끌어서 시점 이동(Shift 50ms, Alt 1ms)`}
                  >
                    {lead > 0 && <span className="fxs-bar-lead" style={{ width: lead * zoom }} />}
                    <span className="fxs-bar-text">{drag?.index === index ? `${t}ms` : step.do}</span>
                  </span>
                  {lead > 0 && <span className="fxs-impact" style={{ left: x(t) }} />}
                  {!!step.hold && <span className="fxs-hold" style={{ left: x(t), width: step.hold * zoom }} />}
                </span>
              </div>
            );
          })}
          {!shown.length && <p className="fxs-note" style={{ marginLeft: LABEL_W }}>{path ? "‘+ 단계 추가’로 첫 단계를 넣으세요." : "오른쪽에서 카드 시점이나 상태를 고르세요."}</p>}
          <span className="fxs-zero" style={{ left: LABEL_W + x(0) }} />
          {playhead != null && <span className="fxs-playhead" style={{ left: LABEL_W + x(playhead) }} />}
        </div>
      </div>
    </section>
  );
}
