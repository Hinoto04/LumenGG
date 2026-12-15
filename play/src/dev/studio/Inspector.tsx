import { useState } from "react";
import type { CardFx, ClipStep, FxPack, FxStep, MoveMatch } from "../../fx/types";
import { aspectOf } from "./assets";
import { effectUrl } from "../../anim/boardFx";
import { ClipEditor } from "./ClipEditor";
import { CondEditor } from "./CondEditor";
import { LayerInspector, newLayer } from "./PresetEditor";
import { isCommonPreset, presetNames, presetSpecs } from "../../anim/particles";
import { HOOKS, newCard, samePath, stepsAt, useStudio, type CardHook, type TrackPath } from "./doc";
import { FieldInput, JsonBox, Row, TextInput } from "./fields";
import { fieldsOf, kindOf } from "./schema";

/** 오른쪽 패널: 묶음 안 목록(카드·상태·세트·이동), 고른 대상의 설정, 고른 단계의 속성 */

const ZONES = ["", "list", "hand", "battle", "lumen", "side", "break", "ultimate", "passive", "character"];

function ZoneSelect({ value, onChange }: { value: string | undefined; onChange: (value: string | undefined) => void }) {
  return (
    <select value={value ?? ""} onChange={(event) => onChange(event.target.value || undefined)}>
      {ZONES.map((zone) => (
        <option key={zone} value={zone}>
          {zone || "(아무 곳)"}
        </option>
      ))}
    </select>
  );
}

function MatchFields({ match, patch }: { match: MoveMatch; patch: (patch: Partial<MoveMatch>) => void }) {
  return (
    <>
      <Row label="떠난 영역">
        <ZoneSelect value={match.from} onChange={(from) => patch({ from })} />
      </Row>
      <Row label="들어간 영역">
        <ZoneSelect value={match.to} onChange={(to) => patch({ to })} />
      </Row>
      <Row label="들어간 영역이 아님">
        <ZoneSelect value={match.notTo} onChange={(notTo) => patch({ notTo })} />
      </Row>
      <Row label="상대 쪽으로 옮겨질 때만">
        <input type="checkbox" checked={!!match.crossSide} onChange={(event) => patch({ crossSide: event.target.checked || undefined })} />
      </Row>
      <Row label="도착한 뒤에">
        <input type="checkbox" checked={!!match.afterLanding} onChange={(event) => patch({ afterLanding: event.target.checked || undefined })} />
      </Row>
    </>
  );
}

/** 객체에서 undefined 값을 지운다 */
function assignClean<T extends object>(target: T, patch: Partial<T>) {
  for (const [key, value] of Object.entries(patch)) {
    if (value === undefined) delete (target as Record<string, unknown>)[key];
    else (target as Record<string, unknown>)[key] = value;
  }
}

