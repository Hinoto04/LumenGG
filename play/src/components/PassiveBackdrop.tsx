import { AnimatePresence, motion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { backdropFor, backdropUrl, bondDue, FOCUS, TALL_VARIANTS, useBackdropSettings, type Backdrop } from "../backdrops";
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
