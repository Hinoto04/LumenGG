import { AnimatePresence, motion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { backdropFor, backdropUrl, bondDue, FOCUS, TALL_VARIANTS, taoMode, useBackdropSettings, type Backdrop, type TaoMode } from "../backdrops";
import type { PlayerState } from "../protocol";
import { playFxSound } from "../sound/sfx";

/**
 * 필드가 이 비율(가로/세로)보다 좁으면 「세로 화면」으로 본다. 휴대폰 세로는 약 1.3, 가로·PC는 5 이상.
 * 21:9 그림을 꽉 채우면(cover) 세로 화면에서 좌우가 잘려 양옆 모양이 사라지므로,
 * 세로 전용 그림(<이름>_tall)이 있으면 그것을, 없으면 넓은 그림을 잘리지 않게(contain) 그린다.
 */
const TALL_RATIO = 2.2;

/** 필드 뒤에 까는 패시브 배경. 클릭·드래그를 가로채지 않고, 상태가 바뀌면 천천히 교차한다. */
export function PassiveBackdrop({ player, mine, negated }: { player: PlayerState; mine?: boolean; negated?: boolean }) {
  const enabled = useBackdropSettings((state) => state.enabled);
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
  return (
    <div ref={ref} className={`passive-backdrop ${mine ? "is-me" : "is-opp"}`} aria-hidden="true">
      <AnimatePresence>
        {backdrop && <BackdropImage key={`${backdrop.id}-${tall}`} backdrop={backdrop} tall={tall} />}
      </AnimatePresence>
      {enabled && <TaoMarks mode={taoMode(player)} dim={!!negated} />}
      {enabled && Number.isFinite(bondCount) && <BondLights count={Math.max(0, Math.min(BOND_SLOTS, bondCount))} due={bondDue(player)} dim={!!negated} />}
    </div>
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
