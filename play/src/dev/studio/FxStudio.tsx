import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import { presetNames } from "../../anim/particles";
import { PACK_SLUGS, fxPacksVersion, loadAllFxPacks, setStudioPack, subscribeFxPacks } from "../../fx/loader";
import type { FxPack, FxStep } from "../../fx/types";
import { usePlay } from "../../store";
import { HOOKS, emptyPack, exportFile, imageNames, parseFile, stepsAt, useStudio, type TrackPath } from "./doc";
import { hueColor } from "./fields";
import { setEffectImageOverrides } from "../../anim/boardFx";
import { assetName, isImageFile, sizeKb, toWebp } from "./assets";
import { StepInspector, TargetSettings, Tree } from "./Inspector";
import { PresetTimeline } from "./PresetEditor";
import { SnippetPanel } from "./Snippets";
import { board, playHits, playJudged, playSteps, RESULTS, spanOf, stateOn, stopAll, toggleState, usePreviewCond, type PreviewSetup } from "./preview";
import { KINDS, leadMs, summary, tailMs } from "./schema";
import "./studio.css";

/**
 * 연출 편집기(?fixtures&studio). 픽스처 대전 판 위에서 연출 묶음을 타임라인으로 만들고 바로 재생해 본다.
 * 결과는 연출 묶음 파일(.fxpack.json)로 내보내 Claude에게 넘기면 play/src/fx/packs/에 반영된다. 설명: docs/PLAY_FX_STUDIO.md
 */

const SPEEDS = [0.1, 0.25, 0.5, 1, 1.5, 2];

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
    case "preset":
      return `프리셋 ${path.name}`;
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
  const assets = useStudio((s) => s.assets);
  const allImages = useMemo(() => [...Object.keys(assets).sort(), ...images.filter((name) => !(name in assets))], [assets, images]);
  // 직접 넣은 그림을 실제 그리기 경로(effectUrl)에서 쓰게 한다
  useEffect(() => setEffectImageOverrides(assets), [assets]);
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
      setEffectImageOverrides({});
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
      setPack(next.pack);
      for (const [name, url] of Object.entries(next.assets)) useStudio.getState().setAsset(name, url);
      const count = Object.keys(next.assets).length;
      setMessage(`불러왔습니다: ${next.pack.character}${count ? ` (그림 ${count}개)` : ""}`);
    } catch (error) {
      setMessage(`불러오지 못했습니다: ${(error as Error).message}`);
    }
  };

  /** 그림 파일들을 webp로 바꿔 넣는다 */
  const addImages = async (files: File[]) => {
    const added: string[] = [];
    for (const file of files.filter(isImageFile)) {
      const taken = new Set([...images, ...Object.keys(useStudio.getState().assets)]);
      const name = assetName(file.name, taken);
      try {
        useStudio.getState().setAsset(name, await toWebp(file));
        added.push(name);
      } catch {
        setMessage(`${file.name}을(를) 읽지 못했습니다`);
      }
    }
    if (added.length) setMessage(`그림을 넣었습니다: ${added.join(", ")}`);
  };

  const fileInput = useRef<HTMLInputElement>(null);

  return (
    <div
      className={`fxs ${collapsed ? "is-collapsed" : ""}`}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        const files = [...event.dataTransfer.files];
        if (!files.length) return;
        event.preventDefault();
        if (files.some(isImageFile)) void addImages(files);
        else void files[0].text().then(importText);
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
                <button type="button" className="is-primary" onClick={() => download(`${slugOf(pack.character)}.fxpack.json`, exportFile(pack, assets))}>
                  내보내기
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void navigator.clipboard
                      .writeText(exportFile(pack, assets))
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
            <AssetPanel images={images} onAdd={(files) => void addImages(files)} />
            <Tree />
            <TargetSettings />
            <StepInspector presets={presets} images={allImages} />
            <SnippetPanel />
          </div>
        )}
      </aside>
      {path?.kind === "preset" ? (
        <section className="fxs-timeline" aria-label="프리셋 층">
          <PresetTimeline name={path.name} setMessage={setMessage} />
        </section>
      ) : (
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
      )}
    </div>
  );
}

