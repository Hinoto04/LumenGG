import { useEffect, useRef, useState, type CSSProperties } from "react";
import { burst, isCommonPreset, setStudioPresets, type Spec, type SpecRgb, type SpecShape } from "../../anim/particles";
import { battleOf } from "../../fx/recipe";
import { useStudio } from "./doc";
import { FieldInput, Row } from "./fields";
import type { Field } from "./schema";

/**
 * 파티클 프리셋 편집기. 프리셋 하나는 층(Spec) 여러 개이고, 층마다 모양·개수·속도·수명·크기·색 등을 정한다.
 * 묶음의 presets에 저장되며, 바꾸면 바로 게임 파티클 엔진에 덮어써진다(공통 프리셋 이름은 못 쓴다).
 */

export const SHAPES: { value: SpecShape; label: string }[] = [
  { value: "glow", label: "빛 덩어리" },
  { value: "spark", label: "불티(꼬리)" },
  { value: "fire", label: "불꽃" },
  { value: "ring", label: "고리" },
  { value: "star", label: "별" },
  { value: "shard", label: "파편" },
  { value: "flake", label: "눈송이" },
  { value: "feather", label: "깃털" },
  { value: "smoke", label: "연기" },
  { value: "dot", label: "점" },
  { value: "note", label: "음표" },
  { value: "heart", label: "하트" },
  { value: "card", label: "카드" },
];

const FIELDS: Field[] = [
  { key: "count", label: "개수", type: "number", min: 1, max: 200, step: 1, hint: "1~2개(섬광·고리)는 줄이지 않는다" },
  { key: "speed", label: "속도(vmin/초)", type: "pair", min: 0, max: 200, step: 1, hint: "최소·최대" },
  { key: "life", label: "수명(초)", type: "pair", min: 0.05, max: 6, step: 0.05, hint: "최소·최대" },
  { key: "size", label: "시작 크기(vmin)", type: "pair", min: 0, max: 40, step: 0.1 },
  { key: "sizeEnd", label: "끝 크기(vmin)", type: "pair", min: 0, max: 40, step: 0.1, hint: "비우면 시작 크기 그대로" },
  { key: "g", label: "중력", type: "number", min: -200, max: 200, step: 1, hint: "+ 아래로, - 떠오름(vmin/초²)" },
  { key: "drag", label: "감속", type: "number", min: 0, max: 12, step: 0.1, hint: "클수록 빨리 멈춘다" },
  { key: "alpha", label: "불투명", type: "number", min: 0, max: 1, step: 0.05 },
  { key: "angle", label: "방향(도)", type: "number", min: -180, max: 180, step: 5, hint: "0 오른쪽, 90 아래, -90 위. 비우면 사방" },
  { key: "spread", label: "퍼짐 각(도)", type: "number", min: 0, max: 360, step: 5, hint: "방향 주위로" },
  { key: "jitter", label: "시작 흩기(vmin)", type: "number", min: 0, max: 30, step: 0.1 },
  { key: "wobble", label: "흔들림", type: "number", min: 0, max: 6, step: 0.05 },
  { key: "spin", label: "회전", type: "number", min: 0, max: 30, step: 0.5 },
  { key: "trail", label: "꼬리", type: "number", min: 0, max: 1, step: 0.01, hint: "불티(spark) 꼬리 길이" },
  { key: "stagger", label: "늦게 나오기(초)", type: "number", min: 0, max: 3, step: 0.01 },
  { key: "implode", label: "모여들기", type: "bool", hint: "바깥에서 출발해 가운데로" },
];

const toHex = (rgb: SpecRgb) => `#${rgb.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("")}`;
const fromHex = (hex: string): SpecRgb => [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];

export const newLayer = (): Spec => ({
  shape: "glow",
  count: 14,
  speed: [10, 30],
  life: [0.4, 0.8],
  size: [1, 2],
  sizeEnd: [0.2, 0.4],
  colors: [[[255, 255, 255], [120, 200, 255]]],
  drag: 2,
});

/** 묶음 프리셋의 층 목록을 고친다 */
export function editLayers(name: string, recipe: (layers: Spec[]) => Spec[] | void) {
  useStudio.getState().edit((draft) => {
    const layers = draft.presets?.[name];
    if (!layers) return;
    const result = recipe(layers);
    if (result) draft.presets![name] = result;
  });
}

