import { useEffect, useState } from "react";
import { pushEnvelope, pushEvents } from "../anim/playback";
import { perspective, usePlay } from "../store";
import { BALLARE_RIBBON_ENABLED } from "../anim/cardFx";
import { useExecutionNight } from "../backdrops";
import { loadAllFxPacks } from "../fx/loader";
import type { FxPack } from "../fx/types";
import { CardFxPanel } from "./CardFxPanel";
import type { BoardCard, GameEvent, PlayEnvelope, Side } from "../protocol";

/**
 * 개발용(?fixtures): 카드 전용 연출을 버튼으로 바로 본다.
 * 다트·가시·천 띠는 가짜 이벤트를 실제 재생기에 넣어 대전 때와 같은 경로로 재생한다.
 * 매혹·팜므파탈은 지금 보드 상태에 카드를 얹었다 뺀다(픽스처 단계를 옮기면 원래대로).
 */

const CHARM = "AWL-SP-003";
const FEMME = "CB01-AT-020";
const STARLIGHT = "DFR-AT-027";

function fakeCard(code: string, name: string, type = "특수"): BoardCard {
  return { instance_id: `preview-${code}`, code, name, card_id: null, face_up: true, hidden: false, type } as unknown as BoardCard;
}

/** 이벤트를 재생기에 넣고, 끝난 뒤 보일 상태(이벤트 번호만 올린 지금 상태)를 넘긴다. */
function play(envelope: PlayEnvelope, events: Omit<GameEvent, "seq">[], finalize?: (next: PlayEnvelope) => void) {
  let seq = envelope.event_count;
  const numbered = events.map((event) => ({ ...event, seq: ++seq }) as GameEvent);
  const next = structuredClone(envelope);
  next.event_count = seq;
  next.version = (envelope.version ?? 0) + 1;
  finalize?.(next);
  pushEvents(numbered);
  pushEnvelope(next);
}

function battleIds(envelope: PlayEnvelope, me: Side) {
  const rival: Side = me === "p1" ? "p2" : "p1";
  return {
    mine: envelope.state.players[me]?.zones.battle?.[0]?.instance_id,
    theirs: envelope.state.players[rival]?.zones.battle?.[0]?.instance_id,
    rival,
  };
}

/** 왼쪽 아래 연출 미리보기: 카드·효과를 골라 보는 탭과, 상태·연타처럼 따로 만든 장면 탭 */
export function FxPreview() {
  const [open, setOpen] = useState(true);
  const [tab, setTab] = useState<"cards" | "scenes">("cards");
  if (!open) {
    return (
      <button type="button" className="fx-preview-toggle" onClick={() => setOpen(true)}>
        연출
      </button>
    );
  }
  return (
    // 글자를 치는 동안 픽스처 막대의 단축키(←→ 단계, 1·2·3 자리)가 듣지 않게 한다
    <div className={`fx-preview ${tab === "cards" ? "is-wide" : ""}`} aria-label="연출 미리보기" onKeyDown={(event) => event.stopPropagation()}>
      <div className="fx-preview-head">
        <span className="fx-preview-tabs">
          <button type="button" className={tab === "cards" ? "is-on" : ""} onClick={() => setTab("cards")}>
            카드·효과
          </button>
          <button type="button" className={tab === "scenes" ? "is-on" : ""} onClick={() => setTab("scenes")}>
            상태·장면
          </button>
        </span>
        <button type="button" onClick={() => setOpen(false)} aria-label="닫기">
          ×
        </button>
      </div>
      {tab === "cards" ? <CardFxPanel /> : <ScenePreview />}
    </div>
  );
}