export function Tree() {
  const pack = useStudio((s) => s.pack);
  const path = useStudio((s) => s.path);
  const open = useStudio((s) => s.open);
  const edit = useStudio((s) => s.edit);
  const [code, setCode] = useState("");
  const [stateKey, setStateKey] = useState("");

  const item = (target: TrackPath, label: string, count: number | undefined, onDelete?: () => void) => (
    <div key={JSON.stringify(target)} className={`fxs-item ${samePath(path, target) ? "is-on" : ""}`}>
      <button type="button" onClick={() => open(target)}>
        {label} <span className="fxs-muted">{count ?? 0}</span>
      </button>
      {onDelete && (
        <button type="button" className="fxs-mini" title="지우기" onClick={() => confirm(`${label}을(를) 지울까요?`) && onDelete()}>
          ×
        </button>
      )}
    </div>
  );

  const addCard = () => {
    const key = code.trim().toUpperCase();
    if (!key) return;
    if (pack.cards?.[key]) {
      open({ kind: "card", code: key, hook: "judged" });
      return;
    }
    edit((draft) => {
      draft.cards = { ...(draft.cards ?? {}), [key]: newCard(key) };
    });
    open({ kind: "card", code: key, hook: "judged" });
    setCode("");
  };

  return (
    <div className="fxs-tree">
      <b className="fxs-group">카드</b>
      {Object.entries(pack.cards ?? {}).map(([cardCode, fx]) => (
        <div key={cardCode} className="fxs-card">
          <div className="fxs-card-head">
            <span>
              {fx.name} <span className="fxs-muted">{cardCode}</span>
            </span>
            <button
              type="button"
              className="fxs-mini"
              title="카드 지우기"
              onClick={() =>
                confirm(`${fx.name} 카드 연출을 지울까요?`) &&
                edit((draft) => {
                  delete draft.cards![cardCode];
                })
              }
            >
              ×
            </button>
          </div>
          {HOOKS.filter(({ hook }) => fx[hook]).map(({ hook, label }) =>
            item({ kind: "card", code: cardCode, hook }, label, fx[hook]?.steps.length, () =>
              edit((draft) => {
                delete draft.cards![cardCode][hook];
              }),
            ),
          )}
          <select
            className="fxs-add-hook"
            value=""
            onChange={(event) => {
              const hook = event.target.value as CardHook;
              if (!hook) return;
              edit((draft) => {
                const card = draft.cards![cardCode] as unknown as Record<string, unknown>;
                card[hook] = hook === "judged" ? { when: "landed", steps: [] } : { steps: [] };
              });
              open({ kind: "card", code: cardCode, hook });
            }}
          >
            <option value="">+ 시점 더하기</option>
            {HOOKS.filter(({ hook }) => !fx[hook]).map(({ hook, label }) => (
              <option key={hook} value={hook}>
                {label}
              </option>
            ))}
          </select>
        </div>
      ))}
      <div className="fxs-add">
        <input type="text" value={code} placeholder="카드 코드(예: ST1-001)" onChange={(event) => setCode(event.target.value)} onKeyDown={(event) => event.key === "Enter" && addCard()} />
        <button type="button" onClick={addCard}>
          카드 추가
        </button>
      </div>

      <b className="fxs-group">패시브 상태(켜질 때)</b>
      {Object.entries(pack.states ?? {}).map(([key, fx]) =>
        item({ kind: "state", key }, `${fx.name} (${key})`, fx.onset?.length, () =>
          edit((draft) => {
            delete draft.states![key];
          }),
        ),
      )}
      <div className="fxs-add">
        <input type="text" value={stateKey} placeholder="상태 키(passive_state)" onChange={(event) => setStateKey(event.target.value)} />
        <button
          type="button"
          onClick={() => {
            const key = stateKey.trim();
            if (!key) return;
            edit((draft) => {
              draft.states = { ...(draft.states ?? {}), [key]: draft.states?.[key] ?? { name: key, onset: [] } };
            });
            open({ kind: "state", key });
            setStateKey("");
          }}
        >
          상태 추가
        </button>
      </div>

      <b className="fxs-group">파티클 프리셋</b>
      {Object.entries(pack.presets ?? {}).map(([name, layers]) =>
        item({ kind: "preset", name }, `${isCommonPreset(name) ? "⚠ " : ""}${name}`, layers.length, () =>
          edit((draft) => {
            delete draft.presets![name];
          }),
        ),
      )}
      <div className="fxs-add">
        <select
          value=""
          onChange={(event) => {
            const source = event.target.value;
            if (!source) return;
            const suggested = source === "__new" ? "" : `${source}2`;
            const name = prompt("새 프리셋 이름(영문, 공통 프리셋과 겹치지 않게)", suggested)?.trim();
            if (!name || !/^[A-Za-z][A-Za-z0-9_]*$/.test(name)) return;
            if (isCommonPreset(name) || pack.presets?.[name]) {
              alert("이미 있는 이름입니다");
              return;
            }
            const layers = source === "__new" ? [newLayer()] : structuredClone(presetSpecs(source) ?? [newLayer()]);
            edit((draft) => {
              draft.presets = { ...(draft.presets ?? {}), [name]: layers };
            });
            open({ kind: "preset", name });
          }}
        >
          <option value="">+ 프리셋 만들기…</option>
          <option value="__new">빈 프리셋</option>
          {presetNames()
            .filter((name) => !name.startsWith("__"))
            .map((name) => (
              <option key={name} value={name}>
                {name} 복사해서
              </option>
            ))}
        </select>
      </div>

      <b className="fxs-group">세트 · 이동 규칙</b>
      {pack.attached ? (
        item({ kind: "attached" }, `세트: ${pack.attached.name}`, pack.attached.steps.length, () =>
          edit((draft) => {
            delete draft.attached;
          }),
        )
      ) : (
        <button
          type="button"
          className="fxs-ghost"
          onClick={() => {
            edit((draft) => {
              draft.attached = { name: "세트", steps: [] };
            });
            open({ kind: "attached" });
          }}
        >
          + 세트 연출
        </button>
      )}
      {(pack.moves ?? []).map((rule, index) =>
        item({ kind: "move", index }, `이동: ${rule.name}`, rule.steps.length, () =>
          edit((draft) => {
            draft.moves!.splice(index, 1);
          }),
        ),
      )}
      <button
        type="button"
        className="fxs-ghost"
        onClick={() => {
          const index = pack.moves?.length ?? 0;
          edit((draft) => {
            draft.moves = [...(draft.moves ?? []), { name: "새 이동 규칙", steps: [] }];
          });
          open({ kind: "move", index });
        }}
      >
        + 이동 규칙
      </button>
    </div>
  );
}