function ColorPairs({ colors, onChange }: { colors: [SpecRgb, SpecRgb][]; onChange: (colors: [SpecRgb, SpecRgb][]) => void }) {
  return (
    <div className="fxs-colors">
      {colors.map(([from, to], i) => (
        <span key={i} className="fxs-color-pair" title="시작 색 → 끝 색(수명 동안 바뀐다). 알갱이마다 한 쌍을 무작위로 고른다">
          <input type="color" value={toHex(from)} onChange={(event) => onChange(colors.map((pair, j) => (j === i ? [fromHex(event.target.value), pair[1]] : pair)))} />
          <span className="fxs-color-ramp" style={{ background: `linear-gradient(90deg, ${toHex(from)}, ${toHex(to)})` }} />
          <input type="color" value={toHex(to)} onChange={(event) => onChange(colors.map((pair, j) => (j === i ? [pair[0], fromHex(event.target.value)] : pair)))} />
          <button type="button" className="fxs-mini" disabled={colors.length <= 1} onClick={() => onChange(colors.filter((_, j) => j !== i))}>
            ×
          </button>
        </span>
      ))}
      <button type="button" className="fxs-ghost" onClick={() => onChange([...colors, structuredClone(colors[colors.length - 1] ?? [[255, 255, 255], [255, 255, 255]])])}>
        + 색 쌍
      </button>
    </div>
  );
}

/** 오른쪽 패널: 고른 층의 속성 */
export function LayerInspector({ name }: { name: string }) {
  const layers = useStudio((s) => s.pack.presets?.[name]);
  const selected = useStudio((s) => s.selected);
  if (!layers) return null;
  const layer = selected == null ? undefined : layers[selected];
  const common = isCommonPreset(name);
  return (
    <>
      <section className="fxs-section">
        <h4>프리셋 {name}</h4>
        {common && <p className="fxs-message">공통 프리셋과 이름이 같아 게임에서는 무시됩니다. 이름을 바꾸세요.</p>}
        <p className="fxs-note">층마다 한 번에 뿜는 알갱이 묶음이다. 아래 타임라인에서 층을 고르고 ‘터뜨리기’로 본다. 크기·속도 단위 vmin은 화면 짧은 변의 1%.</p>
      </section>
      {!layer || selected == null ? (
        <p className="fxs-note">층을 고르면 속성을 고칩니다.</p>
      ) : (
        <section className="fxs-section">
          <h4>{selected + 1}층</h4>
          <Row label="모양">
            <select value={layer.shape} onChange={(event) => editLayers(name, (list) => void (list[selected].shape = event.target.value as SpecShape))}>
              {SHAPES.map((shape) => (
                <option key={shape.value} value={shape.value}>
                  {shape.label} ({shape.value})
                </option>
              ))}
            </select>
          </Row>
          <span className="fxs-label">색(시작 → 끝)</span>
          <ColorPairs colors={layer.colors} onChange={(colors) => editLayers(name, (list) => void (list[selected].colors = colors))} />
          {FIELDS.map((field) => (
            <FieldInput
              key={field.key}
              field={field}
              value={(layer as unknown as Record<string, unknown>)[field.key]}
              presets={[]}
              images={[]}
              onChange={(value) =>
                editLayers(name, (list) => {
                  const target = list[selected] as unknown as Record<string, unknown>;
                  // 개수·속도·수명·크기는 꼭 있어야 한다
                  if (value === undefined && ["count", "speed", "life", "size"].includes(field.key)) return;
                  if (value === undefined || value === false) delete target[field.key];
                  else target[field.key] = value;
                })
              }
            />
          ))}
        </section>
      )}
    </>
  );
}

const ANCHOR_LABEL = { target: "상대 카드", self: "내 카드", center: "화면 가운데" } as const;

