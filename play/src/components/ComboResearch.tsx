import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { ZONE_LABELS } from "../labels";
import { accountGet, accountPost } from "../net/account";
import { postJson } from "../net/http";
import { currentTarget } from "../net/live";
import type { ZoneName } from "../protocol";
import { t } from "../i18n";
import { ComboExport } from "./ComboExport";

/**
 * 콤보 루트 연구(battlelog/combo_research.py).
 * - 훈련장 판정에서 끝난 콤보마다 루트 초안(시동기·캐치·콤보 카드, 쓴 속도, 발동한 효과)과
 *   콤보 시작 때의 조건(HP·FP·카드 영역·카운터/토큰·상태)을 서버가 뽑아 준다.
 * - 조건 범위를 고치고 이름·비고를 붙여 저장한다. 공개한 루트는 누구나 본다(로비 훈련장 탭).
 * - 카드 조건은 카드 이름 또는 카드 조건(속도·판정 위치·종류·키워드)으로 본다.
 * - 효과로 카드를 고른 선택 중 루트에 안 쓰이는 대상은 "AI가 고름"(free)이다. 눌러서 고정/해제한다.
 */

export type StepKind = "starter" | "catch" | "combo" | "effect";

export interface RouteStep {
  kind: StepKind;
  code: string;
  name: string;
  speed: number | null;
  speed_chosen: boolean;
  damage: number | null;
  effects: { label: string; ability_id?: string }[];
  choices: RouteChoice[];
}

export interface RouteChoice {
  prompt: string;
  selected: string[];
  /** 카드를 고른 선택 */
  cards?: boolean;
  /** 콤보와 상관없는 대상: 루트의 필수 사항이 아니고 AI가 그때 고른다 */
  free?: boolean;
}

export interface RangeCondition {
  value: number;
  min: number;
  max: number;
  limit: number;
  /** 막대 왼쪽 끝(FP는 음수). 없으면 0 */
  floor?: number;
}

export interface CardTraits {
  speed: number | null;
  positions: string[];
  type: string;
  keywords: string[];
}

export interface CardRule {
  /** null: 속도 무관 */
  speed_min: number | null;
  speed_max: number | null;
  positions: string[];
  types: string[];
  keywords: string[];
}

export interface CardCondition {
  code: string;
  name: string;
  role: "route" | "effect";
  zone: string;
  zones: string[];
  enabled?: boolean;
  /** 카드 이름으로 볼지, 카드 조건(rule)으로 볼지. 없으면 이름 */
  match?: "name" | "rule";
  traits?: CardTraits;
  rule?: CardRule;
  rule_text?: string;
}

export interface CounterCondition {
  key: string;
  label: string;
  kind: "counter" | "token";
  value: number;
  min: number;
  /** null: 무한 */
  max: number | null;
  /** 효과가 정한 최대치. 있으면 막대가 거기까지만이고 무한이 없다 */
  limit?: number | null;
  enabled?: boolean;
}

export interface StateCondition {
  key: string;
  label: string;
  value: boolean;
  require: "on" | "off" | "any";
}

export interface ComboConditions {
  hp: RangeCondition;
  fp: RangeCondition;
  starter: { code: string; name: string } | null;
  cards: CardCondition[];
  counters: CounterCondition[];
  states: StateCondition[];
}

export interface ComboDraft {
  number: number;
  side: "p1" | "p2";
  character: { id: number; name: string };
  route: RouteStep[];
  damage: number;
  conditions: ComboConditions;
  title: string;
}

export interface SavedComboRoute {
  id: number;
  name: string;
  note: string;
  character: { id: number; name: string };
  route: RouteStep[];
  conditions: ComboConditions;
  /** 시동기를 포함한 데미지 */
  damage: number;
  /** 예전에 저장한 루트: 시동기 데미지를 몰라 카드에 적힌 값을 더했다 */
  damage_estimated?: boolean;
  visibility: "public" | "private";
  author: string;
  release_version: string;
  created_at: string | null;
  updated_at: string | null;
  can_edit: boolean;
}

/** 카드 조건에 고를 수 있는 영역 */
const CONDITION_ZONES: ZoneName[] = ["hand", "list", "side", "lumen", "break", "battle", "ultimate"];
/** 카운터·토큰 범위 막대의 끝(그 다음 칸이 무한) */
const COUNT_LIMIT = 19;
const SPEED_LIMIT = 20;
const POSITIONS = ["상단", "중단", "하단"];
const CARD_TYPES = ["공격", "수비", "특수"];