/** 고른 대상(카드 시점·상태·세트·이동 규칙)의 설정 */
export function TargetSettings() {
  const pack = useStudio((s) => s.pack);
  const path = useStudio((s) => s.path);
  const edit = useStudio((s) => s.edit);
  const open = useStudio((s) => s.open);
  if (!path) return null;

  if (path.kind === "card") {
    const card = pack.cards?.[path.code];
    if (!card) return null;
    const patchCard = (recipe: (card: CardFx, draft: FxPack) => void) => edit((draft) => recipe(draft.cards![path.code], draft));
    return (
      <section className="fxs-section">
        <h4>카드 설정</h4>
        <Row label="코드">
          <TextInput
            value={path.code}
            onCommit={(value) => {
              const key = value.trim().toUpperCase();
              if (!key || key === path.code || pack.cards?.[key]) return;
              edit((draft) => {
                const entries = Object.entries(draft.cards!).map(([k, v]) => [k === path.code ? key : k, v] as const);
                draft.cards = Object.fromEntries(entries);
              });
              open({ ...path, code: key });
            }}
          />
        </Row>
        <Row label="이름">
          <TextInput value={card.name} onCommit={(name) => patchCard((c) => void (c.name = name))} />
        </Row>
        <Row label="다른 코드(재판)" hint="쉼표로 나눈다">
          <TextInput
            value={(card.aliases ?? []).join(", ")}
            onCommit={(value) =>
              patchCard((c) => {
                const list = value.split(",").map((v) => v.trim().toUpperCase()).filter(Boolean);
                if (list.length) c.aliases = list;
                else delete c.aliases;
              })
            }
          />
        </Row>
        {path.hook === "judged" && card.judged && (
          <>
            <Row label="언제">
              <select value={card.judged.when} onChange={(event) => patchCard((c) => void (c.judged!.when = event.target.value as "landed" | "any"))}>
                <option value="landed">내가 히트·카운터일 때</option>
                <option value="any">판정마다</option>
              </select>
            </Row>
            <Row label="카드 충돌 대신" hint="카드끼리 부딪히는 기본 돌진을 빼고 이 연출로만 맞힌다">
              <input type="checkbox" checked={!!card.judged.replaceClash} onChange={(event) => patchCard((c) => assignClean(c.judged!, { replaceClash: event.target.checked || undefined }))} />
            </Row>
          </>
        )}
        {path.hook === "hit" && card.hit && (
          <Row label="첫 타격은 빼기">
            <input type="checkbox" checked={!!card.hit.skipFirst} onChange={(event) => patchCard((c) => assignClean(c.hit!, { skipFirst: event.target.checked || undefined }))} />
          </Row>
        )}
        {path.hook === "moved" && card.moved && <MatchFields match={card.moved} patch={(p) => patchCard((c) => assignClean(c.moved!, p))} />}
      </section>
    );
  }

  if (path.kind === "state") {
    const state = pack.states?.[path.key];
    if (!state) return null;
    const patchState = (patch: Record<string, unknown>) => edit((draft) => assignClean(draft.states![path.key], patch));
    return (
      <section className="fxs-section">
        <h4>상태 설정 · {path.key}</h4>
        <Row label="이름">
          <TextInput value={state.name} onCommit={(name) => patchState({ name })} />
        </Row>
        <p className="fxs-note">켜져 있는 동안 뿜는 오라(aura)·번개(arcs)는 JSON으로 고친다. 타임라인은 켜지는 순간(onset) 연출이다.</p>
        <span className="fxs-label">aura</span>
        <JsonBox value={state.aura} onChange={(aura) => patchState({ aura })} />
        <span className="fxs-label">arcs</span>
        <JsonBox value={state.arcs} rows={3} onChange={(arcs) => patchState({ arcs })} />
      </section>
    );
  }

  if (path.kind === "attached") {
    const attached = pack.attached;
    if (!attached) return null;
    const patchAttached = (patch: Record<string, unknown>) => edit((draft) => assignClean(draft.attached!, patch));
    return (
      <section className="fxs-section">
        <h4>세트 설정</h4>
        <Row label="이름">
          <TextInput value={attached.name} onCommit={(name) => patchAttached({ name })} />
        </Row>
        <Row label="색 순환" hint="쉼표로 나눈 색상각. null은 색 없이">
          <TextInput
            value={(attached.cycle ?? []).map((v) => (v === null ? "null" : String(v))).join(", ")}
            onCommit={(value) => {
              const list = value.split(",").map((v) => v.trim()).filter(Boolean).map((v) => (v === "null" ? null : Number(v)));
              patchAttached({ cycle: list.length ? list : undefined });
            }}
          />
        </Row>
        <Row label="색 없을 때 프리셋">
          <TextInput value={attached.monoParticles ?? ""} onCommit={(value) => patchAttached({ monoParticles: value || undefined })} />
        </Row>
      </section>
    );
  }

  if (path.kind === "preset") return null;
  const rule = pack.moves?.[path.index];
  if (!rule) return null;
  const patchRule = (patch: Record<string, unknown>) => edit((draft) => assignClean(draft.moves![path.index], patch));
  return (
    <section className="fxs-section">
      <h4>이동 규칙 설정</h4>
      <Row label="이름">
        <TextInput value={rule.name} onCommit={(name) => patchRule({ name })} />
      </Row>
      <Row label="카드 이름 정규식">
        <TextInput value={rule.namePattern ?? ""} onCommit={(value) => patchRule({ namePattern: value || undefined })} />
      </Row>
      <Row label="카운터 토큰 키">
        <TextInput value={rule.counterKey ?? ""} onCommit={(value) => patchRule({ counterKey: value || undefined })} />
      </Row>
      <MatchFields match={rule} patch={(p) => patchRule(p)} />
      <span className="fxs-label">throttle</span>
      <JsonBox value={rule.throttle} rows={2} onChange={(throttle) => patchRule({ throttle })} />
    </section>
  );
}

