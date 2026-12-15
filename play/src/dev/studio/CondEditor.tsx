import { useId, useState, type ReactNode } from "react";
import { usePlay } from "../../store";
import { condSize } from "../../fx/conditions";
import type { Between, FxCond, FxStep } from "../../fx/types";
import { useStudio } from "./doc";
import { boardStateKeys, boardStateOn, condNow, flipBoardState, usePreviewCond } from "./preview";

/**
 * 단계 조건(step.if) 편집. 적은 것이 모두 맞아야 그 단계를 그린다(fx/conditions.ts).
 * 상태 칸의 ● 단추는 지금 보드에서 그 상태를 켜고 끈다(조건 미리보기용, 묶음에는 남지 않는다).
 */

const RESULT_OPTIONS: { value: string; label: string }[] = [
  { value: "hit", label: "히트" },
  { value: "counter", label: "카운터" },
  { value: "guarded", label: "막힘" },
  { value: "opponent_dodge", label: "피해짐" },
  { value: "clash", label: "상쇄" },
  { value: "guard", label: "방어함" },
  { value: "dodge", label: "회피함" },
  { value: "countered", label: "카운터 당함" },
  { value: "grabbed", label: "잡힘" },
  { value: "failed_defense", label: "방어 실패" },
  { value: "failed_attack", label: "공격 실패" },
  { value: "none", label: "대응 없음" },
];

const TYPES = ["공격", "수비", "특수", "필살기", "루멘"];
const POSITIONS = ["상", "중", "하"];

function CRow({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="fxs-row" title={hint}>
      <span className="fxs-row-label">{label}</span>
      <span className="fxs-row-input">{children}</span>
      <span className="fxs-clear-gap" />
    </div>
  );
}

/** 칩 목록 + 더하기 칸 */
function ListField({
  label,
  hint,
  value,
  suggestions,
  onChange,
  board,
}: {
  label: string;
  hint?: string;
  value: string[] | undefined;
  suggestions: string[];
  onChange: (value: string[] | undefined) => void;
  /** 상태 칸이면 그 쪽 보드 상태를 켜고 끄는 단추를 단다 */
  board?: "me" | "opp";
}) {
  const [draft, setDraft] = useState("");
  const [, rerender] = useState(0);
  const list = value ?? [];
  const id = useId();
  const add = () => {
    const items = draft
      .split(",")
      .map((item) => item.trim())
      .filter((item) => item && !list.includes(item));
    if (items.length) onChange([...list, ...items]);
    setDraft("");
  };
  return (
    <CRow label={label} hint={hint}>
      <span className="fxs-chips">
        {list.map((item) => (
          <span key={item} className="fxs-chip">
            {board && (
              <button
                type="button"
                className={`fxs-chip-dot ${boardStateOn(board, item) ? "is-on" : ""}`}
                title="지금 보드에서 켜고 끄기(미리보기용)"
                onClick={() => {
                  flipBoardState(board, item);
                  rerender((n) => n + 1);
                }}
              >
                ●
              </button>
            )}
            {item}
            <button type="button" onClick={() => onChange(list.filter((other) => other !== item).length ? list.filter((other) => other !== item) : undefined)} title="빼기">
              ×
            </button>
          </span>
        ))}
        <input
          type="text"
          list={id}
          value={draft}
          placeholder="더하기"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              add();
            }
          }}
          onBlur={add}
        />
        <datalist id={id}>
          {suggestions
            .filter((item) => !list.includes(item))
            .map((item) => (
              <option key={item} value={item} />
            ))}
        </datalist>
      </span>
    </CRow>
  );
}

function BetweenField({ label, hint, value, onChange }: { label: string; hint?: string; value: Between | undefined; onChange: (value: Between | undefined) => void }) {
  const [lo, hi] = value ?? [null, null];
  const set = (next: Between) => onChange(next[0] == null && next[1] == null ? undefined : next);
  const parse = (text: string) => (text.trim() === "" ? null : Number(text));
  return (
    <CRow label={label} hint={hint}>
      <span className="fxs-pair">
        <input type="number" value={lo ?? ""} placeholder="최소" onChange={(event) => set([parse(event.target.value), hi])} />
        <span>~</span>
        <input type="number" value={hi ?? ""} placeholder="최대" onChange={(event) => set([lo, parse(event.target.value)])} />
      </span>
    </CRow>
  );
}

/** 빈 값을 뺀 조건(아무것도 없으면 undefined) */
function tidy(cond: FxCond): FxCond | undefined {
  const out: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(cond)) {
    if (value == null) continue;
    if (Array.isArray(value) && (value.length === 0 || value.every((item) => item == null))) continue;
    out[key] = value;
  }
  return Object.keys(out).length ? (out as FxCond) : undefined;
}

