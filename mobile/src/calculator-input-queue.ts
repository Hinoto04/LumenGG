/**
 * 계산기 입력 모으기. 웹(번들 CalculatorInputModel)과 앱이 함께 쓴다.
 *
 * 누른 기기에는 누르는 즉시 수치를 보여 주고(projectInputs), 저장은 마지막 입력 0.9초 뒤에 한 번만 한다.
 * 그래서 기록에는 합친 값 하나가 남고, 상대 기기에서는 한 번에 바뀐다.
 */
import { applyHealthDelta, healRoom, setShield, shieldAmount, supportsShield } from "./calculator-shield";
import type { Action, CalcState, PassiveValue, Player } from "./types";

export const INPUT_DELAY = 900;
export type InputTarget = "p1" | "p2";
/** 서버가 한 번에 받는 한도(battlelog/services.py). */
const LIMITS: Record<string, number> = { hp: 50000, shield: 50000, fp: 100 };
const MAX_BATCH = 100;

export function flattenActions(action: Action): Action[] {
  return action.action === "batch" ? (action.actions || []).flatMap(flattenActions) : [action];
}
/** 모아서 보내는 조작인가. 아니면(타이머·되돌리기·초기화 등) 모은 입력을 먼저 보낸 뒤 따로 보낸다. */
export function isQueuedInput(action: Action): boolean {
  const actions = flattenActions(action);
  return (
    actions.length > 0 &&
    actions.every(
      (a) =>
        !!a.target &&
        (["hp", "fp", "fp_reset", "shield", "shield_reset"].includes(a.action) || (a.action === "passive" && !!a.key)),
    )
  );
}
/** 같은 패시브를 거듭 바꾼 입력은 마지막 값만 남긴다. HP·FP·보호막, 증감, 메모는 건너뛰어 합치지 않는다.
 * 마지막으로 누른 순서를 지켜 효과 선택과 토큰 소모가 어긋나지 않게 한다. */
export function compactPassiveActions(actions: Action[]): Action[] {
  const result: (Action | null)[] = [];
  const positions = new Map<string, number>();
  for (const action of actions.flatMap(flattenActions)) {
    if (
      action.action === "passive" &&
      action.target &&
      action.key &&
      Object.prototype.hasOwnProperty.call(action, "value") &&
      !(action as any).note &&
      !(action as any).delta
    ) {
      const key = action.target + ":" + action.key;
      const prior = positions.get(key);
      if (prior !== undefined) result[prior] = null;
      positions.set(key, result.length);
    } else positions.clear();
    result.push(action);
  }
  return result.filter((a): a is Action => a !== null);
}

function lastIndex(actions: Action[], match: (action: Action) => boolean): number {
  for (let i = actions.length - 1; i >= 0; i--) if (match(actions[i]!)) return i;
  return -1;
}
function applyInput(player: Player, action: Action): void {
  const amount = Number(action.amount || 0);
  if (action.action === "hp") applyHealthDelta(player, amount);
  else if (action.action === "fp") player.fp += amount;
  else if (action.action === "fp_reset") player.fp = 0;
  else if (action.action === "shield" || action.action === "shield_reset") {
    if (supportsShield(player)) setShield(player, action.action === "shield_reset" ? 0 : shieldAmount(player) + amount);
  } else if (action.action === "passive" && action.key) {
    const { delta, note } = action as any;
    const entry: PassiveValue & { last_note?: string } = { ...player.passive_state[action.key] };
    if (Object.prototype.hasOwnProperty.call(action, "value")) entry.value = action.value;
    if (delta) entry.count = Math.max(0, Number(entry.count || 0) + Number(delta));
    if (note) entry.last_note = String(note).slice(0, 200);
    if (action.label) entry.label = action.label;
    player.passive_state[action.key] = entry;
  }
}
/** 아직 저장하지 않은 입력을 얹은 화면용 상태. 원본은 바꾸지 않고 기록·버전도 그대로다. */
export function projectInputs<T extends CalcState | null>(state: T, actions: Action[]): T {
  if (!state || !actions.length) return state;
  const players = { ...state.players };
  const copied = new Set<string>();
  for (const action of actions.flatMap(flattenActions)) {
    const target = action.target;
    if (!target || !players[target]) continue;
    if (!copied.has(target)) {
      players[target] = { ...players[target], passive_state: { ...players[target].passive_state } };
      copied.add(target);
    }
    applyInput(players[target], action);
  }
  return { ...state, players };
}