/** 고른 단계의 속성 */
export function StepInspector({ presets, images }: { presets: string[]; images: string[] }) {
  const pack = useStudio((s) => s.pack);
  const path = useStudio((s) => s.path);
  const selected = useStudio((s) => s.selected);
  const patchStep = useStudio((s) => s.patchStep);
  const replaceStep = useStudio((s) => s.replaceStep);
  if (path?.kind === "preset") return <LayerInspector name={path.name} />;
  const steps = stepsAt(pack, path);
  const step = selected == null ? undefined : steps?.[selected];
  if (!step || selected == null) return <p className="fxs-note">타임라인에서 단계를 고르면 여기서 속성을 고칩니다.</p>;
  const values = step as unknown as Record<string, unknown>;
  return (
    <section className="fxs-section">
      <h4>
        {selected + 1}. {kindOf(step.do).label}
      </h4>
      {fieldsOf(step).map((field) => (
        <FieldInput
          key={field.key}
          field={field}
          value={values[field.key]}
          presets={presets}
          images={images}
          onChange={(value) => {
            patchStep(selected, { [field.key]: value });
            // 클립 그림을 바꾸면 가로세로 비를 그림에 맞춘다
            if (step.do === "clip" && field.key === "name" && typeof value === "string") {
              void aspectOf(effectUrl(value))
                .then((aspect) => patchStep(selected, { aspect: Math.abs(aspect - 1) < 0.02 ? undefined : Math.round(aspect * 100) / 100 }))
                .catch(() => undefined);
            }
          }}
        />
      ))}
      {step.do === "clip" && <ClipEditor index={selected} step={step as ClipStep} presets={presets} />}
      <CondEditor index={selected} step={step} />
      <details className="fxs-raw">
        <summary>JSON</summary>
        <JsonBox
          value={step}
          rows={8}
          onChange={(value) => {
            if (value && typeof value === "object" && typeof (value as FxStep).do === "string") replaceStep(selected, value as FxStep);
          }}
        />
      </details>
    </section>
  );
}
