import { useEffect, useSyncExternalStore } from "react";
import { padLayouts, padLayoutsKey, type PadLayout, type PadLayouts } from "./calculator-pad";
import { preference, setPreference } from "./storage";

/** 캐릭터별 자율 레이아웃. 이 기기에만 저장한다. */
let current: PadLayouts = {};
let loading: Promise<void> | null = null;
let writes: Promise<unknown> = Promise.resolve();
const listeners = new Set<() => void>();
const publish = (next: PadLayouts) => {
  current = next;
  listeners.forEach((listener) => listener());
};
const load = () =>
  (loading ??= Promise.resolve(preference<unknown>(padLayoutsKey, {}))
    .then((saved) => publish(padLayouts(saved)))
    .catch(() => undefined));
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
export function useCalculatorLayouts() {
  const value = useSyncExternalStore(subscribe, () => current);
  useEffect(() => void load(), []);
  return value;
}
/** null이면 그 캐릭터의 레이아웃을 지운다. */
export async function saveCalculatorLayout(id: string, layout: PadLayout | null) {
  // 읽기 전에 저장하면 다른 캐릭터의 레이아웃을 덮어쓰므로 먼저 읽는다.
  await load();
  const next = { ...current };
  if (layout) next[id] = layout;
  else delete next[id];
  publish(padLayouts(next));
  const saved = current;
  const write = writes.catch(() => undefined).then(() => setPreference(padLayoutsKey, saved));
  writes = write;
  await write;
}
