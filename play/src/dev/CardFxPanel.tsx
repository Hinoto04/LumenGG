import { useEffect, useMemo, useRef, useState } from "react";
import { useFx } from "../anim/fx";
import { useCatalog } from "../catalog";
import { loadAllFxPacks, packCardFx } from "../fx/loader";
import type { FxPack } from "../fx/types";
import { plainMarkup } from "../markup";
import type { CardMeta, PlayEnvelope } from "../protocol";
import { perspective, usePlay } from "../store";
import { effectRoutes, playShot, type Hit, type Spend } from "./shot";

/**
 * 개발용(?fixtures): 캐릭터와 카드를 골라 판정·효과 번호마다 연출을 본다.
 * 카드 목록은 play/fixtures/fx-cards.json(scripts/export-play-fixtures.ps1 -FxCards). 재생은 실제 재생기를 거친다.
 */

interface FxCard {
  id: number;
  code: string;
  name: string;
  ch: string;
  chid: number;
  type: string;
  pos: string | null;
  body: string | null;
  f: number | null;
  d: number | null;
  text: string;
  ult: boolean;
  sp: string | null;
  g: (string | null)[];
  img: string | null;
  img_sm: string | null;
  effects: { key: string; label: string; moves?: string[]; spends?: Spend[]; hits?: Hit[] }[];
}

interface CardList {
  cards: FxCard[];
  chars: { id: number; name: string }[];
}

interface Moment {
  key: string;
  label: string;
  effect?: boolean;
  /** 발동에 이어 카드가 옮겨진다 */
  moves?: boolean;
  /** 발동에 이어 카운터·토큰이 없어진다 */
  spends?: boolean;
  /** 발동에 이어 데미지가 들어간다 */
  hits?: boolean;
}

/** 한 순간이 끝나고 다음 순간을 이어 틀기까지(ms, ×1). 효과 카드가 떴다 사라지는 시간을 덮는다 */
const MOMENT_MS = 2700;
/** 카드 하나가 옮겨지는 시간(ms, ×1). 길이 여럿이면 차례로 옮겨진다 */
const MOVE_MS = 1000;
/** 데미지 하나(연타 포함)가 들어가 체력에 닿는 시간(ms, ×1) */
const HIT_MS = 1600;
const SHARED = "세츠메이";

const meta = (card: FxCard) =>
  ({
    card_id: card.id,
    code: card.code,
    name: card.name,
    type: card.type,
    frame: card.f,
    damage: card.d,
    pos: card.pos,
    body: card.body,
    special: card.sp,
    g_top: card.g[0],
    g_mid: card.g[1],
    g_bot: card.g[2],
    ultimate: card.ult,
    character_id: card.chid,
    text: card.text,
    text_label: plainMarkup(card.text),
    img: card.img,
    img_sm: card.img_sm,
    img_lg: card.img,
  }) as CardMeta & { card_id: number };

/** 이 카드에서 볼 수 있는 순간들: 판정 → 효과 번호 → 효과의 결과 */
function momentsOf(card: FxCard): Moment[] {
  const text = `${card.sp ?? ""} ${card.g.filter(Boolean).join(" ")}`;
  const special = (
    [
      ["방어", "guard"],
      ["회피", "dodge"],
      ["상쇄", "clash"],
    ] as const
  )
    .filter(([word]) => text.includes(word))
    .map(([label, key]) => ({ key, label }));
  const list: Moment[] = [];
  if (card.type === "공격") {
    list.push({ key: "hit", label: "히트" }, { key: "counter", label: "카운터" }, ...special, { key: "guarded", label: "막힘" }, { key: "opponent_dodge", label: "빗나감" }, { key: "combo", label: "콤보" });
  } else if (card.type === "수비") list.push(...(special.length ? special : [{ key: "dodge", label: "회피" }]));
  else list.push({ key: "place", label: "루멘에 놓임" });
  const upper = card.code.toUpperCase();
  if (upper === "DFR-AT-027") {
    list.push({ key: "persist:3", label: "지속 모습 (세트 3장)" }, { key: "persist:5", label: "지속 모습 (세트 5장)" });
  } else if (upper === "CB01-AT-020") {
    list.push({ key: "persist:lumen", label: "루멘 지속 모습 (배경·은연)" });
  } else if (upper === "AWL-SP-003") {
    list.push({ key: "persist:lumen", label: "루멘 지속 모습 (특성 무효·연기)" });
  } else if (upper === "CB03-AT-002") {
    list.push({ key: "persist:lumen", label: "상대 루멘 지속 모습" });
  }
  for (const { key, label, moves, spends, hits } of card.effects) {
    const number = /^n([1-9])$/.exec(key);
    list.push({ key: `fx:${key}`, label: `${number ? "①②③④⑤⑥⑦⑧⑨"[Number(number[1]) - 1] : `[${key}]`} ${plainMarkup(label)}`, effect: true, moves: effectRoutes(card.code, key, moves).length > 0, spends: !!spends?.length, hits: !!hits?.length });
  }
  const fx = packCardFx(card.code);
  if (fx?.guessed?.right?.length) list.push({ key: "right", label: "맞힘" });
  if (fx?.guessed?.wrong?.length) list.push({ key: "wrong", label: "빗나간 예측" });
  if (fx?.healed) list.push({ key: "healed", label: "회복" });
  if (fx?.fpGained) list.push({ key: "fpGained", label: "FP 얻음" });
  if (fx?.backlash) list.push({ key: "backlash", label: "자신이 데미지" });
  if (fx?.hit) list.push({ key: "extra", label: "효과 데미지" });
  return list;
}