/** combo_book의 카드 조건 글과 같은 꼴(예: "9~11속도 중단 공격 #그랩") */
export function describeRule(rule: CardRule): string {
  const parts: string[] = [];
  if (rule.speed_min != null && rule.speed_min === rule.speed_max) parts.push(`${rule.speed_min}속도`);
  else if (rule.speed_min != null || rule.speed_max != null) parts.push(`${rule.speed_min ?? ""}~${rule.speed_max ?? ""}속도`);
  parts.push(...rule.positions, ...rule.types, ...rule.keywords.map((keyword) => `#${keyword}`));
  return parts.join(" ") || "아무 카드";
}

function defaultRule(traits: CardTraits | undefined): CardRule {
  return {
    speed_min: traits?.speed ?? null,
    speed_max: traits?.speed ?? null,
    positions: [...(traits?.positions ?? [])],
    types: traits?.type ? [traits.type] : [],
    keywords: [],
  };
}

function toggled(list: string[], item: string, on: boolean, order: string[]): string[] {
  const set = new Set(list);
  if (on) set.add(item);
  else set.delete(item);
  return order.filter((value) => set.has(value)).concat([...set].filter((value) => !order.includes(value)));
}

/** 사이트 필터처럼 눌러서 켜고 끄는 칩. ``recorded``는 기록된 값 표시 */
function FilterChip({
  label,
  checked,
  recorded = false,
  disabled = false,
  onChange,
}: {
  label: string;
  checked: boolean;
  recorded?: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}) {
  const classes = ["combo-chip", checked && "is-on", recorded && "is-recorded"].filter(Boolean).join(" ");
  return (
    <label className={classes}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(event) => onChange(event.target.checked)} />
      {label}
    </label>
  );
}

function routeDamage(route: SavedComboRoute): string {
  return t("데미지 {n}", { n: route.damage_estimated ? t("약 {n}", { n: route.damage }) : route.damage });
}

const STEP_LABELS: Record<StepKind, string> = {
  starter: t("시동기"),
  catch: t("캐치"),
  combo: t("콤보"),
  effect: t("효과"),
};

const STATE_REQUIRE_LABELS: Record<StateCondition["require"], string> = {
  on: t("켜짐"),
  off: t("꺼짐"),
  any: t("무관"),
};

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

// ---------------------------------------------------------------------------
// 루트 보기