/** 직접 넣은 그림 목록 */
function AssetPanel({ images, onAdd }: { images: string[]; onAdd: (files: File[]) => void }) {
  const assets = useStudio((s) => s.assets);
  const pack = useStudio((s) => s.pack);
  const input = useRef<HTMLInputElement>(null);
  const used = useMemo(() => imageNames(pack), [pack]);
  const entries = Object.entries(assets);
  return (
    <section className="fxs-section">
      <div className="fxs-card-head">
        <b className="fxs-group">내 그림</b>
        <button type="button" onClick={() => input.current?.click()}>
          그림 넣기
        </button>
      </div>
      <input
        ref={input}
        type="file"
        accept="image/png,image/webp,image/jpeg,image/gif"
        multiple
        hidden
        onChange={(event) => {
          onAdd([...(event.target.files ?? [])]);
          event.target.value = "";
        }}
      />
      {!entries.length && <p className="fxs-note">PNG·WebP를 여기로 끌어 놓거나 ‘그림 넣기’로 고른다. 투명 배경 그림이 좋고, 검은 바탕 빛 그림은 클립의 ‘검은 바탕 빛 그림’을 켠다.</p>}
      <div className="fxs-assets">
        {entries.map(([name, url]) => (
          <figure key={name} className={`fxs-asset ${used.has(name) ? "" : "is-unused"}`} title={`${name} · ${sizeKb(url)}KB${used.has(name) ? "" : " · 아직 안 씀(내보내기에 빠진다)"}`}>
            <img src={url} alt="" />
            <figcaption>{name}</figcaption>
            <button
              type="button"
              className="fxs-mini"
              onClick={() => {
                const next = prompt("새 이름(영문 소문자·숫자·_)", name)?.trim();
                if (!next || next === name || !/^[a-z0-9_]+$/.test(next) || next in assets || images.includes(next)) return;
                const store = useStudio.getState();
                store.setAsset(next, url);
                store.setAsset(name, null);
                // 이 그림을 부르던 단계도 새 이름으로
                store.edit((draft) => {
                  const text = JSON.stringify(draft).split(`"name":"${name}"`).join(`"name":"${next}"`);
                  Object.assign(draft, JSON.parse(text));
                });
              }}
              title="이름 바꾸기"
            >
              ✎
            </button>
            <button type="button" className="fxs-mini" onClick={() => confirm(`${name} 그림을 지울까요?`) && useStudio.getState().setAsset(name, null)} title="지우기">
              ×
            </button>
          </figure>
        ))}
      </div>
    </section>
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
  const [fromZone, setFromZone] = useState("list");
  const [toZone, setToZone] = useState("lumen");
  const [hitCount, setHitCount] = useState(3);
  const [playhead, setPlayhead] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ index: number; startX: number; t0: number; t: number } | null>(null);
  const [keyDrag, setKeyDrag] = useState<{ index: number; key: number; startX: number; at0: number; at: number } | null>(null);
  const selectedKey = useStudio((s) => s.selectedKey);
  const condApply = usePreviewCond((s) => s.apply);
  const condResult = usePreviewCond((s) => s.result);
  const setCond = usePreviewCond((s) => s.set);
  const side = usePreviewCond((s) => s.side);
  const setSide = (value: "me" | "opp") => setCond({ side: value });
  const playToken = useRef(0);
  const [, rerender] = useState(0);

  let shown = drag ? steps.map((step, i) => (i === drag.index ? ({ ...step, t: drag.t } as FxStep) : step)) : steps;
  if (keyDrag) {
    shown = shown.map((step, i) =>
      i === keyDrag.index && step.do === "clip" ? { ...step, keys: step.keys.map((key, j) => (j === keyDrag.key ? { ...key, at: keyDrag.at } : key)) } : step,
    );
  }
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
      const problem = playJudged(path.code, condResult);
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

  const startKeyDrag = (event: ReactPointerEvent, index: number, key: number, at: number) => {
    event.preventDefault();
    event.stopPropagation();
    (event.target as HTMLElement).setPointerCapture(event.pointerId);
    onSelect(index);
    useStudio.getState().selectKey(key);
    setKeyDrag({ index, key, startX: event.clientX, at0: at, at });
  };
  const moveKeyDrag = (event: ReactPointerEvent) => {
    if (!keyDrag) return;
    const snap = event.shiftKey ? 50 : event.altKey ? 1 : 10;
    const at = Math.max(0, Math.round((keyDrag.at0 + (event.clientX - keyDrag.startX) / zoom) / snap) * snap);
    if (at !== keyDrag.at) setKeyDrag({ ...keyDrag, at });
  };
  const endKeyDrag = () => {
    if (!keyDrag) return;
    const step = steps[keyDrag.index];
    if (keyDrag.at !== keyDrag.at0 && step?.do === "clip") {
      useStudio.getState().patchStep(keyDrag.index, { keys: step.keys.map((key, j) => (j === keyDrag.key ? { ...key, at: keyDrag.at } : key)) });
    }
    setKeyDrag(null);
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
        <label className="fxs-inline" title="켜면 단계 조건(if)을 지금 보드와 고른 판정 결과로 검사한다. 끄면 조건과 상관없이 모두 그린다">
          <input type="checkbox" checked={condApply} onChange={(event) => setCond({ apply: event.target.checked })} />
          조건
        </label>
        <select value={condResult} onChange={(event) => setCond({ result: event.target.value })} title="가정할 내 판정 결과(조건 검사와 실전 판정에 쓴다)">
          {RESULTS.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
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
                  <span className="fxs-muted">{index + 1}</span> {step.if && <span className="fxs-if" title="조건이 있는 단계">조건</span>} {summary(step)}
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
                    <span className="fxs-bar-text">{drag?.index === index ? `${t}ms` : keyDrag?.index === index ? `${keyDrag.at}ms` : step.do}</span>
                  </span>
                  {lead > 0 && <span className="fxs-impact" style={{ left: x(t) }} />}
                  {!!step.hold && <span className="fxs-hold" style={{ left: x(t), width: step.hold * zoom }} />}
                  {step.do === "clip" &&
                    step.keys.map((key, k) => (
                      <span
                        key={k}
                        className={`fxs-key ${selected === index && selectedKey === k ? "is-on" : ""}`}
                        style={{ left: x(t + key.at) }}
                        title={`키 ${k + 1} · ${key.at}ms\n끌어서 시점 이동`}
                        onPointerDown={(event) => startKeyDrag(event, index, k, key.at)}
                        onPointerMove={moveKeyDrag}
                        onPointerUp={endKeyDrag}
                        onPointerCancel={endKeyDrag}
                      />
                    ))}
                  {step.do === "clip" &&
                    (step.bursts ?? []).map((pop, k) => <span key={`b${k}`} className="fxs-pop" style={{ left: x(t + pop.at) }} title={`파티클 ${pop.preset} · ${pop.at}ms`} />)}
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
