import type { ClipEase, ClipKey, ClipStep } from "../../fx/types";
import { useStudio } from "./doc";
import { Row } from "./fields";

/** 클립 단계의 키프레임·파티클 편집. 값을 비우면 앞 키 값을 이어 쓴다 */

const EASES: { value: ClipEase; label: string }[] = [
  { value: "inOut", label: "부드럽게" },
  { value: "out", label: "빠르게 시작" },
  { value: "in", label: "느리게 시작" },
  { value: "linear", label: "일정하게" },
  { value: "backOut", label: "튕겨 멈춤" },
  { value: "backIn", label: "물러났다 출발" },
  { value: "elastic", label: "출렁임" },
  { value: "hold", label: "멈췄다 뚝" },
];

const PROPS: { key: keyof ClipKey; label: string; step: number; hint: string }[] = [
  { key: "x", label: "x", step: 0.05, hint: "가로 이동(자리 너비 배율, + 오른쪽)" },
  { key: "y", label: "y", step: 0.05, hint: "세로 이동(자리 높이 배율, + 아래)" },
  { key: "travel", label: "이동", step: 0.05, hint: "날아갈 자리까지 간 정도(0 기준 자리, 1 날아갈 자리)" },
  { key: "scale", label: "크기", step: 0.05, hint: "배율" },
  { key: "rotate", label: "회전", step: 5, hint: "도" },
  { key: "opacity", label: "불투명", step: 0.05, hint: "0 투명 ~ 1 보임" },
];

export function ClipEditor({ index, step, presets }: { index: number; step: ClipStep; presets: string[] }) {
  const patchStep = useStudio((s) => s.patchStep);
  const selectedKey = useStudio((s) => s.selectedKey);
  const selectKey = useStudio((s) => s.selectKey);
  const keys = step.keys;
  const setKeys = (next: ClipKey[]) => patchStep(index, { keys: next });
  const patchKey = (i: number, patch: Partial<ClipKey>) =>
    setKeys(
      keys.map((key, j) => {
        if (j !== i) return key;
        const next = { ...key } as Record<string, unknown>;
        for (const [k, v] of Object.entries(patch)) {
          if (v === undefined || (typeof v === "number" && Number.isNaN(v))) delete next[k];
          else next[k] = v;
        }
        return next as unknown as ClipKey;
      }),
    );
  const bursts = step.bursts ?? [];
  const setBursts = (next: NonNullable<ClipStep["bursts"]>) => patchStep(index, { bursts: next.length ? next : undefined });

  return (
    <section className="fxs-section">
      <h4>키프레임</h4>
      <p className="fxs-note">타임라인의 ◆를 끌어 시점을 옮긴다. 칸을 비우면 앞 키의 값을 이어 쓴다.</p>
      <table className="fxs-keys">
        <thead>
          <tr>
            <th title="클립 시작에서 ms">ms</th>
            {PROPS.filter((p) => p.key !== "travel" || step.to).map((p) => (
              <th key={p.key} title={p.hint}>
                {p.label}
              </th>
            ))}
            <th>움직임</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {keys.map((key, i) => (
            <tr key={i} className={selectedKey === i ? "is-on" : ""} onPointerDown={() => selectKey(i)}>
              <td>
                <input type="number" step={10} value={key.at} onChange={(event) => patchKey(i, { at: Number(event.target.value) })} />
              </td>
              {PROPS.filter((p) => p.key !== "travel" || step.to).map((p) => (
                <td key={p.key}>
                  <input
                    type="number"
                    step={p.step}
                    value={(key[p.key] as number | undefined) ?? ""}
                    placeholder="·"
                    onChange={(event) => patchKey(i, { [p.key]: event.target.value === "" ? undefined : Number(event.target.value) })}
                  />
                </td>
              ))}
              <td>
                <select value={key.ease ?? "inOut"} disabled={i === keys.length - 1} onChange={(event) => patchKey(i, { ease: event.target.value === "inOut" ? undefined : (event.target.value as ClipEase) })}>
                  {EASES.map((ease) => (
                    <option key={ease.value} value={ease.value}>
                      {ease.label}
                    </option>
                  ))}
                </select>
              </td>
              <td>
                <button type="button" className="fxs-mini" disabled={keys.length <= 1} onClick={() => setKeys(keys.filter((_, j) => j !== i))} title="키 지우기">
                  ×
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="fxs-buttons">
        <button
          type="button"
          onClick={() => {
            const last = keys.reduce((max, key) => Math.max(max, key.at), 0);
            setKeys([...keys, { at: last + 200 }]);
            selectKey(keys.length);
          }}
        >
          + 키 추가(끝에)
        </button>
        <button
          type="button"
          disabled={selectedKey == null}
          onClick={() => {
            if (selectedKey == null) return;
            const sorted = [...keys].sort((a, b) => a.at - b.at);
            const current = keys[selectedKey];
            const after = sorted.find((key) => key.at > current.at);
            const at = after ? Math.round((current.at + after.at) / 2 / 10) * 10 : current.at + 200;
            setKeys([...keys, { at }]);
            selectKey(keys.length);
          }}
        >
          + 고른 키 뒤에
        </button>
        <button type="button" onClick={() => setKeys([...keys].sort((a, b) => a.at - b.at))}>
          시간순 정렬
        </button>
      </div>

      <h4>함께 터뜨릴 파티클</h4>
      {bursts.map((pop, i) => (
        <div key={i} className="fxs-burst">
          <Row label={`${i + 1}. 시점(ms)`} onClear={() => setBursts(bursts.filter((_, j) => j !== i))}>
            <input type="number" step={10} value={pop.at} onChange={(event) => setBursts(bursts.map((b, j) => (j === i ? { ...b, at: Number(event.target.value) } : b)))} />
            <select value={pop.preset} onChange={(event) => setBursts(bursts.map((b, j) => (j === i ? { ...b, preset: event.target.value } : b)))}>
              {!presets.includes(pop.preset) && <option value={pop.preset}>{pop.preset}</option>}
              {presets.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
            <input
              type="number"
              step={0.1}
              title="크기"
              placeholder="크기"
              value={pop.scale ?? ""}
              onChange={(event) => setBursts(bursts.map((b, j) => (j === i ? { ...b, scale: event.target.value === "" ? undefined : Number(event.target.value) } : b)))}
            />
            <input
              type="number"
              step={5}
              title="색상각"
              placeholder="색"
              value={pop.hue ?? ""}
              onChange={(event) => setBursts(bursts.map((b, j) => (j === i ? { ...b, hue: event.target.value === "" ? undefined : Number(event.target.value) } : b)))}
            />
          </Row>
        </div>
      ))}
      <button
        type="button"
        className="fxs-ghost"
        onClick={() => {
          const at = selectedKey != null ? keys[selectedKey]?.at ?? 0 : 0;
          setBursts([...bursts, { at, preset: "impact" }]);
        }}
      >
        + 파티클(고른 키 시점에)
      </button>
    </section>
  );
}