function ScenePreview() {
  const envelope = usePlay((state) => state.envelope);
  // 캐릭터 연출 묶음(fx/packs)을 모두 받아 카드·상태마다 버튼을 자동으로 만든다
  const [packs, setPacks] = useState<FxPack[]>([]);
  useEffect(() => {
    void loadAllFxPacks().then(setPacks);
  }, []);
  const nights = useExecutionNight((state) => state.nights);
  if (!envelope?.state?.players) return null;
  const { me } = perspective(envelope);
  const { mine, theirs, rival } = battleIds(envelope, me);
  const canBattle = !!mine && !!theirs;
  const lumen = envelope.state.players[me]?.zones.lumen ?? [];
  const has = (code: string) => lumen.some((card) => !card.hidden && String(card.code ?? "").toUpperCase() === code);

  const pierce = (code: string, negated: "guard" | "dodge") =>
    play(envelope, [
      {
        type: "battle_judged",
        actor: "system",
        payload: {
          cards: { [me]: { card_code: code, card_instance_id: mine }, [rival]: { card_code: "", card_instance_id: theirs } },
          result: { [me]: "hit", [rival]: "failed_defense" },
          negated_judgment: { [rival]: negated },
        },
      } as unknown as Omit<GameEvent, "seq">,
    ]);

  const ballare = () =>
    play(
      envelope,
      [
        {
          type: "effect_resolved",
          actor: me,
          payload: { ability_id: "dfr-at-020-n2", card_label: "엔드리스 발라레", effect_label: "콤보 타임 종료: 기술을 패로 되돌린다" },
        },
        { type: "phase_started", actor: "system", payload: { phase: "ready", turn: envelope.state.turn, restarted: true } },
      ] as unknown as Omit<GameEvent, "seq">[],
      (next) => {
        next.state.phase = "ready";
      },
    );

  /** 내 루멘 존에 카드를 얹거나 빼고, 은연 카운터 3개와 양쪽 패시브 카드를 채운다 */
  const toggle = (code: string, name: string) => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    const zone = player.zones.lumen ?? [];
    player.zones.lumen = has(code)
      ? zone.filter((card) => String(card.code ?? "").toUpperCase() !== code)
      : [...zone, fakeCard(code, name)];
    for (const side of ["p1", "p2"] as const) {
      const target = next.state.players[side];
      if (target && !target.zones.passive?.length) target.zones.passive = [fakeCard(`ST6-PS1-${side}`, "매튜드", "패시브")];
    }
    player.passive_state = { ...(player.passive_state ?? {}), hidden_bond: { count: 3, value: 3 } } as typeof player.passive_state;
    usePlay.getState().setEnvelope(next);
  };

  /** 은연 카운터를 하나 쓴다(등불이 꺼지는 모습) */
  const spendBond = () => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    const bond = player.passive_state?.hidden_bond as { count?: number } | undefined;
    const count = Math.max(0, Number(bond?.count ?? 3) - 1);
    player.passive_state = { ...(player.passive_state ?? {}), hidden_bond: { count, value: count } } as typeof player.passive_state;
    usePlay.getState().setEnvelope(next);
  };

  /** 별빛의 아이(DFR-AT-027)를 얼티밋 존에 올리고 세트된 카드 수를 순환(0→3→5→8→0)한다 */
  const starHost = envelope.state.players[me]?.zones.ultimate?.find((card) => !card.hidden && String(card.code ?? "").toUpperCase() === STARLIGHT);
  const starCount = starHost
    ? Object.values(envelope.state.players[me]!.zones)
        .flat()
        .filter((card) => !card.hidden && card.attached_to === starHost.instance_id).length
    : 0;
  const cycleStarlight = () => {
    const nextCount = starCount === 0 ? 3 : starCount === 3 ? 5 : starCount === 5 ? 8 : 0;
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    const lumenZone = (player.zones.lumen ?? []).filter((card) => !String(card.instance_id ?? "").startsWith("preview-star-set-"));
    if (nextCount === 0) {
      player.zones.ultimate = (player.zones.ultimate ?? []).filter((card) => String(card.code ?? "").toUpperCase() !== STARLIGHT);
      player.zones.lumen = lumenZone;
    } else {
      const host = { ...fakeCard(STARLIGHT, "별빛의 아이"), zone: "ultimate" } as unknown as BoardCard;
      player.zones.ultimate = [host];
      const sets = Array.from({ length: nextCount }, (_, i) => ({
        ...fakeCard(`PREVIEW-SET-${i}`, `세트 ${i + 1}`),
        instance_id: `preview-star-set-${i}`,
        zone: "lumen",
        attached_to: host.instance_id,
      })) as unknown as typeof lumenZone;
      player.zones.lumen = [...lumenZone, ...sets];
    }
    usePlay.getState().setEnvelope(next);
  };

  /** 내 쪽을 타오로 만든다(캐릭터 id 8, 배틀 카드는 손 판정). 바꾼 상태를 돌려준다 */
  const asTao = (code?: string) => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    player.character = { ...(player.character ?? {}), id: 8, name: "타오" } as typeof player.character;
    const card = player.zones.battle?.[0] as Record<string, unknown> | undefined;
    if (card) {
      card.body = "손";
      if (code) card.code = code;
    }
    usePlay.getState().setEnvelope(next);
    return next;
  };

  const taoJudge = (code: string, result: [string, string]) => {
    const next = asTao(code);
    play(next, [
      {
        type: "battle_judged",
        actor: "system",
        payload: {
          cards: { [me]: { card_code: code, card_instance_id: mine }, [rival]: { card_code: "", card_instance_id: theirs } },
          result: { [me]: result[0], [rival]: result[1] },
        },
      } as unknown as Omit<GameEvent, "seq">,
    ]);
  };

  const taoBeamEffect = () => {
    const next = asTao("UNC-AT-007");
    play(next, [
      {
        type: "effect_resolved",
        actor: me,
        payload: { ability_id: "unc-at-007-n1", card_instance_id: mine, card_label: "패왕포효권-동-", effect_label: "상대 방어 시 자신을 브레이크하면 500 효과 데미지" },
      } as unknown as Omit<GameEvent, "seq">,
    ]);
  };

  const TAO_MODES = ["yin", "yang", "harmony", null] as const;
  const taoState = envelope.state.players[me]?.passive_state ?? {};
  const taoNow = (["harmony", "yin", "yang"] as const).find((key) => (taoState[key] as { value?: unknown } | undefined)?.value === true) ?? null;
  const cycleTao = () => {
    const nextMode = TAO_MODES[(TAO_MODES.indexOf(taoNow) + 1) % TAO_MODES.length];
    const next = asTao();
    const player = next.state.players[me]!;
    const rest = { ...(player.passive_state ?? {}) } as Record<string, unknown>;
    delete rest.yin;
    delete rest.yang;
    delete rest.harmony;
    if (nextMode) rest[nextMode] = { value: true };
    player.passive_state = rest as typeof player.passive_state;
    usePlay.getState().setEnvelope(next);
  };
  const TAO_LABEL = { yin: "음", yang: "양", harmony: "조화" } as const;

  /** 내 쪽을 울프로 만든다(하울링·위압 패시브 상태, 배틀 카드 코드). 바꾼 상태를 돌려준다 */
  const wolfState = envelope.state.players[me]?.passive_state ?? {};
  const howlingNow = Number((wolfState.howling as { count?: number } | undefined)?.count ?? 0);
  const intimidationNow = (wolfState.intimidation as { value?: unknown } | undefined)?.value === true;
  const asWolf = (patch: { howling?: number; intimidation?: boolean; code?: string } = {}) => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    player.character = { ...(player.character ?? {}), id: 5, name: "울프" } as typeof player.character;
    const howling = patch.howling ?? howlingNow;
    const intimidation = patch.intimidation ?? intimidationNow;
    player.passive_state = {
      ...(player.passive_state ?? {}),
      howling: { count: howling, value: howling },
      intimidation: { value: intimidation },
    } as typeof player.passive_state;
    const card = player.zones.battle?.[0] as Record<string, unknown> | undefined;
    if (card && patch.code) card.code = patch.code;
    usePlay.getState().setEnvelope(next);
    return next;
  };
  const wolfEvents = (next: PlayEnvelope, events: Record<string, unknown>[]) =>
    play(next, events as unknown as Omit<GameEvent, "seq">[]);
  const executionOn = nights[me] === envelope.state.turn;

  // ---------------------------------------------------------------- 2차(요한·이제벨·린·무영·부쿠키·핀프·미녕이·CMYK·니아)
  /** 내 배틀 카드를 그 카드로 바꾸고(코드·이름), 내 패시브 상태를 덧붙인다. 바꾼 상태를 돌려준다 */
  const mineAs = (code?: string, name?: string, passive?: Record<string, unknown>, rivalPassive?: Record<string, unknown>) => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    const card = player.zones.battle?.[0] as Record<string, unknown> | undefined;
    if (card && code) card.code = code;
    if (card && name) card.name = name;
    if (passive) player.passive_state = { ...(player.passive_state ?? {}), ...passive } as typeof player.passive_state;
    if (rivalPassive) {
      const target = next.state.players[rival]!;
      target.passive_state = { ...(target.passive_state ?? {}), ...rivalPassive } as typeof target.passive_state;
    }
    usePlay.getState().setEnvelope(next);
    return next;
  };
  const send = (next: PlayEnvelope, events: Record<string, unknown>[]) => play(next, events as unknown as Omit<GameEvent, "seq">[]);
  const judged = (code: string, result: [string, string] = ["hit", "failed_defense"]) =>
    send(mineAs(code), [
      {
        type: "battle_judged",
        actor: "system",
        payload: { cards: { [me]: { card_code: code, card_instance_id: mine }, [rival]: { card_code: "", card_instance_id: theirs } }, result: { [me]: result[0], [rival]: result[1] } },
      },
    ]);
  /** 상대에게 amount씩 n번 데미지(원인: 내 배틀 카드) */
  const hits = (code: string, n: number, amount = 100, character?: string) => {
    const next = mineAs(code);
    if (character) {
      const player = next.state.players[me]!;
      player.character = { ...(player.character ?? {}), name: character };
      usePlay.getState().setEnvelope(next);
    }
    let hp = Number(next.state.players[rival]?.hp ?? 4000);
    const events = Array.from({ length: n }, () => {
      const before = hp;
      hp -= amount;
      return { type: "hp_changed", actor: rival, payload: { before, after: hp, amount: -amount, source: "effect", source_card_instance_id: mine } };
    });
    send(next, events);
  };
  const counterNow = (key: string) => Number((envelope.state.players[me]?.passive_state?.[key] as { count?: number } | undefined)?.count ?? 0);
  const frostOn = (envelope.state.players[rival]?.passive_state?.frost as { value?: unknown } | undefined)?.value === true;

  const guess = (correct: boolean) => {
    const card = envelope.state.players[rival]?.zones.battle?.[0];
    send(mineAs(), [
      { type: "card_guess_resolved", actor: me, payload: { guess: "odd", correct, guess_correct: correct, card: { ...card, face_up: true, hidden: false }, card_instance_id: theirs } },
    ]);
  };
  /** 연타 n번. 실제 엔진처럼 사이사이 기록용 damage_dealt가 끼어 있다 */
  const barrage = (code: string, n: number, amount: number) => {
    const next = mineAs(code);
    let hp = Number(next.state.players[rival]?.hp ?? 4000);
    const events = Array.from({ length: n }, () => {
      const before = hp;
      hp = Math.max(0, hp - amount);
      return [
        { type: "hp_changed", actor: rival, payload: { before, after: hp, amount: hp - before, source: "effect", source_card_instance_id: mine } },
        { type: "damage_dealt", actor: me, payload: { player: rival, amount } },
      ];
    }).flat();
    send(next, events);
  };
  const setCounter = (key: string, count: number) => mineAs(undefined, undefined, { [key]: { count, value: count } });
  const lullaby = (spiders = 3) => {
    const next = mineAs("CB04-AT-027", undefined, { spider_token: { count: 0, value: 0 } });
    const moves = Array.from({ length: spiders }, (_, index) => ({
      type: "card_moved",
      actor: me,
      payload: { from_player: rival, to_player: me, from_zone: "list", to_zone: "lumen", counter_token: "spider_token", card_instance_id: `preview-spider-${index}`, card_label: "거미" },
    }));
    let hp = Number(next.state.players[rival]?.hp ?? 4000);
    const damage = Array.from({ length: spiders + 1 }, (_, index) => {
      const amount = index === 0 ? 400 : 200;
      const before = hp;
      hp -= amount;
      return { type: "hp_changed", actor: rival, payload: { before, after: hp, amount: -amount, source: "effect", source_card_instance_id: mine } };
    });
    send(next, [...moves, ...damage]);
  };
  const chill = () => {
    const next = mineAs("CB04-AT-013");
    const fp = Number(next.state.players[rival]?.fp ?? 10);
    send(next, [{ type: "fp_changed", actor: rival, payload: { before: fp, after: fp - 8, amount: -8, source: "effect", source_card_instance_id: mine } }]);
  };
  /** 내 배틀 카드를 브레이크 존으로(린이면 불씨 묶음이 보이도록 불씨 상태를 붙인다) */
  const breakMine = (rin = false) => {
    const next = mineAs(undefined, undefined, rin ? { ember: { count: Math.max(1, counterNow("ember")), value: Math.max(1, counterNow("ember")) } } : undefined);
    send(next, [
      { type: "card_moved", actor: me, payload: { from_player: me, to_player: me, from_zone: "battle", to_zone: "break", card_instance_id: mine, reason: "break" } },
      { type: "card_broken", actor: me, payload: { card_instance_id: mine, reason: "break" } },
    ]);
  };
  const fpWipe = () => {
    const next = mineAs();
    const fp = Math.max(6, Number(next.state.players[rival]?.fp ?? 0));
    next.state.players[rival]!.fp = fp;
    usePlay.getState().setEnvelope(next);
    const after = structuredClone(next);
    after.state.players[rival]!.fp = 0;
    send(after, [{ type: "fp_changed", actor: rival, payload: { before: fp, after: 0, amount: -fp, source: "effect", source_card_instance_id: mine } }]);
  };
  /** side의 체력을 amount만큼 바꾼다(회복 +, 피해 -) */
  const hpChange = (side: Side, amount: number) => {
    const next = mineAs();
    const before = Math.max(2000, Number(next.state.players[side]?.hp ?? 0));
    next.state.players[side]!.hp = before;
    usePlay.getState().setEnvelope(next);
    const after = structuredClone(next);
    after.state.players[side]!.hp = before + amount;
    send(after, [{ type: "hp_changed", actor: side, payload: { before, after: before + amount, amount, source: "effect", source_card_instance_id: mine } }]);
  };
  const flagOn = (key: string) => (envelope.state.players[me]?.passive_state?.[key] as { value?: unknown } | undefined)?.value === true;
  const toggleFlag = (key: string) => mineAs(undefined, undefined, { [key]: { value: !flagOn(key) } });
  /** 루멘 존에 핀프 파츠(리볼버 런처)를 하나 둔 판에서 그 파츠를 사이드로 떨어뜨린다 */
  const partFall = () => {
    const next = structuredClone(envelope);
    const player = next.state.players[me]!;
    const base = (player.zones.battle?.[0] ?? lumen[0]) as Record<string, unknown> | undefined;
    if (!base) return;
    const part = { ...base, instance_id: "fx-preview-part", code: "RFS-AT-030", name: "R ARM: 리볼버 런처" } as unknown as (typeof lumen)[number];
    player.zones.lumen = [...(player.zones.lumen ?? []).filter((card) => card.instance_id !== part.instance_id), part];
    usePlay.getState().setEnvelope(next);
    send(next, [{ type: "card_moved", actor: me, payload: { from_player: me, to_player: me, from_zone: "lumen", to_zone: "side", card_instance_id: part.instance_id, card_label: "R ARM: 리볼버 런처" } }]);
  };
  /** 내 배틀 카드를 그 카드로 바꿔 owner의 루멘 존으로 옮긴다 */
  const toLumen = (code: string, name: string, owner: Side) => {
    const next = mineAs(code, name);
    send(next, [{ type: "card_moved", actor: me, payload: { from_player: me, to_player: owner, from_zone: "battle", to_zone: "lumen", card_instance_id: mine, card_label: name } }]);
  };

  const battleHint = canBattle ? undefined : "양쪽 배틀 존에 카드가 있는 단계(예: 20-battle)에서 쓸 수 있습니다";
  return (
    <>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => pierce("ST6-004", "guard")}>
        블랙 다트(방어 무시)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => pierce("AWL-AT-042", "guard")}>
        니들 스파이크(방어 무시)
      </button>
      {BALLARE_RIBBON_ENABLED && (
        <button type="button" onClick={ballare}>
          엔드리스 발라레(레디로)
        </button>
      )}
      <button type="button" className={has(CHARM) ? "is-on" : ""} onClick={() => toggle(CHARM, "매혹")}>
        매혹 {has(CHARM) ? "끄기" : "켜기"}
      </button>
      <button type="button" className={has(FEMME) ? "is-on" : ""} onClick={() => toggle(FEMME, "팜므파탈")}>
        팜므파탈 {has(FEMME) ? "끄기" : "켜기"}
      </button>
      <button type="button" onClick={spendBond}>
        은연 1개 쓰기
      </button>
      <button type="button" className={starCount > 0 ? "is-on" : ""} onClick={cycleStarlight}>
        별빛의 아이 세트 {starCount > 0 ? `(${starCount}장)` : "켜기"}
      </button>
      <b className="fx-preview-group">타오</b>
      <button type="button" className={taoNow ? "is-on" : ""} onClick={cycleTao}>
        음양 마크: {taoNow ? TAO_LABEL[taoNow] : "없음"} → 다음
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => taoJudge("AWL-AT-055", ["hit", "failed_defense"])}>
        손 기술 히트(젤리)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => taoJudge("UNC-AT-010", ["guard", "guarded"])}>
        패왕포효권 -발- 방어
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => taoJudge("UNC-AT-007", ["hit", "failed_defense"])}>
        패왕포효권 -동- 히트(빔)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={taoBeamEffect}>
        패왕포효권 -동- ①(빔, 브레이크 이동은 생략)
      </button>
      <b className="fx-preview-group">울프</b>
      <button type="button" onClick={() => asWolf({ howling: (howlingNow + 1) % 6, intimidation: false })}>
        하울링 {howlingNow} → {(howlingNow + 1) % 6}
      </button>
      <button type="button" className={intimidationNow ? "is-on" : ""} onClick={() => asWolf({ howling: 0, intimidation: !intimidationNow })}>
        위압 {intimidationNow ? "끄기" : "켜기"}
      </button>
      <button
        type="button"
        className={executionOn ? "is-on" : ""}
        onClick={() => {
          if (executionOn) {
            useExecutionNight.getState().mark(me, -1);
            return;
          }
          wolfEvents(asWolf(), [
            { type: "effect_resolved", actor: me, payload: { ability_id: "dfr-at-019-n1", card_label: "처형의 밤", effect_label: "이번 턴 상대 체력 500 이하로 만들면 승리" } },
          ]);
        }}
      >
        처형의 밤 {executionOn ? "끄기(턴 넘김)" : "발동"}
      </button>
      <button
        type="button"
        disabled={!canBattle}
        title={battleHint}
        onClick={() =>
          wolfEvents(asWolf({ code: "ST5-004" }), [
            { type: "combo_started", actor: me, payload: { source_card_instance_id: mine, special: false } },
            { type: "combo_ended", actor: me, payload: { used: [] } },
          ])
        }
      >
        펜리르 스틱스 콤보(X자)
      </button>
      <button
        type="button"
        disabled={!canBattle}
        title={battleHint}
        onClick={() =>
          wolfEvents(asWolf({ code: "AWL-AT-038" }), [
            {
              type: "battle_judged",
              actor: "system",
              payload: {
                cards: { [me]: { card_code: "AWL-AT-038", card_instance_id: mine }, [rival]: { card_code: "", card_instance_id: theirs } },
                result: { [me]: "hit", [rival]: "failed_defense" },
              },
            },
          ])
        }
      >
        제트 라이징 히트(긁어 올림)
      </button>
      <button
        type="button"
        onClick={() => wolfEvents(asWolf(), [{ type: "game_finished", actor: "system", payload: { winner: me, reason: "card_effect:dfr-at-019" } }])}
      >
        처형의 밤 특수 승리
      </button>
      <b className="fx-preview-group">요한</b>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => guess(true)}>
        홀짝 선언 적중
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => guess(false)}>
        홀짝 선언 빗나감
      </button>
      <b className="fx-preview-group">이제벨</b>
      <button type="button" onClick={() => mineAs(undefined, undefined, { spider_token: { count: (counterNow("spider_token") + 1) % 9, value: (counterNow("spider_token") + 1) % 9 } })}>
        거미 {counterNow("spider_token")} → {(counterNow("spider_token") + 1) % 9}
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => judged("CB03-AT-024")}>
        스파이더링 브루드 히트(거미줄)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => lullaby()}>
        머시풀 럴러바이(거미 3마리)
      </button>
      <button type="button" onClick={() => setCounter("spider_token", counterNow("spider_token") >= 30 ? 0 : 30)}>
        거미 {counterNow("spider_token") >= 30 ? "30 → 0" : "→ 30"}
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => lullaby(30)}>
        머시풀 럴러바이(거미 30마리)
      </button>
      <b className="fx-preview-group">린</b>
      <button type="button" onClick={() => mineAs(undefined, undefined, { ember: { count: (counterNow("ember") + 1) % 10, value: (counterNow("ember") + 1) % 10 } })}>
        불씨 {counterNow("ember")} → {(counterNow("ember") + 1) % 10}
      </button>
      <button type="button" onClick={() => mineAs(undefined, undefined, { ember: { count: 0, value: 0 } })}>
        불씨 모두 제거
      </button>
      <button type="button" onClick={() => setCounter("ember", 15)}>
        불씨 → 15
      </button>
      <button type="button" onClick={() => setCounter("ember", 30)}>
        불씨 → 30
      </button>
      <b className="fx-preview-group">연타</b>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => barrage("PMP-AT-037", 12, 100)}>
        양극 유성연섬권(100 × 12)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => barrage("DFR-AT-037", 8, 150)}>
        폭우참 8연타(깃털 겹침)
      </button>
      <b className="fx-preview-group">무영</b>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => hits("DFR-AT-037", 3)}>
        폭우참 3연타(깃털)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => judged("RFS-AT-001")}>
        극검 -무영참- 히트
      </button>
      <b className="fx-preview-group">부쿠키</b>
      <button type="button" className={frostOn ? "is-on" : ""} onClick={() => mineAs(undefined, undefined, undefined, { frost: { value: !frostOn } })}>
        상대 서리 {frostOn ? "끄기" : "켜기"}
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={chill}>
        냉기 방출(상대 FP -8)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => judged("CB04-AT-001", ["guard", "guarded"])}>
        설국 방어(눈보라)
      </button>
      <b className="fx-preview-group">핀프</b>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => toLumen("RFS-AT-030", "R ARM: 리볼버 런처", me)}>
        파츠 장착(배틀 카드 → 루멘)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => hits("DFR-AT-040", 3)}>
        스핀 드릴 3연타
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => hits("RFS-AT-025", 2, 100, "핀프")}>
        효과 데미지 100×2(미사일)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => hits("RFS-AT-025", 6, 100, "핀프")}>
        효과 데미지 6연타(미사일)
      </button>
      {packs.map((pack) => (
        <span key={pack.character} style={{ display: "contents" }}>
          <b className="fx-preview-group">{pack.character} (연출 묶음)</b>
          {Object.entries(pack.cards ?? {})
            // 판정 연출만 자동 버튼(연타·FP·이동·콤보는 위 캐릭터별 버튼으로 본다)
            .filter(([, fx]) => fx.judged)
            .map(([code, fx]) => (
            <button key={code} type="button" disabled={!canBattle} title={battleHint ?? code} onClick={() => judged(code)}>
              {fx.name}
            </button>
          ))}
          {Object.entries(pack.states ?? {}).map(([key, fx]) => (
            <button key={key} type="button" className={flagOn(key) ? "is-on" : ""} title={key} onClick={() => toggleFlag(key)}>
              {fx.name}
            </button>
          ))}
        </span>
      ))}
      <b className="fx-preview-group">이동 연출</b>
      <button type="button" onClick={partFall}>
        핀프 파츠 떨어짐
      </button>
      <b className="fx-preview-group">공통</b>
      <button type="button" onClick={() => hpChange(me, 500)}>
        체력 회복
      </button>
      <button type="button" onClick={() => hpChange(rival, -1200)}>
        큰 한 방(1200)
      </button>
      <button type="button" onClick={() => send(mineAs(), [{ type: "game_finished", actor: "system", payload: { winner: me, reason: "hp" } }])}>
        승리(꽃가루)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => breakMine()}>
        브레이크(조각)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => breakMine(true)}>
        린 기술 브레이크(불티→불씨)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => judged("RFS-AT-001", ["opponent_dodge", "dodge"])}>
        회피(바람)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => judged("RFS-AT-001", ["dodge", "dodge"])}>
        서로 회피
      </button>
      <button type="button" onClick={() => send(mineAs(), [{ type: "catch_started", actor: me, payload: { max_speed: 6 } }])}>
        캐치(속도선)
      </button>
      <button type="button" onClick={() => send(mineAs(), [{ type: "catch_started", actor: rival, payload: { max_speed: 3 } }])}>
        상대 캐치
      </button>
      <button type="button" onClick={fpWipe}>
        효과로 상대 FP 0
      </button>
      <b className="fx-preview-group">미녕이 · CMYK</b>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => toLumen("CB03-AT-002", "너 내가 찍었어", rival)}>
        너 내가 찍었어(상대 루멘에 도장)
      </button>
      <button type="button" disabled={!canBattle} title={battleHint} onClick={() => send(mineAs(), [{ type: "card_attached", actor: me, payload: { host_instance_id: mine, card_label: "세트" } }])}>
        CMYK 세트(음표)
      </button>
      {!canBattle && <small>{battleHint}</small>}
    </>
  );
}
