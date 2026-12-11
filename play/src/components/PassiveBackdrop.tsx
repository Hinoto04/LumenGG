import { AnimatePresence, motion } from "motion/react";
import { useLayoutEffect, useRef, useState } from "react";
import { backdropFor, backdropUrl, FOCUS, TALL_VARIANTS, useBackdropSettings, type Backdrop } from "../backdrops";
import type { PlayerState } from "../protocol";

/**
 * 필드가 이 비율(가로/세로)보다 좁으면 「세로 화면」으로 본다. 휴대폰 세로는 약 1.3, 가로·PC는 5 이상.
 * 21:9 그림을 꽉 채우면(cover) 세로 화면에서 좌우가 잘려 양옆 모양이 사라지므로,
 * 세로 전용 그림(<이름>_tall)이 있으면 그것을, 없으면 넓은 그림을 잘리지 않게(contain) 그린다.
 */
const TALL_RATIO = 2.2;

/** 필드 뒤에 까는 패시브 배경. 클릭·드래그를 가로채지 않고, 상태가 바뀌면 천천히 교차한다. */
export function PassiveBackdrop({ player, mine }: { player: PlayerState; mine?: boolean }) {
  const enabled = useBackdropSettings((state) => state.enabled);
  const backdrop = enabled ? backdropFor(player) : null;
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
