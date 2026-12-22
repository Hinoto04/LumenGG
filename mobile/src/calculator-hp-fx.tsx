import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Animated, Easing, StyleSheet, Text, View } from "react-native";
import { badgeScale, ghostRatio, HP_BADGE_MS, HP_DRAIN_MS, HP_HOLD_MS, hpChange, rolledHp, type HpChange } from "./calculator-feedback";
import { stepLabel } from "./calculator-pad";
import { playCalculatorSound } from "./calculator-sound";

type Input = { id: unknown; hp: number; initial: number; shield: number; sudden: boolean; reduced: boolean };
/** 체력이 바뀌면 직전 체력에서 줄어드는 연출과 소리를 낸다. */
export function useHpFx({ id, hp, initial, shield, sudden, reduced }: Input) {
  // 변화는 그리는 중에 바로 계산한다. 나중에 고치면 새 체력이 한 번 비쳤다가 되돌아간다.
  const [track, setTrack] = useState<{ id: unknown; hp: number; sudden: boolean; change: HpChange | null }>({ id, hp, sudden, change: null });
  const [shown, setShown] = useState<number | null>(null);
  let change = track.change;
  let number = shown;
  if (track.id !== id || track.sudden !== sudden || track.hp !== hp) {
    // 캐릭터를 바꾸거나 서든 데스로 체력을 새로 정한 것은 대미지로 보여 주지 않는다.
    change = track.id === id && track.sudden === sudden ? hpChange(track.change, track.hp, hp, initial, Date.now()) : null;
    number = change && !reduced ? (shown ?? change.from) : null;
    setTrack({ id, hp, sudden, change });
    setShown(number);
  }
  const start = useRef<number | null>(null);
  start.current = number;
  const [anim] = useState(() => ({
    ghost: new Animated.Value(0),
    badge: new Animated.Value(0),
    pop: new Animated.Value(1),
    flash: new Animated.Value(0),
    shake: new Animated.Value(0),
  }));
  useLayoutEffect(() => {
    if (!change) {
      Object.values(anim).forEach((value) => value.stopAnimation());
      [anim.ghost, anim.badge, anim.flash, anim.shake].forEach((value) => value.setValue(0));
      return;
    }
    playCalculatorSound(change.sound);
    let frame = 0;
    if (!reduced) {
      const from = start.current ?? change.from;
      const tick = () => {
        const progress = (Date.now() - change.at) / HP_DRAIN_MS;
        setShown(progress >= 1 ? null : rolledHp(from, change.to, progress));
        if (progress < 1) frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    }
    anim.ghost.stopAnimation();
    anim.ghost.setValue(ghostRatio(change, Math.max(initial, Math.max(0, hp) + shield, 1)));
    Animated.sequence([
      Animated.delay(HP_HOLD_MS),
      Animated.timing(anim.ghost, { toValue: 0, duration: reduced ? 0 : HP_DRAIN_MS, easing: Easing.in(Easing.quad), useNativeDriver: false }),
    ]).start();
    anim.badge.stopAnimation();
    anim.badge.setValue(1);
    Animated.sequence([
      Animated.delay(HP_BADGE_MS - 350),
      Animated.timing(anim.badge, { toValue: 0, duration: reduced ? 0 : 350, useNativeDriver: true }),
    ]).start();
    if (!reduced) {
      anim.pop.setValue(1.5);
      Animated.spring(anim.pop, { toValue: 1, speed: 28, bounciness: 9, useNativeDriver: true }).start();
      anim.flash.setValue([0.14, 0.24, 0.4][change.tier]!);
      Animated.timing(anim.flash, { toValue: 0, duration: 450, useNativeDriver: true }).start();
      if (change.amount < 0 && change.tier) {
        const push = change.tier === 2 ? 9 : 5;
        const duration = 36 + change.tier * 18;
        anim.shake.setValue(0);
        Animated.sequence(
          [-push, push, -push * 0.6, push * 0.4, 0].map((toValue) => Animated.timing(anim.shake, { toValue, duration, useNativeDriver: true })),
        ).start();
      }
    }
    return () => cancelAnimationFrame(frame);
  }, [change]);
  const lastShield = useRef({ id, shield });
  useEffect(() => {
    const before = lastShield.current;
    lastShield.current = { id, shield };
    if (before.id === id && before.shield !== shield) playCalculatorSound("shield");
  }, [id, shield]);
  return { change, shown: number ?? hp, anim };
}
type Fx = ReturnType<typeof useHpFx>;

/** 체력바에서 잃은 만큼을 잠시 남겨 보여 주는 구간. */
export function HpGhost({ fx }: { fx: Fx }) {
  return (
    <Animated.View
      style={{ backgroundColor: "#ff9a6c", width: fx.anim.ghost.interpolate({ inputRange: [0, 1], outputRange: ["0%", "100%"] }) }}
    />
  );
}
/** 직전 체력 → 지금 체력과 변화량. 많이 변할수록 크게 보인다. */
export function HpBadge({ fx, size }: { fx: Fx; size: number }) {
  const { change, anim } = fx;
  // 처음 맞을 때도 바로 움직이도록 변화가 없을 때부터 투명하게 붙여 둔다.
  const hurt = !change || change.amount < 0;
  const font = size * badgeScale(change?.ratio ?? 0);
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, s.layer]} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: hurt ? "#ff3c3c" : "#45d0a0", opacity: anim.flash }]} />
      <Animated.View style={[s.band, { opacity: anim.badge, paddingVertical: font * 0.16 }]}>
        <Text maxFontSizeMultiplier={1} style={[s.before, { fontSize: Math.max(12, size * 0.5) }]}>
          {change ? `${change.from} → ${change.to}` : " "}
        </Text>
        <Animated.Text
          maxFontSizeMultiplier={1}
          numberOfLines={1}
          style={[s.amount, { fontSize: font, lineHeight: font * 1.15, color: hurt ? "#ff5a5a" : "#4fe3b1", transform: [{ scale: anim.pop }] }]}
        >
          {change ? stepLabel(change.amount) : " "}
        </Animated.Text>
      </Animated.View>
    </View>
  );
}
const s = StyleSheet.create({
  layer: { justifyContent: "center", zIndex: 9, elevation: 9 },
  band: { alignItems: "center", backgroundColor: "rgba(5,7,11,0.82)" },
  before: { color: "#f2f0ea", fontWeight: "800", fontVariant: ["tabular-nums"] },
  amount: { fontWeight: "900", letterSpacing: -1 },
});