type Clock = {
  now: () => number;
  later: (fn: () => void, delay: number) => unknown;
  cancel: (id: unknown) => void;
};
const systemClock: Clock = {
  now: () => performance.now(),
  later: (fn, delay) => setTimeout(fn, delay),
  cancel: (id) => clearTimeout(id as ReturnType<typeof setTimeout>),
};
type Options = {
  /** 저장된(서버가 확인한) 상태. 화면에 얹은 값이 아니다. */
  base: () => CalcState | null;
  /** 보내기. 결과가 base에 들어간 순간 applied를 부르면, 같은 값이 두 번 더해져 보이지 않는다. */
  send: (action: Action, applied: () => void) => Promise<unknown>;
  /** 화면에 얹을 입력이 바뀌었다. */
  changed: (pending: Action[]) => void;
  failed?: (error: unknown) => void;
  clock?: Clock;
};

/** 플레이어마다 따로 0.9초를 센다. 연결이 끊긴 동안 쌓아 두는 보관함이 아니다. */
export class InputQueue {
  private groups = new Map<InputTarget, { actions: Action[]; deadline: number }>();
  private inFlight: Action[] = [];
  private sending = false;
  private timer: unknown;
  private available = true;
  private held = false;
  private disposed = false;
  private forced = false;
  private flushOk = true;
  private lastHp: InputTarget | null = null;
  private waiters: ((ok: boolean) => void)[] = [];
  private clock: Clock;
  constructor(private options: Options) {
    this.clock = options.clock || systemClock;
  }
  get pending(): Action[] {
    return [...this.inFlight, ...[...this.groups.values()].flatMap((group) => group.actions)];
  }
  get hasPending() {
    return this.sending || this.groups.size > 0;
  }
  /** 지금 이 기기에 보이는 상태. */
  shown(): CalcState | null {
    return projectInputs(this.options.base(), this.pending);
  }
  add(action: Action) {
    if (this.disposed || !this.available || !isQueuedInput(action)) return;
    for (const item of flattenActions(action)) this.addOne(item);
    this.notify();
    this.schedule();
  }
  /** 아직 보내지 않은 마지막 HP 변경을 기록 없이 취소한다. 취소할 것이 없으면 false. */
  undoHp(): boolean {
    const group = this.lastHp && this.groups.get(this.lastHp);
    if (!group) return false;
    const index = lastIndex(group.actions, (a) => ["hp", "shield", "shield_reset"].includes(a.action));
    if (group.actions[index]?.action !== "hp") return false;
    this.replace(this.lastHp!, group.actions.filter((_, i) => i !== index));
    this.lastHp = null;
    this.notify();
    this.schedule();
    return true;
  }
  /** false면 아직 보내지 않은 입력을 버린다. 나중에 다시 보내지 않는다. */
  setAvailable(available: boolean) {
    this.available = available;
    if (!available) this.clear();
    else this.schedule();
  }
  /** 보내기만 미룬다. 입력은 계속 받고 화면에도 바로 보인다. */
  setHeld(held: boolean) {
    this.held = held;
    this.schedule();
  }
  /** 보내지 않은 입력을 버린다. 보내는 중인 입력도 화면에서는 빼고, 결과는 저장된 상태로만 본다. */
  clear() {
    this.groups.clear();
    this.inFlight = [];
    this.lastHp = null;
    this.stop();
    this.notify();
    this.finish();
  }
  /** 모은 입력을 지금 보낸다. 모두 저장되었으면 true. */
  flush(): Promise<boolean> {
    if (this.disposed || !this.hasPending) return Promise.resolve(true);
    if (!this.forced) this.flushOk = true;
    this.forced = true;
    const result = new Promise<boolean>((resolve) => this.waiters.push(resolve));
    void this.drain();
    return result;
  }
  /** 연결이 끊겨 언제 보낼지 모를 때 기다리던 flush를 실패로 끝낸다. */
  stall() {
    this.release(false);
  }
  dispose() {
    this.disposed = true;
    this.groups.clear();
    this.inFlight = [];
    this.stop();
    this.release(false);
  }

