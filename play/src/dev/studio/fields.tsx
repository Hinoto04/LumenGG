import { useEffect, useState, type ReactNode } from "react";
import { effectUrl } from "../../anim/boardFx";
import { ANCHORS, type Field } from "./schema";

/** 연출 편집기 입력 칸들. 값을 비우면(기본값) 키가 단계에서 빠진다 */

export function Row({ label, hint, children, onClear }: { label: string; hint?: string; children: ReactNode; onClear?: () => void }) {
  return (
    <label className="fxs-row" title={hint}>
      <span className="fxs-row-label">{label}</span>
      <span className="fxs-row-input">{children}</span>
      {onClear ? (
        <button type="button" className="fxs-clear" onClick={onClear} title="기본값으로">
          ×
        </button>
      ) : (
        <span className="fxs-clear-gap" />
      )}
    </label>
  );
}

function NumberInput({ value, min, max, step, onChange }: { value: number | undefined; min: number; max: number; step: number; onChange: (value: number) => void }) {
  return (
    <span className="fxs-number">
      <input type="range" min={min} max={max} step={step} value={value ?? min} className={value == null ? "is-default" : ""} onChange={(event) => onChange(Number(event.target.value))} />
      <input type="number" step={step} value={value ?? ""} placeholder="기본" onChange={(event) => event.target.value !== "" && onChange(Number(event.target.value))} />
    </span>
  );
}

export function hueColor(hue: number) {
  return `hsl(${hue} 90% 60%)`;
}