export function RouteSteps({
  route,
  onToggleChoice,
}: {
  route: RouteStep[];
  /** 주면 카드 선택의 "AI가 고름"을 눌러 바꿀 수 있다 */
  onToggleChoice?: (stepIndex: number, choiceIndex: number) => void;
}) {
  return (
    <ol className="combo-route">
      {route.map((step, index) => (
        <li key={index} className={`combo-step is-${step.kind}`}>
          <div className="combo-step-head">
            <span className="combo-step-kind">{STEP_LABELS[step.kind]}</span>
            <strong>{step.name}</strong>
            {step.speed != null && (
              <span
                className={step.speed_chosen ? "combo-speed is-chosen" : "combo-speed"}
                title={step.speed_chosen ? t("효과로 고른 속도") : undefined}
              >
                {t("{n}속도", { n: step.speed })}
                {step.speed_chosen && ` · ${t("선택")}`}
              </span>
            )}
            {step.damage != null && <span className="muted">{t("데미지 {n}", { n: step.damage })}</span>}
          </div>
          {step.effects.length > 0 && (
            <ul className="combo-effects">
              {step.effects.map((effect, i) => (
                <li key={i}>{effect.label}</li>
              ))}
            </ul>
          )}
          {step.choices.length > 0 && (
            <ul className="combo-choices">
              {step.choices.map((choice, i) => (
                <li key={i} className={choice.free ? "is-free" : undefined}>
                  <span className="muted">{choice.prompt}</span> → <span className="combo-choice-selected">{choice.selected.join(", ")}</span>
                  {choice.cards && (
                    <button
                      type="button"
                      className={choice.free ? "combo-free-toggle is-free" : "combo-free-toggle"}
                      disabled={!onToggleChoice}
                      title={
                        choice.free
                          ? t("콤보와 상관없는 대상이라 AI가 그때 고릅니다. 누르면 이 카드로 고정합니다.")
                          : t("이 카드를 고르는 것이 루트의 조건입니다. 누르면 AI가 고르게 합니다.")
                      }
                      onClick={() => onToggleChoice?.(index, i)}
                    >
                      {choice.free ? t("AI가 고름") : t("고정")}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ol>
  );
}

// ---------------------------------------------------------------------------
// 범위 막대

/**
 * 최소·최대 두 손잡이 막대. ``infinite``면 막대 끝 다음 칸이 무한(최대 null)이다.
 */
export function RangeBar({
  label,
  min,
  max,
  limit,
  floor = 0,
  step = 1,
  infinite = false,
  recorded,
  disabled = false,
  onChange,
}: {
  label: string;
  min: number;
  max: number | null;
  limit: number;
  floor?: number;
  step?: number;
  infinite?: boolean;
  recorded?: number;
  disabled?: boolean;
  onChange: (min: number, max: number | null) => void;
}) {
  const top = infinite ? limit + step : limit;
  const maxValue = max == null ? top : max;
  const show = (value: number | null) => (value == null || (infinite && value > limit) ? "∞" : String(value));
  const percent = (value: number) => (top > floor ? ((value - floor) / (top - floor)) * 100 : 0);
  return (
    <div className={disabled ? "range-bar is-disabled" : "range-bar"}>
      <div className="range-bar-head">
        <span>{label}</span>
        <span className="range-bar-value">
          {show(min)} ~ {show(max)}
          {recorded != null && <span className="muted"> · {t("기록 {n}", { n: recorded })}</span>}
        </span>
      </div>
      <div
        className="range-bar-track"
        style={
          {
            "--from": `${percent(min)}%`,
            "--to": `${percent(maxValue)}%`,
          } as React.CSSProperties
        }
      >
        <input
          type="range"
          aria-label={t("{label} 최소", { label })}
          min={floor}
          max={top}
          step={step}
          value={min}
          disabled={disabled}
          onChange={(event) => {
            // 최소를 최대 위로 올리면 최대도 함께 올린다(두 손잡이가 겹쳐도 어느 쪽으로든 움직이게).
            const value = Math.min(Number(event.target.value), infinite ? limit : top);
            onChange(value, max != null && value > max ? value : max);
          }}
        />
        <input
          type="range"
          aria-label={t("{label} 최대", { label })}
          min={floor}
          max={top}
          step={step}
          value={maxValue}
          disabled={disabled}
          onChange={(event) => {
            // 최대를 최소 아래로 내리면 최소도 함께 내린다.
            const value = Number(event.target.value);
            const next = infinite && value > limit ? null : value;
            onChange(next != null && next < min ? next : min, next);
          }}
        />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 조건 고치기

export function ConditionsEditor({
  value,
  onChange,
  readOnly = false,
}: {
  value: ComboConditions;
  onChange: (next: ComboConditions) => void;
  readOnly?: boolean;
}) {
  const update = (change: (draft: ComboConditions) => void) => {
    const next = clone(value);
    change(next);
    onChange(next);
  };
  return (
    <div className="combo-conditions">
      <section className="combo-condition-group">
        <h4>{t("콤보 시작 때")}</h4>
        {value.starter && (
          <p className="combo-starter">
            <span className="combo-step-kind">{STEP_LABELS.starter}</span> {value.starter.name}
          </p>
        )}
        <RangeBar
          label={t("내 체력")}
          min={value.hp.min}
          max={value.hp.max}
          limit={value.hp.limit}
          floor={value.hp.floor ?? 0}
          step={50}
          recorded={value.hp.value}
          disabled={readOnly}
          onChange={(min, max) => update((draft) => Object.assign(draft.hp, { min, max: max ?? draft.hp.limit }))}
        />
        <RangeBar
          label="FP"
          min={value.fp.min}
          max={value.fp.max}
          limit={value.fp.limit}
          floor={value.fp.floor ?? 0}
          recorded={value.fp.value}
          disabled={readOnly}
          onChange={(min, max) => update((draft) => Object.assign(draft.fp, { min, max: max ?? draft.fp.limit }))}
        />
      </section>

      {value.cards.length > 0 && (
        <section className="combo-condition-group">
          <h4>{t("카드 위치")}</h4>
          <p className="muted combo-hint">
            {t("콤보(캐치) 시작 때 카드가 있던 영역입니다. 다른 영역도 체크하면 그 영역에 있어도 이 루트를 씁니다.")}
          </p>
          {value.cards.map((card, index) => {
            const enabled = card.enabled !== false;
            const match = card.match ?? "name";
            const rule = card.rule ?? defaultRule(card.traits);
            const setRule = (change: (rule: CardRule) => void) =>
              update((draft) => {
                const next = clone(draft.cards[index].rule ?? defaultRule(draft.cards[index].traits));
                change(next);
                draft.cards[index].rule = next;
              });
            const off = readOnly || !enabled;
            return (
              <div key={`${card.code}-${index}`} className={enabled ? "combo-card-condition" : "combo-card-condition is-off"}>
                <div className="combo-card-condition-head">
                  <label className="combo-condition-name">
                    <input
                      type="checkbox"
                      className="combo-big-check"
                      checked={enabled}
                      disabled={readOnly}
                      onChange={(event) => update((draft) => (draft.cards[index].enabled = event.target.checked))}
                    />
                    <strong>{card.name}</strong>
                    <span className="muted"> · {card.role === "effect" ? t("효과 발동") : t("루트")}</span>
                  </label>
                  <div className="combo-segment" role="radiogroup" aria-label={t("카드 보기")}>
                    {(["name", "rule"] as const).map((mode) => (
                      <button
                        key={mode}
                        type="button"
                        role="radio"
                        aria-checked={match === mode}
                        className={match === mode ? "is-active" : ""}
                        disabled={off}
                        onClick={() =>
                          update((draft) => {
                            draft.cards[index].match = mode;
                            if (mode === "rule" && !draft.cards[index].rule) draft.cards[index].rule = defaultRule(draft.cards[index].traits);
                          })
                        }
                      >
                        {mode === "name" ? t("카드 이름") : t("카드 조건")}
                      </button>
                    ))}
                  </div>
                </div>
                {match === "rule" && (
                  <div className="combo-rule">
                    <p className="combo-rule-text">{describeRule(rule)}</p>
                    <div className="combo-chip-row">
                      <span className="combo-chip-label">{t("속도")}</span>
                      <FilterChip
                        label={t("속도 조건")}
                        checked={rule.speed_min != null || rule.speed_max != null}
                        disabled={off}
                        onChange={(on) =>
                          setRule((next) => {
                            const speed = card.traits?.speed;
                            next.speed_min = on ? (speed ?? 1) : null;
                            next.speed_max = on ? (speed ?? SPEED_LIMIT) : null;
                          })
                        }
                      />
                    </div>
                    {(rule.speed_min != null || rule.speed_max != null) && (
                      <RangeBar
                        label={t("속도")}
                        min={rule.speed_min ?? 0}
                        max={rule.speed_max ?? SPEED_LIMIT}
                        limit={SPEED_LIMIT}
                        recorded={card.traits?.speed ?? undefined}
                        disabled={off}
                        onChange={(min, max) =>
                          setRule((next) => {
                            next.speed_min = min;
                            next.speed_max = max ?? SPEED_LIMIT;
                          })
                        }
                      />
                    )}
                    <div className="combo-chip-row">
                      <span className="combo-chip-label">{t("판정 위치")}</span>
                      {POSITIONS.map((pos) => (
                        <FilterChip
                          key={pos}
                          label={t(pos)}
                          checked={rule.positions.includes(pos)}
                          recorded={card.traits?.positions.includes(pos)}
                          disabled={off}
                          onChange={(on) => setRule((next) => (next.positions = toggled(next.positions, pos, on, POSITIONS)))}
                        />
                      ))}
                    </div>
                    <div className="combo-chip-row">
                      <span className="combo-chip-label">{t("종류")}</span>
                      {CARD_TYPES.map((kind) => (
                        <FilterChip
                          key={kind}
                          label={t(kind)}
                          checked={rule.types.includes(kind)}
                          recorded={card.traits?.type === kind}
                          disabled={off}
                          onChange={(on) => setRule((next) => (next.types = toggled(next.types, kind, on, CARD_TYPES)))}
                        />
                      ))}
                    </div>
                    {(card.traits?.keywords.length ?? 0) > 0 && (
                      <div className="combo-chip-row">
                        <span className="combo-chip-label">{t("키워드")}</span>
                        {card.traits!.keywords.map((keyword) => (
                          <FilterChip
                            key={keyword}
                            label={keyword}
                            checked={rule.keywords.includes(keyword)}
                            disabled={off}
                            onChange={(on) =>
                              setRule((next) => (next.keywords = toggled(next.keywords, keyword, on, card.traits!.keywords)))
                            }
                          />
                        ))}
                      </div>
                    )}
                  </div>
                )}
                <div className="combo-chip-row">
                  <span className="combo-chip-label">{t("영역")}</span>
                  {CONDITION_ZONES.map((zone) => (
                    <FilterChip
                      key={zone}
                      label={ZONE_LABELS[zone]}
                      checked={card.zones.includes(zone)}
                      recorded={zone === card.zone}
                      disabled={off}
                      onChange={(on) => update((draft) => (draft.cards[index].zones = toggled(draft.cards[index].zones, zone, on, CONDITION_ZONES)))}
                    />
                  ))}
                </div>
              </div>
            );
          })}
        </section>
      )}

      {value.counters.length > 0 && (
        <section className="combo-condition-group">
          <h4>{t("카운터·토큰")}</h4>
          {value.counters.map((counter, index) => {
            const enabled = counter.enabled !== false;
            return (
              <div key={counter.key} className={enabled ? "combo-counter-condition" : "combo-counter-condition is-off"}>
                <label className="combo-condition-name">
                  <input
                    type="checkbox"
                    className="combo-big-check"
                    checked={enabled}
                    disabled={readOnly}
                    onChange={(event) => update((draft) => (draft.counters[index].enabled = event.target.checked))}
                  />
                  {counter.kind === "token" ? t("토큰") : t("카운터")}
                </label>
                <RangeBar
                  label={counter.label}
                  min={counter.min}
                  max={counter.max}
                  limit={counter.limit ?? COUNT_LIMIT}
                  infinite={counter.limit == null}
                  recorded={counter.value}
                  disabled={readOnly || !enabled}
                  onChange={(min, max) => update((draft) => Object.assign(draft.counters[index], { min, max }))}
                />
              </div>
            );
          })}
        </section>
      )}

      {value.states.length > 0 && (
        <section className="combo-condition-group">
          <h4>{t("상태")}</h4>
          {value.states.map((state, index) => (
            <div key={state.key} className="combo-state-condition">
              <span>
                {state.label}{" "}
                <span className="muted">
                  · {t("기록")} {state.value ? t("켜짐") : t("꺼짐")}
                </span>
              </span>
              <div className="combo-segment" role="radiogroup" aria-label={state.label}>
                {(["on", "off", "any"] as const).map((require) => (
                  <button
                    key={require}
                    type="button"
                    role="radio"
                    aria-checked={state.require === require}
                    className={state.require === require ? "is-active" : ""}
                    disabled={readOnly}
                    onClick={() => update((draft) => (draft.states[index].require = require))}
                  >
                    {STATE_REQUIRE_LABELS[require]}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 저장 양식

interface EditorValue {
  name: string;
  note: string;
  visibility: "public" | "private";
  route: RouteStep[];
  conditions: ComboConditions;
}

function ComboEditor({
  heading,
  character,
  damage,
  initial,
  saving,
  error,
  onSave,
  onCancel,
  onDelete,
  onExport,
}: {
  heading: string;
  character: { id: number; name: string };
  /** 시동기를 포함한 데미지 글 */
  damage: string;
  initial: EditorValue;
  saving: boolean;
  error: string | null;
  onSave: (value: EditorValue) => void;
  onCancel: () => void;
  onDelete?: () => void;
  /** 저장한 루트를 글로 내보낸다. 고치는 중이면 저장 전 내용이라 막는다. */
  onExport?: () => void;
}) {
  const [opened] = useState<EditorValue>(() => clone(initial));
  const [value, setValue] = useState<EditorValue>(opened);
  return (
    <div className="combo-editor">
      <div className="combo-editor-head">
        <button type="button" className="btn-ghost" onClick={onCancel}>
          ← {t("목록")}
        </button>
        <h3>{heading}</h3>
        <span className="muted">
          {character.name} · {damage}
        </span>
        {onExport && (
          <button type="button" className="btn-ghost combo-export-open" disabled={value !== opened} onClick={onExport}>
            {t("글로 내보내기")}
          </button>
        )}
      </div>
      <div className="combo-editor-body">
        <div className="combo-editor-col">
          <h4>{t("콤보 루트")}</h4>
          <RouteSteps
            route={value.route}
            onToggleChoice={(stepIndex, choiceIndex) => {
              const route = clone(value.route);
              const choice = route[stepIndex].choices[choiceIndex];
              choice.free = !choice.free;
              setValue({ ...value, route });
            }}
          />
          {value.route.some((step) => step.choices.some((choice) => choice.cards)) && (
            <p className="muted combo-hint">
              {t("효과로 고른 카드가 콤보에 쓰이지 않으면 \"AI가 고름\"으로 둡니다. 그 대상은 루트의 조건이 아니고 AI가 그때 고릅니다.")}
            </p>
          )}
        </div>
        <div className="combo-editor-col">
          <label className="combo-field">
            {t("이름")}
            <input value={value.name} maxLength={80} onChange={(event) => setValue({ ...value, name: event.target.value })} />
          </label>
          <h4>{t("조건")}</h4>
          <ConditionsEditor value={value.conditions} onChange={(conditions) => setValue({ ...value, conditions })} />
          <label className="combo-field">
            {t("비고")}
            <textarea
              rows={3}
              maxLength={2000}
              value={value.note}
              placeholder={t("왜 이 루트인지, 주의할 점, 근거(Q&A 번호 등)")}
              onChange={(event) => setValue({ ...value, note: event.target.value })}
            />
          </label>
          <div className="combo-editor-actions">
            <label className="combo-visibility">
              <input
                type="checkbox"
                checked={value.visibility === "public"}
                onChange={(event) =>
                  setValue({
                    ...value,
                    visibility: event.target.checked ? "public" : "private",
                  })
                }
              />
              {t("공개(다른 사람도 볼 수 있음)")}
            </label>
            {onDelete && (
              <button type="button" className="btn-ghost combo-delete" disabled={saving} onClick={onDelete}>
                {t("지우기")}
              </button>
            )}
            <button type="button" className="btn-primary" disabled={saving || !value.name.trim()} onClick={() => onSave(value)}>
              {saving ? t("저장하는 중…") : t("저장")}
            </button>
          </div>
          {error && <p className="lobby-error">{error}</p>}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 저장한 루트 목록(로비 훈련장 탭, 훈련장 시트)

function RouteCard({ route, picked, onOpen }: { route: SavedComboRoute; picked?: boolean; onOpen: () => void }) {
  return (
    <li>
      <button
        type="button"
        className={picked ? "combo-route-card is-picked" : "combo-route-card"}
        aria-pressed={picked}
        onClick={onOpen}
      >
        <span className="combo-route-card-title">
          <strong>{route.name}</strong>
          {route.visibility === "private" && <span className="combo-badge">{t("비공개")}</span>}
        </span>
        <span className="muted">
          {route.character.name} · {routeDamage(route)} · {route.author}
        </span>
        <span className="combo-route-line">
          {route.route
            .filter((step) => step.kind !== "effect")
            .map((step) => (step.speed != null ? `${step.name}(${step.speed})` : step.name))
            .join(" → ")}
        </span>
      </button>
    </li>
  );
}

export function ComboLibrary({ characterIds, loginRequired = false }: { characterIds?: number[]; loginRequired?: boolean }) {
  const [routes, setRoutes] = useState<SavedComboRoute[] | null>(null);
  const [mine, setMine] = useState(false);
  const [query, setQuery] = useState("");
  const [character, setCharacter] = useState<string>("");
  const [open, setOpen] = useState<SavedComboRoute | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  /** 글로 내보낼 루트를 고르는 중이면 고른 순서대로. null이면 고르는 중이 아니다 */
  const [picked, setPicked] = useState<number[] | null>(null);
  const [exporting, setExporting] = useState<number[] | null>(null);

  useEffect(() => {
    const params = new URLSearchParams();
    if (mine) params.set("mine", "1");
    if (query.trim()) params.set("q", query.trim());
    if (character) params.set("character", character);
    let alive = true;
    accountGet<{ routes: SavedComboRoute[] }>(`/battlelog/play/api/combo-routes/?${params}`)
      .then((data) => alive && setRoutes(data.routes))
      .catch(() => alive && setRoutes([]));
    return () => {
      alive = false;
    };
  }, [mine, query, character, reload]);

  const shown = useMemo(
    () => (routes ?? []).filter((route) => !characterIds?.length || characterIds.includes(route.character.id)),
    [routes, characterIds],
  );
  const characters = useMemo(() => {
    const seen = new Map<number, string>();
    for (const route of routes ?? []) seen.set(route.character.id, route.character.name);
    return [...seen.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [routes]);

  if (exporting) {
    return <ComboExport ids={exporting} onClose={() => setExporting(null)} />;
  }

  if (open) {
    const route = open;
    const finish = () => {
      setOpen(null);
      setReload((n) => n + 1);
    };
    const send = async (body: Record<string, unknown>) => {
      setSaving(true);
      setError(null);
      try {
        await accountPost(`/battlelog/play/api/combo-routes/${route.id}/`, body);
        finish();
      } catch (exception) {
        setError((exception as Error).message);
      } finally {
        setSaving(false);
      }
    };
    if (!route.can_edit) {
      return (
        <div className="combo-editor">
          <div className="combo-editor-head">
            <button type="button" className="btn-ghost" onClick={() => setOpen(null)}>
              ← {t("목록")}
            </button>
            <h3>{route.name}</h3>
            <span className="muted">
              {route.character.name} · {routeDamage(route)} · {route.author}
            </span>
            <button type="button" className="btn-ghost combo-export-open" onClick={() => setExporting([route.id])}>
              {t("글로 내보내기")}
            </button>
          </div>
          <div className="combo-editor-body">
            <div className="combo-editor-col">
              <h4>{t("콤보 루트")}</h4>
              <RouteSteps route={route.route} />
            </div>
            <div className="combo-editor-col">
              <h4>{t("조건")}</h4>
              <ConditionsEditor value={route.conditions} onChange={() => undefined} readOnly />
              {route.note && (
                <>
                  <h4>{t("비고")}</h4>
                  <p className="combo-note">{route.note}</p>
                </>
              )}
            </div>
          </div>
        </div>
      );
    }
    return (
      <ComboEditor
        heading={route.name}
        character={route.character}
        damage={routeDamage(route)}
        initial={{
          name: route.name,
          note: route.note,
          visibility: route.visibility,
          route: route.route,
          conditions: route.conditions,
        }}
        saving={saving}
        error={error}
        onCancel={() => setOpen(null)}
        onExport={() => setExporting([route.id])}
        onSave={(value) => send({ ...value })}
        onDelete={() => {
          if (window.confirm(t("이 콤보 루트를 지울까요? 되돌릴 수 없습니다."))) void send({ delete: true });
        }}
      />
    );
  }

  return (
    <div className="combo-library">
      <div className="combo-library-filters">
        <input
          className="combo-search"
          placeholder={t("이름·비고·캐릭터 검색")}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        {!characterIds?.length && (
          <select value={character} onChange={(event) => setCharacter(event.target.value)} aria-label={t("캐릭터")}>
            <option value="">{t("모든 캐릭터")}</option>
            {characters.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        )}
        <label className="combo-visibility">
          <input type="checkbox" checked={mine} disabled={loginRequired} onChange={(event) => setMine(event.target.checked)} />
          {t("내 루트만")}
        </label>
        <button type="button" className="btn-ghost" onClick={() => setPicked(picked ? null : [])}>
          {picked ? t("고르기 취소") : t("여러 개 내보내기")}
        </button>
        {picked && (
          <button type="button" className="btn-primary" disabled={!picked.length} onClick={() => setExporting(picked)}>
            {t("{n}개 내보내기", { n: picked.length })}
          </button>
        )}
      </div>
      {routes == null ? (
        <p className="muted">{t("불러오는 중…")}</p>
      ) : shown.length === 0 ? (
        <p className="muted">{t("저장된 콤보 루트가 없습니다.")}</p>
      ) : (
        <ul className="combo-route-list">
          {shown.map((route) => (
            <RouteCard
              key={route.id}
              route={route}
              picked={picked?.includes(route.id)}
              onOpen={() => {
                if (!picked) setOpen(route);
                else if (picked.includes(route.id)) setPicked(picked.filter((id) => id !== route.id));
                else if (picked.length < 20) setPicked([...picked, route.id]);
              }}
            />
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 훈련장 시트

type SheetTab = "drafts" | "saved";

export function ComboResearchSheet({ open, onClose, characterIds }: { open: boolean; onClose: () => void; characterIds: number[] }) {
  const [tab, setTab] = useState<SheetTab>("drafts");
  const [drafts, setDrafts] = useState<ComboDraft[] | null>(null);
  const [release, setRelease] = useState("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editing, setEditing] = useState<ComboDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedNumbers, setSavedNumbers] = useState<number[]>([]);

  useEffect(() => {
    if (!open) return;
    const target = currentTarget();
    if (!target || !target.seat) return;
    setDrafts(null);
    setLoadError(null);
    postJson<{ drafts: ComboDraft[]; release_version: string }>(
      `/battlelog/play/api/combo-research/${encodeURIComponent(target.view)}/drafts/`,
      { seat: target.seat, seat_token: target.token },
    )
      .then((data) => {
        setDrafts(data.drafts);
        setRelease(data.release_version);
      })
      .catch((exception) => setLoadError((exception as Error).message));
  }, [open]);

  const save = async (draft: ComboDraft, value: EditorValue) => {
    setSaving(true);
    setSaveError(null);
    try {
      await accountPost("/battlelog/play/api/combo-routes/", {
        ...value,
        character: draft.character,
        damage: draft.damage,
        release_version: release,
      });
      setSavedNumbers((numbers) => [...numbers, draft.number]);
      setEditing(null);
    } catch (exception) {
      setSaveError((exception as Error).message);
    } finally {
      setSaving(false);
    }
  };

  // 대전판 조작 줄 안에서 열지만, 손패·더미 위로 뜨도록 문서 맨 위에 그린다.
  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div className="overlay combo-overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div
            className="zone-sheet combo-sheet"
            initial={{ y: "100%" }}
            animate={{ y: 0 }}
            exit={{ y: "100%" }}
            transition={{ type: "spring", stiffness: 380, damping: 36 }}
            onClick={(event) => event.stopPropagation()}
          >
            <header>
              <h2>{t("콤보 루트 연구")}</h2>
              <div className="combo-tabs" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === "drafts"}
                  className={tab === "drafts" ? "is-active" : ""}
                  onClick={() => setTab("drafts")}
                >
                  {t("이번 판정의 콤보")}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === "saved"}
                  className={tab === "saved" ? "is-active" : ""}
                  onClick={() => setTab("saved")}
                >
                  {t("저장한 루트")}
                </button>
              </div>
              <button type="button" className="btn-ghost" onClick={onClose}>
                {t("닫기")}
              </button>
            </header>
            {tab === "saved" ? (
              <ComboLibrary characterIds={characterIds} />
            ) : editing ? (
              <ComboEditor
                key={editing.number}
                heading={t("새 콤보 루트")}
                character={editing.character}
                damage={t("데미지 {n}", { n: editing.damage })}
                initial={{
                  name: editing.title,
                  note: "",
                  visibility: "public",
                  route: editing.route,
                  conditions: editing.conditions,
                }}
                saving={saving}
                error={saveError}
                onCancel={() => setEditing(null)}
                onSave={(value) => void save(editing, value)}
              />
            ) : loadError ? (
              <p className="lobby-error">{loadError}</p>
            ) : drafts == null ? (
              <p className="muted">{t("불러오는 중…")}</p>
            ) : drafts.length === 0 ? (
              <p className="muted">{t("아직 끝난 콤보가 없습니다. 자동 판정에서 콤보를 마치면 여기에 기록됩니다.")}</p>
            ) : (
              <>
                <p className="muted">{t("판정에서 끝난 콤보입니다. 골라서 조건을 다듬고 저장하세요.")}</p>
                <ul className="combo-route-list">
                  {[...drafts].reverse().map((draft) => (
                    <li key={draft.number}>
                      <button type="button" className="combo-route-card" onClick={() => setEditing(draft)}>
                        <span className="combo-route-card-title">
                          <strong>
                            {draft.character.name} · {t("콤보 {n}", { n: draft.number })}
                          </strong>
                          {savedNumbers.includes(draft.number) && <span className="combo-badge is-saved">{t("저장함")}</span>}
                        </span>
                        <span className="muted">{t("데미지 {n}", { n: draft.damage })}</span>
                        <span className="combo-route-line">
                          {draft.route
                            .filter((step) => step.kind !== "effect")
                            .map((step) => (step.speed != null ? `${step.name}(${step.speed})` : step.name))
                            .join(" → ")}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