  private replace(target: InputTarget, actions: Action[]) {
    if (actions.length) this.groups.set(target, { actions, deadline: this.clock.now() + INPUT_DELAY });
    else this.groups.delete(target);
  }
  private addOne(action: Action) {
    const target = action.target!;
    const queued = this.groups.get(target)?.actions || [];
    const project = (actions: Action[]) =>
      projectInputs(this.options.base(), [...this.inFlight.filter((a) => a.target === target), ...actions])?.players[target];
    const player = project(queued);
    if (!player) return;
    const same = (a: Action[], b: Action[]) => {
      const [x, y] = [project(a)!, project(b)!];
      return x.hp === y.hp && x.fp === y.fp && shieldAmount(x) === shieldAmount(y);
    };
    if (action.action === "passive") {
      this.replace(target, compactPassiveActions([...queued, action]));
      return;
    }
    const kind = action.action.replace("_reset", "");
    if (action.action !== kind) {
      // 초기화하면 합칠 수 있는 앞 입력은 기록할 필요가 없다. 이미 0이면 초기화도 남기지 않는다.
      const earlier = queued.filter((a) => a.action.replace("_reset", "") !== kind);
      const reset = [...queued, action];
      if (same(queued, reset)) return;
      this.replace(target, same(earlier, reset) ? earlier : same([...earlier, action], reset) ? [...earlier, action] : reset);
      return;
    }
    let amount = Number(action.amount);
    if (!Number.isSafeInteger(amount)) return;
    // 회복은 최대 체력까지, 보호막은 0까지만 쌓는다.
    if (kind === "hp" && amount > 0) amount = Math.min(amount, healRoom(player));
    if (kind === "shield") amount = Math.max(amount, -shieldAmount(player));
    if (!amount) return;
    if (kind === "hp") this.lastHp = target;
    const appended = [...queued, { ...action, amount }];
    // 따로 적용한 결과와 똑같을 때만 앞 입력에 합친다(보호막이 대미지를 막은 뒤의 회복 등은 나눠 둔다).
    const index = lastIndex(queued, (a) => a.action === kind);
    if (index >= 0) {
      const total = Number(queued[index]!.amount) + amount;
      const merged = queued.flatMap((a, i) => (i !== index ? [a] : total ? [{ ...a, amount: total }] : []));
      if (Math.abs(total) <= LIMITS[kind]! && same(merged, appended)) {
        this.replace(target, merged);
        return;
      }
    }
    this.replace(target, appended);
  }
  private notify() {
    if (!this.disposed) this.options.changed(this.pending);
  }
  private stop() {
    if (this.timer !== undefined) this.clock.cancel(this.timer);
    this.timer = undefined;
  }
  private release(ok: boolean) {
    this.forced = false;
    this.waiters.splice(0).forEach((resolve) => resolve(ok));
  }
  private finish() {
    if (!this.hasPending) this.release(this.flushOk);
  }
  private schedule() {
    this.stop();
    if (this.disposed || !this.available || this.held || this.sending || !this.groups.size) {
      this.finish();
      return;
    }
    const deadline = Math.min(...[...this.groups.values()].map((group) => group.deadline));
    this.timer = this.clock.later(
      () => {
        this.timer = undefined;
        void this.drain();
      },
      this.forced ? 0 : Math.max(0, deadline - this.clock.now()),
    );
  }
  private async drain() {
    if (this.disposed || !this.available || this.held || this.sending) return;
    this.stop();
    const actions: Action[] = [];
    for (const [target, group] of this.groups) {
      if (!this.forced && group.deadline > this.clock.now()) continue;
      const room = MAX_BATCH - actions.length;
      actions.push(...group.actions.slice(0, room));
      if (group.actions.length > room) group.actions = group.actions.slice(room);
      else this.groups.delete(target);
    }
    if (!actions.length) {
      this.schedule();
      return;
    }
    this.sending = true;
    this.inFlight = actions;
    let done = false;
    const applied = () => {
      if (done) return;
      done = true;
      this.inFlight = [];
      this.notify();
    };
    try {
      await this.options.send(actions.length === 1 ? actions[0]! : { action: "batch", actions }, applied);
    } catch (error) {
      this.flushOk = false;
      this.options.failed?.(error);
    } finally {
      applied();
      this.sending = false;
      this.schedule();
    }
  }
}