export function FieldInput({ field, value, onChange, presets, images }: { field: Field; value: unknown; onChange: (value: unknown) => void; presets: string[]; images: string[] }) {
  const clear = value === undefined ? undefined : () => onChange(undefined);
  switch (field.type) {
    case "number":
      return (
        <Row label={field.label} hint={field.hint} onClear={clear}>
          <NumberInput value={typeof value === "number" ? value : undefined} min={field.min} max={field.max} step={field.step} onChange={onChange} />
        </Row>
      );
    case "range": {
      const isRange = Array.isArray(value);
      const pair = isRange ? (value as [number, number]) : undefined;
      return (
        <Row label={field.label} hint={field.hint ?? "무작위를 켜면 두 값 사이에서 고른다"} onClear={clear}>
          {pair ? (
            <span className="fxs-pair">
              <input type="number" step={field.step} value={pair[0]} onChange={(event) => onChange([Number(event.target.value), pair[1]])} />
              <span>~</span>
              <input type="number" step={field.step} value={pair[1]} onChange={(event) => onChange([pair[0], Number(event.target.value)])} />
            </span>
          ) : (
            <NumberInput value={typeof value === "number" ? value : undefined} min={field.min} max={field.max} step={field.step} onChange={onChange} />
          )}
          <button
            type="button"
            className={`fxs-mini ${isRange ? "is-on" : ""}`}
            title="무작위 범위"
            onClick={() => {
              const base = typeof value === "number" ? value : pair ? pair[0] : (field.min + field.max) / 2;
              onChange(isRange ? base : [base, base]);
            }}
          >
            ⇆
          </button>
        </Row>
      );
    }
    case "pair": {
      const pair = Array.isArray(value) ? (value as [number, number]) : undefined;
      return (
        <Row label={field.label} hint={field.hint} onClear={clear}>
          <span className="fxs-pair">
            <input type="number" step={field.step} value={pair?.[0] ?? ""} placeholder="0" onChange={(event) => onChange([Number(event.target.value), pair?.[1] ?? 0])} />
            <span>·</span>
            <input type="number" step={field.step} value={pair?.[1] ?? ""} placeholder="0" onChange={(event) => onChange([pair?.[0] ?? 0, Number(event.target.value)])} />
          </span>
        </Row>
      );
    }
    case "hue": {
      const hue = typeof value === "number" ? value : undefined;
      return (
        <Row label={field.label} hint={field.hint ?? "비우면 프리셋·그림 원래 색"} onClear={clear}>
          <span className="fxs-hue">
            <input type="range" min={0} max={360} step={1} value={hue ?? 0} className={hue == null ? "is-default" : ""} onChange={(event) => onChange(Number(event.target.value))} />
            <span className="fxs-swatch" style={{ background: hue == null ? "transparent" : hueColor(hue) }}>
              {hue ?? "원색"}
            </span>
          </span>
        </Row>
      );
    }
    case "bool":
      return (
        <Row label={field.label} hint={field.hint} onClear={clear}>
          <input type="checkbox" checked={value === true} onChange={(event) => onChange(event.target.checked)} />
          {value === undefined && <span className="fxs-muted">기본</span>}
        </Row>
      );
    case "anchor":
      return (
        <Row label={field.label} hint={field.hint} onClear={field.optional ? clear : undefined}>
          <select value={String(value ?? "")} onChange={(event) => onChange(event.target.value || undefined)}>
            {field.optional && <option value="">(없음)</option>}
            {ANCHORS.filter((anchor) => field.sky || anchor.value !== "sky").map((anchor) => (
              <option key={anchor.value} value={anchor.value}>
                {anchor.label}
              </option>
            ))}
          </select>
        </Row>
      );
    case "preset": {
      const current = value === null ? "__none" : String(value ?? "");
      const known = presets.includes(current) || current === "" || current === "__none";
      return (
        <Row label={field.label} hint={field.hint} onClear={field.optional ? clear : undefined}>
          <select value={current} onChange={(event) => onChange(event.target.value === "__none" ? null : event.target.value || undefined)}>
            {field.optional && <option value="">(기본)</option>}
            {field.nullable && <option value="__none">(없음)</option>}
            {!known && <option value={current}>{current} (없는 프리셋)</option>}
            {presets.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </Row>
      );
    }
    case "image": {
      const current = String(value ?? "");
      return (
        <Row label={field.label} hint={field.hint ?? "play/public/effects/<이름>.webp"}>
          <select value={current} onChange={(event) => onChange(event.target.value)}>
            {!images.includes(current) && <option value={current}>{current || "(고르기)"}</option>}
            {images.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
          {current && images.includes(current) && <img className="fxs-thumb" src={effectUrl(current)} alt="" />}
        </Row>
      );
    }
    case "select":
      return (
        <Row label={field.label} hint={field.hint}>
          <select value={String(value ?? "")} onChange={(event) => onChange(event.target.value)}>
            {field.options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </Row>
      );
  }
}

/** JSON을 직접 고치는 칸. 올바른 JSON일 때만 반영한다 */
export function JsonBox({ value, onChange, rows = 6 }: { value: unknown; onChange: (value: unknown) => void; rows?: number }) {
  const text = value === undefined ? "" : JSON.stringify(value, null, 2);
  const [draft, setDraft] = useState(text);
  const [bad, setBad] = useState(false);
  useEffect(() => {
    setDraft(text);
    setBad(false);
  }, [text]);
  return (
    <textarea
      className={`fxs-json ${bad ? "is-bad" : ""}`}
      rows={rows}
      spellCheck={false}
      value={draft}
      onChange={(event) => {
        setDraft(event.target.value);
        try {
          if (event.target.value.trim()) JSON.parse(event.target.value);
          setBad(false);
        } catch {
          setBad(true);
        }
      }}
      onBlur={() => {
        if (bad || draft === text) return;
        onChange(draft.trim() ? JSON.parse(draft) : undefined);
      }}
    />
  );
}

/** 글자 입력. 칸을 벗어날 때 반영한다 */
export function TextInput({ value, onCommit, placeholder }: { value: string; onCommit: (value: string) => void; placeholder?: string }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  return (
    <input
      type="text"
      value={draft}
      placeholder={placeholder}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={() => draft !== value && onCommit(draft)}
      onKeyDown={(event) => event.key === "Enter" && (event.target as HTMLInputElement).blur()}
    />
  );
}
