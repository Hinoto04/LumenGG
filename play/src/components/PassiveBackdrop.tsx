import { stream } from "../anim/particles";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { effectUrl } from "../anim/boardFx";
import {
  backdropFor,
  backdropUrl,
  bondDue,
  FOCUS,
  TALL_VARIANTS,
  taoMode,
  useBackdropSettings,
  useExecutionNight,
  wolfState,
  type Backdrop,
  type TaoMode,
  type WolfState,
} from "../backdrops";
import type { PlayerState, Side } from "../protocol";
import { playFxSound } from "../sound/sfx";
import { StateAuras } from "./StateAuras";

/**
 * 필드가 이 비율(가로/세로)보다 좁으면 「세로 화면」으로 본다. 휴대폰 세로는 약 1.3, 가로·PC는 5 이상.
 * 21:9 그림을 꽉 채우면(cover) 세로 화면에서 좌우가 잘려 양옆 모양이 사라지므로,
 * 세로 전용 그림(<이름>_tall)이 있으면 그것을, 없으면 넓은 그림을 잘리지 않게(contain) 그린다.
 */
const TALL_RATIO = 2.2;

/** 플레이어가 고른 대전판. 패시브 배경보다 뒤에 깔고, 배경 그림을 끄면 상대의 것도 함께 사라진다. */
export function FieldBoard({ background }: { background?: string }) {
  const enabled = useBackdropSettings((state) => state.enabled);
  if (!enabled || !background) return null;
  return <div className="field-board" style={{ background }} aria-hidden="true" />;
}

/** 필드 뒤에 까는 패시브 배경. 클릭·드래그를 가로채지 않고, 상태가 바뀌면 천천히 교차한다. */
export function PassiveBackdrop({ player, side, turn, mine, negated }: { player: PlayerState; side: Side; turn: number; mine?: boolean; negated?: boolean }) {
  const enabled = useBackdropSettings((state) => state.enabled);
  const nights = useExecutionNight((state) => state.nights);
  const wolf = enabled ? wolfState(player, side, turn, nights) : null;
  const backdrop = enabled ? backdropFor(player, negated) : null;
  const bond = player.passive_state?.hidden_bond;
  const bondCount = bond && typeof bond === "object" ? Number((bond as { count?: unknown; value?: unknown }).count ?? (bond as { value?: unknown }).value) : NaN;
  const ref = useRef<HTMLDivElement>(null);
  const [tall, setTall] = useState(false);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const measure = () => {
      const { width, height } = element.getBoundingClientRect();
      if (width > 0 && height > 0) setTall(width / height < TALL_RATIO);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const spiders = enabled && player.passive_state?.spider_token != null;
  return (
    <>
      <div ref={ref} className={`passive-backdrop ${mine ? "is-me" : "is-opp"}`} aria-hidden="true">
        <AnimatePresence>
          {backdrop && <BackdropImage key={`${backdrop.id}-${tall}`} backdrop={backdrop} tall={tall} />}
        </AnimatePresence>
        {enabled && <TaoMarks mode={taoMode(player)} dim={!!negated} />}
        {wolf && <WolfScene wolf={wolf} side={side} dim={!!negated} />}
        {enabled && player.passive_state?.ember != null && <EmberLights count={counterOf(player, "ember", COUNTER_LIMIT)} dim={!!negated} />}
        {enabled && <StateAuras player={player} mine={!!mine} dim={!!negated} box={ref} />}
        {enabled && Number.isFinite(bondCount) && <BondLights count={Math.max(0, Math.min(BOND_SLOTS, bondCount))} due={bondDue(player)} dim={!!negated} />}
      </div>
      {/* 거미처럼 어두운(불투명) 그림은 screen 합성이면 사라지므로 따로 보통 합성 층에 둔다 */}
      {spiders && (
        <div className="passive-overlay" aria-hidden="true">
          <SpiderThreads count={counterOf(player, "spider_token", COUNTER_LIMIT)} dim={!!negated} />
        </div>
      )}
    </>
  );
}

function BackdropImage({ backdrop, tall }: { backdrop: Backdrop; tall: boolean }) {
  const candidates = backdrop.slugs.flatMap((slug) => {
    if (!tall) return [{ slug, fit: "cover" }];
    const variant = `${slug}_tall`;
    return TALL_VARIANTS.has(variant) ? [{ slug: variant, fit: "cover" }, { slug, fit: "contain" }] : [{ slug, fit: "contain" }];
  });
  const [index, setIndex] = useState(0);
  const current = candidates[index];
  if (!current) return null;
  return (
    <motion.img
      className={`passive-backdrop-img is-${current.fit}`}
      src={backdropUrl(current.slug)}
      alt=""
      draggable={false}
      style={current.fit === "cover" && FOCUS[current.slug] ? { objectPosition: FOCUS[current.slug] } : undefined}
      initial={{ opacity: 0 }}
      animate={{ opacity: backdrop.strength }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.8, ease: "easeOut" }}
      // 아직 만들지 않은 이미지면 다음 후보로, 후보가 없으면 그리지 않는다.
      onError={() => setIndex((value) => value + 1)}
    />
  );
}