export function CondEditor({ index, step }: { index: number; step: FxStep }) {
  const patchStep = useStudio((s) => s.patchStep);
  const pack = useStudio((s) => s.pack);
  const side = usePreviewCond((s) => s.side);
  // 보드 상태·판정 결과가 바뀌면 "지금 보드에서" 표시를 다시 그린다
  usePreviewCond((s) => s.result);
  usePlay((s) => s.envelope);
  const cond = step.if ?? {};
  const set = (patch: Partial<FxCond>) => patchStep(index, { if: tidy({ ...cond, ...patch }) });
  const stateKeys = [...new Set([...Object.keys(pack.states ?? {}), ...boardStateKeys()])].sort();
  const cardKeys = Object.entries(pack.cards ?? {}).flatMap(([code, fx]) => [code, fx.name]);
  const size = condSize(step.if);
  const now = size ? condNow(step.if, side) : null;
  const toggleResult = (value: string, on: boolean) => {
    const list = (cond.result ?? []).filter((item) => item !== value);
    set({ result: on ? [...list, value] : list });
  };

  return (
    <details className="fxs-cond" open={size > 0}>
      <summary>
        조건 {size ? `(${size})` : "없음"}
        {now != null && <span className={`fxs-cond-now ${now ? "is-yes" : "is-no"}`}>{now ? "지금 보드: 맞음" : "지금 보드: 안 맞음"}</span>}
      </summary>
      <p className="fxs-note">적은 것이 모두 맞을 때만 이 단계를 그립니다. self = 이 카드를 낸 쪽. 타임라인의 "조건"을 켜면 미리보기에서도 검사합니다.</p>
      <ListField label="이쪽 상태 켜짐" hint="모두 켜져 있어야 한다" value={cond.selfState} suggestions={stateKeys} onChange={(value) => set({ selfState: value })} board={side} />
      <ListField label="이쪽 상태 없음" hint="하나라도 켜져 있으면 안 된다" value={cond.selfNoState} suggestions={stateKeys} onChange={(value) => set({ selfNoState: value })} board={side} />
      <ListField
        label="상대 상태 켜짐"
        value={cond.rivalState}
        suggestions={stateKeys}
        onChange={(value) => set({ rivalState: value })}
        board={side === "me" ? "opp" : "me"}
      />
      <ListField
        label="상대 상태 없음"
        value={cond.rivalNoState}
        suggestions={stateKeys}
        onChange={(value) => set({ rivalNoState: value })}
        board={side === "me" ? "opp" : "me"}
      />
      <ListField label="상대 카드" hint="상대 배틀 카드의 코드(정확히) 또는 이름 일부. 하나라도 맞으면" value={cond.rivalCard} suggestions={cardKeys} onChange={(value) => set({ rivalCard: value })} />
      <ListField label="상대 카드 아님" value={cond.rivalNotCard} suggestions={cardKeys} onChange={(value) => set({ rivalNotCard: value })} />
      <ListField label="상대 카드 분류" hint="카드 type 원문(공격·수비 등)" value={cond.rivalType} suggestions={TYPES} onChange={(value) => set({ rivalType: value })} />
      <ListField label="상대 판정 위치" hint="판정 위치에 이 글자가 들어 있으면" value={cond.rivalPos} suggestions={POSITIONS} onChange={(value) => set({ rivalPos: value })} />
      <ListField label="이 카드 판정 위치" value={cond.selfPos} suggestions={POSITIONS} onChange={(value) => set({ selfPos: value })} />
      <CRow label="판정 결과" hint="판정 연출에서만. 하나라도 맞으면">
        <span className="fxs-checks">
          {RESULT_OPTIONS.map((item) => (
            <label key={item.value} title={item.value}>
              <input type="checkbox" checked={!!cond.result?.includes(item.value)} onChange={(event) => toggleResult(item.value, event.target.checked)} />
              {item.label}
            </label>
          ))}
        </span>
      </CRow>
      <BetweenField label="이쪽 체력" value={cond.selfHp} onChange={(value) => set({ selfHp: value })} />
      <BetweenField label="상대 체력" value={cond.rivalHp} onChange={(value) => set({ rivalHp: value })} />
      <BetweenField label="이쪽 FP" value={cond.selfFp} onChange={(value) => set({ selfFp: value })} />
      <BetweenField label="상대 FP" value={cond.rivalFp} onChange={(value) => set({ rivalFp: value })} />
      <BetweenField label="연타 순번" hint="같은 카드가 연달아 주는 데미지의 몇 번째(0부터)" value={cond.hitIndex} onChange={(value) => set({ hitIndex: value })} />
      <CRow label="화면 쪽" hint="self가 화면 아래(내 쪽)일 때만 / 위(상대 쪽)일 때만">
        <select value={cond.viewer ?? ""} onChange={(event) => set({ viewer: (event.target.value || undefined) as FxCond["viewer"] })}>
          <option value="">상관없음</option>
          <option value="me">내 쪽일 때</option>
          <option value="opp">상대 쪽일 때</option>
        </select>
      </CRow>
      <CRow label="확률(0~1)" hint="이 확률로만 그린다(매번 새로 뽑는다)">
        <input
          type="number"
          min={0}
          max={1}
          step={0.05}
          value={cond.chance ?? ""}
          placeholder="항상"
          onChange={(event) => set({ chance: event.target.value === "" ? undefined : Math.max(0, Math.min(1, Number(event.target.value))) })}
        />
      </CRow>
    </details>
  );
}