/** 아래: 층 목록(수명 막대)과 터뜨리기 */
export function PresetTimeline({ name, setMessage }: { name: string; setMessage: (message: string) => void }) {
  const layers = useStudio((s) => s.pack.presets?.[name]) ?? [];
  const selected = useStudio((s) => s.selected);
  const select = useStudio((s) => s.select);
  const [where, setWhere] = useState<keyof typeof ANCHOR_LABEL>("target");
  const [scale, setScale] = useState(1);
  const [amount, setAmount] = useState(1);
  const [hue, setHue] = useState<number | undefined>(undefined);
  const [repeat, setRepeat] = useState(0);
  const [solo, setSolo] = useState(false);
  const fire = useRef<() => void>(() => undefined);

  fire.current = () => {
    const rect = where === "center" ? null : battleOf(where === "self" ? "me" : "opp");
    const x = rect ? rect.left + rect.width / 2 : window.innerWidth / 2;
    const y = rect ? rect.top + rect.height / 2 : window.innerHeight / 2;
    if (where !== "center" && !rect) {
      setMessage("배틀 카드가 없습니다. 픽스처 단계를 고르세요");
      return;
    }
    if (solo && selected != null && layers[selected]) {
      // 고른 층만: 임시 이름으로 한 층짜리 프리셋을 만들어 터뜨린다
      setStudioPresets({ __studio_solo: [layers[selected]] });
      burst("__studio_solo", x, y, { scale, amount, hue });
      return;
    }
    burst(name, x, y, { scale, amount, hue });
  };

  // Space 터뜨리기, Ctrl+Z/Y 되돌리기
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.target as HTMLElement).closest("input, textarea, select")) return;
      if (event.code === "Space") {
        event.preventDefault();
        fire.current();
      } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) useStudio.getState().redo();
        else useStudio.getState().undo();
      } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
        event.preventDefault();
        useStudio.getState().redo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!repeat) return;
    const timer = setInterval(() => fire.current(), repeat);
    return () => clearInterval(timer);
  }, [repeat]);

  const maxLife = Math.max(1, ...layers.map((layer) => (layer.stagger ?? 0) + layer.life[1]));
  const W = 520;
  const px = (s: number) => (s / maxLife) * W;

  return (
    <>
      <div className="fxs-toolbar">
        <button type="button" className="is-primary" onClick={() => fire.current()} title="Space">
          ✸ 터뜨리기
        </button>
        <select value={repeat} onChange={(event) => setRepeat(Number(event.target.value))} title="계속 터뜨리기">
          <option value={0}>한 번</option>
          <option value={600}>0.6초마다</option>
          <option value={1200}>1.2초마다</option>
          <option value={2000}>2초마다</option>
        </select>
        <select value={where} onChange={(event) => setWhere(event.target.value as keyof typeof ANCHOR_LABEL)}>
          {Object.entries(ANCHOR_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <label className="fxs-inline" title="크기 배율(단계의 scale)">
          크기
          <input type="number" min={0.1} max={5} step={0.1} value={scale} onChange={(event) => setScale(Number(event.target.value) || 1)} />
        </label>
        <label className="fxs-inline" title="개수 배율(단계의 amount)">
          개수
          <input type="number" min={0.1} max={5} step={0.1} value={amount} onChange={(event) => setAmount(Number(event.target.value) || 1)} />
        </label>
        <label className="fxs-inline" title="색상각으로 물들이기(단계의 hue). 비우면 원래 색">
          색
          <input type="number" min={0} max={360} step={5} value={hue ?? ""} placeholder="원색" onChange={(event) => setHue(event.target.value === "" ? undefined : Number(event.target.value))} />
        </label>
        <label className="fxs-inline">
          <input type="checkbox" checked={solo} onChange={(event) => setSolo(event.target.checked)} />
          고른 층만
        </label>
        <span className="fxs-sep" />
        <button
          type="button"
          onClick={() => {
            editLayers(name, (list) => void list.push(newLayer()));
            select(layers.length);
          }}
        >
          + 층 추가
        </button>
        <button type="button" disabled={selected == null} onClick={() => selected != null && editLayers(name, (list) => void list.splice(selected + 1, 0, structuredClone(list[selected])))}>
          복제
        </button>
        <button
          type="button"
          disabled={selected == null || layers.length <= 1}
          onClick={() => {
            if (selected == null) return;
            editLayers(name, (list) => void list.splice(selected, 1));
            select(Math.max(0, selected - 1));
          }}
        >
          지우기
        </button>
        <button type="button" onClick={() => useStudio.getState().undo()} title="Ctrl+Z">
          ↶
        </button>
        <button type="button" onClick={() => useStudio.getState().redo()} title="Ctrl+Y">
          ↷
        </button>
      </div>
      <div className="fxs-track-title">프리셋 {name} · 층 {layers.length}개</div>
      <div className="fxs-tracks">
        <div className="fxs-grid" style={{ width: 210 + W + 40 }}>
          <div className="fxs-ruler" style={{ marginLeft: 210, width: W + 40 }}>
            {Array.from({ length: Math.floor(maxLife * 10) + 1 }, (_, i) => i / 10).map((s) => (
              <span key={s} className={`fxs-tick ${Math.round(s * 10) % 5 === 0 ? "is-major" : ""}`} style={{ left: px(s) }}>
                {Math.round(s * 10) % 5 === 0 ? `${s.toFixed(1)}초` : ""}
              </span>
            ))}
          </div>
          {layers.map((layer, i) => {
            const start = layer.stagger ?? 0;
            const color = layer.colors[0] ? toHex(layer.colors[0][0]) : "#fff";
            return (
              <div key={i} className={`fxs-lane ${selected === i ? "is-on" : ""}`} onPointerDown={() => select(i)}>
                <span className="fxs-lane-label" style={{ width: 210 }}>
                  <span className="fxs-muted">{i + 1}</span> {SHAPES.find((shape) => shape.value === layer.shape)?.label ?? layer.shape} × {layer.count}
                </span>
                <span className="fxs-lane-body" style={{ width: W + 40 }}>
                  <span
                    className="fxs-bar"
                    style={{ left: px(0), width: Math.max(6, px(start + layer.life[1])), "--bar": color } as CSSProperties}
                    title={`수명 ${layer.life[0]}~${layer.life[1]}초${start ? ` · 0~${start}초 사이에 늦게 나옴` : ""}`}
                  >
                    {start > 0 && <span className="fxs-bar-lead" style={{ width: px(start) }} />}
                    <span className="fxs-life-min" style={{ left: px(start + layer.life[0]) }} />
                  </span>
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}