/*
 * 타오 음양 마크: 필드 양쪽에 같은 마크. 반쪽(태극의 올챙이 모양)은 지름 100 기준 좌표.
 * 양(주황)은 왼쪽 반에 머리가 아래, 음(파랑)은 오른쪽 반에 머리가 위. 둘이 맞물리면 원이 된다.
 * 각 반쪽의 머리에는 눈(구멍)이 있고, 조화일 때만 상대 반쪽이 그 구멍을 자기 색 점으로 채운다.
 */
const YANG_HALF = "M50 0 A50 50 0 0 0 50 100 A25 25 0 0 0 50 50 A25 25 0 0 1 50 0 Z M50 68 A7 7 0 1 0 50 82 A7 7 0 1 0 50 68 Z";
const YIN_HALF = "M50 100 A50 50 0 0 0 50 0 A25 25 0 0 0 50 50 A25 25 0 0 1 50 100 Z M50 18 A7 7 0 1 0 50 32 A7 7 0 1 0 50 18 Z";
const HALF_ORIGIN = { transformBox: "view-box", transformOrigin: "50px 50px" } as const;

function TaoMarks({ mode, dim }: { mode: TaoMode | null; dim: boolean }) {
  if (!mode) return null;
  const yang = mode !== "yin";
  const yin = mode !== "yang";
  return (
    <div className={`tao-marks is-${mode} ${dim ? "is-dim" : ""}`}>
      {[0, 1].map((index) => (
        <svg key={index} className="tao-mark" viewBox="-6 -6 112 112">
          <defs>
            <radialGradient id={`tao-yang-${index}`} cx="35%" cy="30%" r="80%">
              <stop offset="0" stopColor="#fff1d6" />
              <stop offset="0.45" stopColor="#ffab5c" />
              <stop offset="1" stopColor="#e2541f" />
            </radialGradient>
            <radialGradient id={`tao-yin-${index}`} cx="65%" cy="70%" r="80%">
              <stop offset="0" stopColor="#e4e8ff" />
              <stop offset="0.45" stopColor="#8d96ff" />
              <stop offset="1" stopColor="#4b3fc4" />
            </radialGradient>
          </defs>
          <g className="tao-mark-spin">
            <AnimatePresence>
              {yang && (
                <motion.g
                  key="yang"
                  style={HALF_ORIGIN}
                  initial={{ opacity: 0, rotate: -150, scale: 0.7 }}
                  animate={{ opacity: 1, rotate: 0, scale: 1 }}
                  exit={{ opacity: 0, rotate: 120, scale: 0.7 }}
                  transition={{ duration: 1.1, ease: [0.2, 0.8, 0.3, 1] }}
                >
                  <path d={YANG_HALF} fill={`url(#tao-yang-${index})`} fillRule="evenodd" className="tao-half is-yang" />
                </motion.g>
              )}
              {yin && (
                <motion.g
                  key="yin"
                  style={HALF_ORIGIN}
                  initial={{ opacity: 0, rotate: 150, scale: 0.7 }}
                  animate={{ opacity: 1, rotate: 0, scale: 1 }}
                  exit={{ opacity: 0, rotate: -120, scale: 0.7 }}
                  transition={{ duration: 1.1, ease: [0.2, 0.8, 0.3, 1] }}
                >
                  <path d={YIN_HALF} fill={`url(#tao-yin-${index})`} fillRule="evenodd" className="tao-half is-yin" />
                </motion.g>
              )}
            </AnimatePresence>
            {/* 조화: 맞물린 뒤 눈을 서로의 색으로 채우고 테두리가 빛난다 */}
            <AnimatePresence>
              {mode === "harmony" && (
                <motion.g key="union" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ delay: 0.8, duration: 0.6 }}>
                  <circle cx="50" cy="25" r="7" fill={`url(#tao-yang-${index})`} />
                  <circle cx="50" cy="75" r="7" fill={`url(#tao-yin-${index})`} />
                  <circle className="tao-ring" cx="50" cy="50" r="51.5" fill="none" />
                </motion.g>
              )}
            </AnimatePresence>
          </g>
        </svg>
      ))}
    </div>
  );
}