export function CardFxPanel() {
  const [list, setList] = useState<CardList | null>(null);
  const [missing, setMissing] = useState(false);
  const [packs, setPacks] = useState<FxPack[] | null>(null);
  const [owner, setOwner] = useState("");
  const [user, setUser] = useState("");
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<FxCard | null>(null);
  const [side, setSide] = useState<"me" | "opp">("me");
  const [states, setStates] = useState<string[]>([]);
  const [now, setNow] = useState<{ card: number; moment: string } | null>(null);
  const timer = useRef<number | undefined>(undefined);
  /** 카드를 놓기 전 픽스처 판. 단계나 자리를 바꾸면 새 판을 쓴다 */
  const base = useRef<PlayEnvelope | null>(null);
  const envelope = usePlay((state) => state.envelope);

  useEffect(() => {
    if (envelope && !("fx_shot" in envelope)) base.current = structuredClone(envelope);
  }, [envelope]);

  useEffect(() => {
    void loadAllFxPacks().then(setPacks);
    fetch("/__fixtures/fx-cards.json")
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error())))
      .then((data: CardList) => {
        setList(data);
        setOwner(data.chars.find((item) => item.name !== SHARED)?.name ?? data.chars[0]?.name ?? "");
      })
      .catch(() => setMissing(true));
    return () => window.clearTimeout(timer.current);
  }, []);

  const shown = useMemo(() => {
    const word = search.trim().toLowerCase();
    return (list?.cards ?? []).filter((card) => (word ? `${card.name} ${card.code}`.toLowerCase().includes(word) : card.ch === owner));
  }, [list, owner, search]);

  if (missing) return <small>카드 목록이 없습니다. .\scripts\export-play-fixtures.ps1 -FxCards 를 실행하세요.</small>;
  if (!list || !packs) return <small>불러오는 중…</small>;

  /** 카드를 쓰는 캐릭터. 공용 카드(세츠메이)는 고른 캐릭터가 쓴다 */
  const userOf = (card: FxCard) => {
    const name = card.ch === SHARED ? user || list.chars.find((item) => item.name !== SHARED)!.name : card.ch;
    return list.chars.find((item) => item.name === name)!;
  };
  const character = picked ? userOf(picked) : null;
  const stateList = Object.entries(packs.find((pack) => pack.character === character?.name)?.states ?? {});

  const stop = () => {
    window.clearTimeout(timer.current);
    setNow(null);
  };

  /** 순간들을 차례로 튼다 */
  const run = (queue: { card: FxCard; moment: string }[]) => {
    window.clearTimeout(timer.current);
    const [first, ...rest] = queue;
    if (!first || !base.current) {
      setNow(null);
      return;
    }
    const { card, moment } = first;
    const { moves, spends, hits } = card.effects.find((item) => `fx:${item.key}` === moment) ?? {};
    // 다음 카드의 그림까지 미리 받아 둔다
    const next = rest.find((item) => item.card !== card)?.card;
    const needed = [card, ...(next ? [next] : [])];
    const { me, opp } = perspective(base.current);
    const foe = base.current.state.players[side === "me" ? opp : me];
    // 상대 배틀 존이 빈 단계라면 상대 캐릭터의 첫 공격 카드를 놓는다
    const rival = foe?.zones.battle?.length ? undefined : (list.cards.find((item) => item.chid === Number(foe?.character?.id) && item.type === "공격") ?? list.cards.find((item) => item.type === "공격"));
    if (rival) needed.push(rival);
    useCatalog.getState().merge(Object.fromEntries(needed.map((item) => [String(item.id), meta(item)])));
    setPicked(card);
    setNow({ card: card.id, moment });
    playShot(base.current, { card: meta(card), character: userOf(card), moment, side, states: card === picked ? states : [], rival: rival && meta(rival), moves, spends, hits });
    timer.current = window.setTimeout(() => run(rest), (MOMENT_MS + (moment.startsWith("fx:") ? effectRoutes(card.code, moment.slice(3), moves).length * MOVE_MS + (spends?.length ? MOVE_MS : 0) + (hits?.length ?? 0) * HIT_MS : 0)) / Math.max(1, useFx.getState().speed));
  };
  const all = (cards: FxCard[]) => cards.flatMap((card) => momentsOf(card).map((moment) => ({ card, moment: moment.key })));

  const pick = (card: FxCard) => {
    stop();
    if (card.ch !== picked?.ch) setStates([]);
    setPicked(card);
    useCatalog.getState().merge({ [String(card.id)]: meta(card) });
  };

  return (
    <>
      <div className="fx-cards-row">
        <select value={owner} onChange={(event) => (setOwner(event.target.value), setSearch(""))} aria-label="캐릭터">
          {list.chars.map((item) => (
            <option key={item.id}>{item.name}</option>
          ))}
        </select>
        <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="카드 이름·코드" aria-label="카드 찾기" />
      </div>
      <div className="fx-cards-list">
        {shown.map((card) => (
          <button key={card.id} type="button" className={card.id === picked?.id ? "is-on" : ""} title={card.code} onClick={() => pick(card)}>
            {card.img_sm && <img src={card.img_sm} alt="" loading="lazy" />}
            {card.name}
            <small>{search ? card.ch : card.type}</small>
          </button>
        ))}
        {!shown.length && <small>맞는 카드가 없습니다.</small>}
      </div>
      <div className={`fx-cards-row fx-cards-side is-${side}`}>
        <button type="button" className={side === "me" ? "is-on" : ""} onClick={() => setSide("me")}>
          내가 사용
        </button>
        <button type="button" className={side === "opp" ? "is-on" : ""} onClick={() => setSide("opp")}>
          상대가 사용
        </button>
      </div>
      {picked ? (
        <>
          <b className="fx-preview-group">{picked.name}</b>
          {picked.ch === SHARED && (
            <select value={character?.name} onChange={(event) => (setUser(event.target.value), setStates([]))} aria-label="공용 카드를 쓰는 캐릭터">
              {list.chars
                .filter((item) => item.name !== SHARED)
                .map((item) => (
                  <option key={item.id}>{item.name}</option>
                ))}
            </select>
          )}
          <div className={`fx-cards-moments ${now ? "is-playing" : ""}`}>
            {momentsOf(picked).map((moment) => (
              <button
                key={moment.key}
                type="button"
                className={`${moment.effect ? "is-effect" : ""} ${now?.card === picked.id && now.moment === moment.key ? "is-on" : ""}`}
                onClick={() => run([{ card: picked, moment: moment.key }])}
              >
                {moment.label}
                {(moment.moves || moment.spends || moment.hits) && <small> · {[moment.moves && "이동", moment.spends && "제거", moment.hits && "데미지"].filter(Boolean).join("·")}까지</small>}
              </button>
            ))}
          </div>
          {stateList.length > 0 && (
            <>
              <b className="fx-preview-group">{character?.name} 상태를 켜고 보기</b>
              <div className="fx-cards-moments">
                {stateList.map(([key, fx]) => (
                  <button
                    key={key}
                    type="button"
                    className={states.includes(key) ? "is-on" : ""}
                    onClick={() => setStates((old) => (old.includes(key) ? old.filter((item) => item !== key) : [...old, key]))}
                  >
                    {fx.name}
                  </button>
                ))}
              </div>
            </>
          )}
          <div className="fx-cards-row">
            <button type="button" onClick={() => run(all([picked]))}>
              이 카드 모두
            </button>
            <button type="button" onClick={() => run(all(shown.slice(Math.max(0, shown.findIndex((card) => card.id === picked.id)))))}>
              여기부터 끝까지
            </button>
            <button type="button" disabled={!now} onClick={stop}>
              멈춤
            </button>
          </div>
        </>
      ) : (
        <small>카드를 고르면 판정과 효과마다 재생 버튼이 나옵니다.</small>
      )}
    </>
  );
}