/*
 * 울프: 하울링 카운터는 필드 오른쪽 빈 자리의 푸른 상흔으로 센다(1~4개째는 세로로 나란히, 5개째는 네 줄을 가로지른다).
 * 위압이면 상흔이 지워지고 푸른 밤하늘이 깔리며 달이 떠오른다. 처형의 밤이 발동한 턴에는 붉은 밤이 된다.
 * 그림(wolf_scar·wolf_moon·wolf_night_*)이 아직 없으면 CSS로 그린 대체 모양을 쓴다.
 */
const SCAR_SLOTS = 5;

function WolfScene({ wolf, side, dim }: { wolf: WolfState; side: Side; dim: boolean }) {
  const finale = useExecutionNight((state) => state.finale === side);
  return (
    <div className={`wolf-scene ${dim ? "is-dim" : ""}`}>
      <AnimatePresence>{!wolf.night && <WolfScars key="scars" count={wolf.howling} />}</AnimatePresence>
      <AnimatePresence>{wolf.night && <WolfNight key="night" tone={wolf.night} moon={wolf.moon} finale={finale} />}</AnimatePresence>
    </div>
  );
}

function WolfScars({ count }: { count: number }) {
  return (
    <motion.div
      className="wolf-scars"
      // 위압으로 한꺼번에 지워질 때: 확 밝아졌다가 흩어진다
      exit={{ opacity: [1, 1, 0], filter: ["brightness(1) blur(0px)", "brightness(2.4) blur(0px)", "brightness(1) blur(6px)"] }}
      transition={{ duration: 0.7, times: [0, 0.25, 1] }}
    >
      {Array.from({ length: SCAR_SLOTS }, (_, index) => (
        <AnimatePresence key={index}>
          {index < count && (
            <motion.span
              className={`wolf-scar ${index === SCAR_SLOTS - 1 ? "is-cross" : `is-${index}`}`}
              // 위에서 아래로 그어진다(가로 상흔은 돌려 놓았으므로 왼쪽에서 오른쪽으로)
              initial={{ clipPath: "inset(0% 0% 100% 0%)", opacity: 1, filter: "brightness(2.2)" }}
              animate={{ clipPath: "inset(0% 0% 0% 0%)", opacity: 1, filter: "brightness(1)" }}
              exit={{ opacity: 0, filter: "brightness(2) blur(4px)" }}
              transition={{ clipPath: { duration: 0.32, ease: [0.5, 0, 0.2, 1] }, filter: { duration: 0.9 }, opacity: { duration: 0.5 } }}
            >
              <FxImage name="wolf_scar" fallback="wolf-scar-line" />
            </motion.span>
          )}
        </AnimatePresence>
      ))}
    </motion.div>
  );
}

function WolfNight({ tone, moon, finale }: { tone: "blue" | "red"; moon: boolean; finale: boolean }) {
  return (
    <motion.div
      className={`wolf-night is-${tone}`}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      // 꺼질 때는 달이 먼저 지고 하늘이 뒤따라 사라진다
      exit={{ opacity: 0, transition: { duration: 1.1, delay: 0.7 } }}
      transition={{ duration: 1.2, ease: "easeOut" }}
    >
      <SkyImage slug="wolf_night_blue" tone="blue" visible={tone === "blue"} />
      <SkyImage slug="wolf_night_red" tone="red" visible={tone === "red"} />
      <AnimatePresence>
        {moon && (
          <motion.div
            key="moon"
            className="wolf-moon-rise"
            initial={{ y: "75%", opacity: 0 }}
            animate={{ y: "0%", opacity: 1 }}
            exit={{ y: "75%", opacity: 0 }}
            transition={{ duration: 1.8, ease: [0.2, 0.7, 0.3, 1], delay: 0.3 }}
          >
            <span className={`wolf-moon ${finale ? "is-finale" : ""}`}>
              <FxImage name="wolf_moon" fallback="wolf-moon-disc" />
            </span>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  );
}

/** 하늘 그림 두 장을 겹쳐 두고 색(위압 파랑 ↔ 처형의 밤 빨강)만 교차한다 */
function SkyImage({ slug, tone, visible }: { slug: string; tone: "blue" | "red"; visible: boolean }) {
  const [missing, setMissing] = useState(false);
  const style = { opacity: visible ? 1 : 0 };
  if (missing) return <i className={`wolf-sky wolf-sky-fallback is-${tone}`} style={style} />;
  return <img className="wolf-sky" src={backdropUrl(slug)} alt="" draggable={false} style={style} onError={() => setMissing(true)} />;
}

/** 연출 그림(effects/). 아직 없으면 CSS 대체 모양 */
function FxImage({ name, fallback }: { name: string; fallback: string }) {
  const [missing, setMissing] = useState(false);
  if (missing) return <i className={fallback} />;
  return <img src={effectUrl(name)} alt="" draggable={false} onError={() => setMissing(true)} />;
}

function counterOf(player: PlayerState, key: string, max: number): number {
  const entry = player.passive_state?.[key] as { count?: unknown; value?: unknown } | undefined;
  const value = Number(entry?.count ?? entry?.value);
  return Number.isFinite(value) ? Math.max(0, Math.min(max, value)) : 0;
}

/** 카운터 표시에서 셀 수 있는 최대값(그 이상은 같은 모양) */
const COUNTER_LIMIT = 999;

/** 많을 때 붙는 정확한 개수 표시 */
function CountTag({ count, className }: { count: number; className: string }) {
  return (
    <AnimatePresence>
      {count > 0 && (
        <motion.b
          key="tag"
          className={`counter-tag ${className}`}
          initial={{ opacity: 0, scale: 0.6 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.6 }}
        >
          <motion.span key={count} initial={{ scale: 1.5 }} animate={{ scale: 1 }} transition={{ duration: 0.25 }}>
            ×{count}
          </motion.span>
        </motion.b>
      )}
    </AnimatePresence>
  );
}

/** 0~1 사이 고정 난수(자리마다 같은 값) */
function seeded(index: number, salt: number): number {
  const value = Math.sin(index * 12.9898 + salt * 78.233) * 43758.5453;
  return value - Math.floor(value);
}

/** 린 불씨: 큰 불씨 칸 수. 넘는 만큼은 작은 불티가 피어오르고(최대 EMBER_SPARKS) 개수 표시가 붙는다 */
const EMBER_SLOTS = 9;
const EMBER_SPARKS = 24;

/** 불씨 자리: [가로, 세로(vmin), 크기]. 앞의 것부터 켜지며, 가운데에서 바깥으로 느슨하게 퍼진 무리 */
const EMBER_LAYOUT: [number, number, number][] = [
  [0, 0.6, 1.1],
  [-5.4, 1.6, 1],
  [5.2, 1.2, 1],
  [-2.6, -4.2, 0.82],
  [2.9, -4.6, 0.8],
  [-10.6, 0, 0.92],
  [10.2, -0.4, 0.9],
  [-15.2, 2.4, 0.78],
  [14.8, 2, 0.76],
];

/** 불꽃 그라디언트(한 번만 정의하고 모든 불꽃이 같이 쓴다) */
function EmberDefs() {
  return (
    <svg className="ember-defs" width="0" height="0" aria-hidden>
      <defs>
        <linearGradient id="ember-outer" x1="0" y1="1" x2="0" y2="0">
          <stop offset="0" stopColor="#ff5a12" />
          <stop offset="0.55" stopColor="#ff2d0a" />
          <stop offset="1" stopColor="#b3120a" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="ember-mid" x1="0" y1="1" x2="0" y2="0">
          <stop offset="0" stopColor="#ffd04a" />
          <stop offset="0.6" stopColor="#ff8a1c" />
          <stop offset="1" stopColor="#ff5a12" stopOpacity="0" />
        </linearGradient>
        <radialGradient id="ember-core" cx="0.5" cy="0.62" r="0.5">
          <stop offset="0" stopColor="#fffbe8" />
          <stop offset="0.55" stopColor="#ffe9a0" />
          <stop offset="1" stopColor="#ffc14a" stopOpacity="0" />
        </radialGradient>
      </defs>
    </svg>
  );
}

/** 바깥 붉은 불꽃, 가운데 주황 불꽃, 흰 심지가 각자 다른 박자로 일렁인다 */
function EmberFire() {
  return (
    <svg className="ember-fire" viewBox="0 0 40 64" aria-hidden>
      <path
        className="ember-fire-outer"
        fill="url(#ember-outer)"
        d="M20 62C9 62 3 53 4 43C5 33 12 29 13 19C18 24 18 30 21 32C22 22 26 12 24 1C34 11 39 27 37 41C36 54 30 62 20 62Z"
      />
      <path
        className="ember-fire-mid"
        fill="url(#ember-mid)"
        d="M20 61C12 61 8 54 9 47C10 40 15 36 16 29C19 33 19 37 22 38C23 31 25 24 24 16C31 24 33 34 32 44C31 54 27 61 20 61Z"
      />
      <ellipse className="ember-fire-core" fill="url(#ember-core)" cx="20" cy="50" rx="7.5" ry="10.5" />
    </svg>
  );
}

/**
 * 린: 불씨 카운터 개수만큼 필드 오른쪽에 불씨가 켜진다.
 */
function EmberLights({ count, dim }: { count: number; dim: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const lit = count > 0 && !dim;
  const many = count > EMBER_SLOTS;
  // 불꽃마다 파티클 불길이 계속 타오르고, 그 위로 잔불이 피어오른다(anim/particles.ts). 많을수록 세다
  useEffect(() => {
    if (!lit) return;
    const fires = (lift: number) => () =>
      Array.from(box.current?.querySelectorAll<SVGElement>(".ember-fire") ?? [], (fire) => {
        const rect = fire.getBoundingClientRect();
        // 불꽃 크기(슬롯마다 다르다)에 맞춰 불길 크기도 바꾼다
        return { x: rect.left + rect.width / 2, y: rect.top + rect.height * lift, scale: Math.max(0.5, rect.height / (Math.min(window.innerWidth, window.innerHeight) * 0.058)) };
      });
    const stops = [
      stream(fires(0.74), "flame", many ? 80 : 64),
      stream(fires(0.3), "ember", many ? 4 : 2.6),
    ];
    return () => stops.forEach((stop) => stop());
  }, [lit, many]);
  const shown = count;
  const sparks = Math.min(EMBER_SPARKS, Math.max(0, shown - EMBER_SLOTS));
  const blaze = shown >= 15 ? "is-blaze" : shown > EMBER_SLOTS ? "is-many" : "";
  return (
    <div ref={box} className={`ember-lights ${dim ? "is-dim" : ""} ${blaze}`}>
      <span className="ember-sparks">
        {Array.from({ length: EMBER_SPARKS }, (_, index) => (
          <i
            key={index}
            className={`ember-spark ${index < sparks ? "is-on" : ""}`}
            style={
              {
                "--x": `${(seeded(index, 1) * 100).toFixed(1)}%`,
                "--rise": `${(5 + seeded(index, 2) * 9).toFixed(1)}vmin`,
                "--delay": `${(-seeded(index, 3) * 2.4).toFixed(2)}s`,
                "--size": `${(0.6 + seeded(index, 4) * 0.7).toFixed(2)}vmin`,
              } as CSSProperties
            }
          />
        ))}
      </span>
      <EmberDefs />
      {EMBER_LAYOUT.map(([x, y, size], index) => (
        <span
          key={index}
          className="ember-slot"
          style={
            {
              "--i": index,
              "--x": `${x}vmin`,
              "--y": `${y}vmin`,
              "--size": size,
            } as CSSProperties
          }
        >
          <AnimatePresence>
            {index < shown && (
              <motion.span
                className="ember-flame"
                initial={{ opacity: 0, scale: 0.1, y: 12 }}
                animate={{ opacity: 1, scale: 1, y: 0 }}
                exit={{ opacity: 0, scale: 0.1, y: -10, transition: { duration: 0.35 } }}
                transition={{ type: "spring", stiffness: 260, damping: 16 }}
              >
                <span className="ember-bob">
                  <i className="ember-glow" />
                  <EmberFire />
                </span>
              </motion.span>
            )}
          </AnimatePresence>
        </span>
      ))}
      <CountTag count={count > EMBER_SLOTS ? count : 0} className="ember-tag" />
    </div>
  );
}

/** 이제벨 거미: 실에 매달린 큰 거미 수. 넘는 만큼은 거미줄 위에 작은 거미가 모이고(최대 SPIDER_SWARM) 개수 표시가 붙는다 */
const SPIDER_SLOTS = 8;
const SPIDER_SWARM = 22;
/** 거미가 매달린 실 길이(필드 높이 대비 %) */
const SPIDER_DROPS = [38, 62, 30, 54, 70, 42, 58, 34];

/** 이제벨: 거미 토큰 개수만큼 필드 오른쪽 위에서 거미가 실을 타고 내려온다. 줄면 위로 올라간다 */
function SpiderThreads({ count, dim }: { count: number; dim: boolean }) {
  const swarm = Math.min(SPIDER_SWARM, Math.max(0, count - SPIDER_SLOTS));
  return (
    <div className={`spider-threads ${dim ? "is-dim" : ""}`}>
      <span className="spider-swarm">
        <AnimatePresence>
          {Array.from({ length: swarm }, (_, index) => (
            <motion.span
              key={index}
              className="spider-crawler"
              style={
                {
                  left: `${(seeded(index, 5) * 92).toFixed(1)}%`,
                  top: `${(seeded(index, 6) * 88).toFixed(1)}%`,
                  rotate: `${Math.round(seeded(index, 7) * 360)}deg`,
                  "--delay": `${(-seeded(index, 8) * 3).toFixed(2)}s`,
                } as CSSProperties
              }
              initial={{ opacity: 0, scale: 0.2 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.2 }}
              transition={{ duration: 0.3 }}
            >
              <FxImage name="jezebel_spiderling" fallback="spider-fallback" />
            </motion.span>
          ))}
        </AnimatePresence>
      </span>
      {Array.from({ length: SPIDER_SLOTS }, (_, index) => (
        <span
          key={index}
          className="spider-slot"
          style={
            {
              "--i": index,
              "--drop": `${SPIDER_DROPS[index]}%`,
            } as CSSProperties
          }
        >
          <AnimatePresence>
            {index < count && (
              <motion.span
                className="spider-hang"
                initial={{ y: "-110%", opacity: 0 }}
                animate={{ y: "0%", opacity: 1 }}
                exit={{ y: "-110%", opacity: 0 }}
                transition={{
                  type: "spring",
                  stiffness: 140,
                  damping: 11,
                  delay: 0.05,
                }}
              >
                <FxImage name="jezebel_spiderling" fallback="spider-fallback" />
              </motion.span>
            )}
          </AnimatePresence>
        </span>
      ))}
      <CountTag count={count > SPIDER_SLOTS ? count : 0} className="spider-tag" />
    </div>
  );
}

/** 매튜드 은연 카운터 상한 */
const BOND_SLOTS = 3;
/** 여러 개를 한 번에 쓰면(속도 변화 등) 하나씩 이 간격으로 끈다(ms) */
const BOND_STEP_MS = 320;

/**
 * 비올라 매튜드: 은연 카운터 개수만큼 배경에 등불이 켜진다.
 * 카운터를 쓰면 오른쪽 것부터 하나씩 불꽃이 확 일었다가 꺼지고, 얻으면 하나씩 켜진다.
 * 팜므파탈이 있으면 다음 리커버리 페이즈에 소모될 것(오른쪽부터 due개)이 어두워졌다 밝아졌다 한다.
 */
function BondLights({ count, due, dim }: { count: number; due: number; dim: boolean }) {
  const [shown, setShown] = useState(count);
  const shownRef = useRef(count);
  useEffect(() => {
    if (count === shownRef.current) return;
    const timers: ReturnType<typeof setTimeout>[] = [];
    const step = () => {
      const next = shownRef.current + (count > shownRef.current ? 1 : -1);
      if (next < shownRef.current) playFxSound("viola_bond_out");
      shownRef.current = next;
      setShown(next);
      if (next !== count) timers.push(setTimeout(step, BOND_STEP_MS));
    };
    step();
    return () => timers.forEach(clearTimeout);
  }, [count]);
  return (
    <div className={`bond-lights ${dim ? "is-dim" : ""}`}>
      {Array.from({ length: BOND_SLOTS }, (_, index) => (
        <span key={index} className="bond-slot">
          <AnimatePresence>
            {index < shown && (
              <motion.i
                className={`bond-flame ${index >= shown - due ? "is-due" : ""}`}
                initial={{ opacity: 0, scale: 0.3 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: [1, 1, 0], scale: [1, 1.9, 0.2], transition: { duration: 0.55, times: [0, 0.3, 1] } }}
                transition={{ duration: 0.45, ease: "easeOut" }}
              />
            )}
          </AnimatePresence>
        </span>
      ))}
    </div>
  );
}
