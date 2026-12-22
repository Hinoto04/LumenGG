import React, { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Pressable, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useApp } from "./provider";
import { preference, setPreference } from "./storage";
import {
  elapsedMs,
  formatElapsed,
  newMatchTools,
  resetWatch,
  rollFirst,
  toggleWatch,
  type MatchTools,
} from "./calculator-match-tools";

const STORAGE_KEY = "calculator-match-tools";
const SIDE_COLOR = { p1: "#5bbeb0", p2: "#b989d6" };
const GOLD = "#e8bd62";

/** 계산기마다 하나씩 이어지는 도구 상태. 새 계산기를 시작하면 reset으로 비운다. */
export function useMatchTools(key: string) {
  const [stored, setStored] = useState<MatchTools>(() => newMatchTools(key));
  const touched = useRef(false);
  useEffect(() => {
    let live = true;
    preference<MatchTools | null>(STORAGE_KEY, null)
      .then((saved) => {
        if (live && saved && !touched.current) setStored(saved);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  const update = (next: MatchTools) => {
    touched.current = true;
    setStored(next);
    void Promise.resolve(setPreference(STORAGE_KEY, next)).catch(() => undefined);
  };
  return {
    tools: stored.key === key ? stored : newMatchTools(key),
    update,
    reset: (nextKey: string) => update(newMatchTools(nextKey)),
  };
}

/** 스톱워치와 첫 우선권 뽑기. compact면 한 줄, 아니면 이름표를 단 두 줄로 그린다. */
export function MatchToolsPanel({
  tools,
  now,
  compact,
  vertical,
  onChange,
}: {
  tools: MatchTools;
  now: number;
  compact: boolean;
  /** 세로 화면: 1P가 위, 2P가 아래. */
  vertical: boolean;
  onChange: (tools: MatchTools) => void;
}) {
  const { t } = useApp();
  const [rolling, setRolling] = useState<"p1" | "p2" | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef({ tools, onChange });
  latest.current = { tools, onChange };
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );
  const running = tools.startedAt !== null;
  // 방금 누른 시각이 화면의 now(0.25초 간격)보다 앞설 수 있다. elapsedMs가 0 밑으로 내려가지 않게 막는다.
  const time = formatElapsed(elapsedMs(tools, now));
  const shown = rolling || tools.first;

  async function roll() {
    if (timer.current) return;
    const winner = rollFirst();
    const finish = () => {
      timer.current = null;
      setRolling(null);
      latest.current.onChange({ ...latest.current.tools, first: winner });
      AccessibilityInfo.announceForAccessibility(`${t("첫 우선권")} · ${t(winner === "p1" ? "플레이어1" : "플레이어2")}`);
    };
    // 1P와 2P를 번갈아 보여 주다가 점점 느려지며 멈춘다.
    let step = 0;
    const spin = () => {
      if (step === 10) return finish();
      setRolling(step % 2 ? "p2" : "p1");
      step += 1;
      timer.current = setTimeout(spin, 50 + step * 12);
    };
    spin();
  }

  const arrows = vertical ? { p1: "▲ 1P", p2: "2P ▼" } : { p1: "◀ 1P", p2: "2P ▶" };
  return (
    <View style={[s.root, compact && s.rootCompact]}>
      <View style={[s.watch, compact && { flex: 1 }, running && { borderColor: GOLD }]}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${t(running ? "스톱워치 정지" : "스톱워치 시작")} · ${time}`}
          onPress={() => onChange(toggleWatch(tools, Date.now()))}
          style={({ pressed }) => [s.watchMain, { minHeight: compact ? 40 : 48 }, pressed && s.pressed]}
        >
          {!compact && <Text numberOfLines={1} maxFontSizeMultiplier={1.2} style={s.label}>{t("스톱워치")}</Text>}
          <Text
            numberOfLines={1}
            adjustsFontSizeToFit
            maxFontSizeMultiplier={1.1}
            style={[s.time, { fontSize: compact ? 17 : 23 }, running && { color: GOLD }]}
          >
            {time}
          </Text>
        </Pressable>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={t("스톱워치 초기화")}
          onPress={() => onChange(resetWatch(tools))}
          style={({ pressed }) => [s.watchReset, { width: compact ? 30 : 40 }, pressed && s.pressed]}
        >
          <Ionicons name="refresh" size={compact ? 16 : 18} color="#f2f0ea" />
        </Pressable>
      </View>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${t("첫 우선권 플레이어를 무작위로 정합니다.")}${tools.first ? ` · ${t(tools.first === "p1" ? "플레이어1" : "플레이어2")}` : ""}`}
        onPress={() => void roll()}
        style={({ pressed }) => [
          s.first,
          compact ? { width: 48, minHeight: 40, flexDirection: "column", gap: 0 } : { minHeight: 44 },
          !!shown && { borderColor: SIDE_COLOR[shown] },
          !!rolling && { opacity: 0.75 },
          pressed && s.pressed,
        ]}
      >
        {(!compact || !shown) && <Ionicons name="dice-outline" size={compact ? 16 : 18} color={shown ? SIDE_COLOR[shown] : "#f2f0ea"} />}
        <Text
          numberOfLines={1}
          adjustsFontSizeToFit
          maxFontSizeMultiplier={1.1}
          style={[s.firstText, compact && { fontSize: 9 }, !!shown && { color: SIDE_COLOR[shown], fontSize: compact ? 13 : 20 }]}
        >
          {shown ? arrows[shown] : t("첫 우선권")}
        </Text>
      </Pressable>
    </View>
  );
}

const s = StyleSheet.create({
  root: { gap: 6 },
  rootCompact: { flexDirection: "row", gap: 4 },
  watch: {
    flexDirection: "row",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.09)",
    borderRadius: 12,
    backgroundColor: "#1b2130",
    overflow: "hidden",
  },
  watchMain: { flex: 1, minWidth: 0, paddingHorizontal: 4, alignItems: "center", justifyContent: "center" },
  watchReset: {
    alignItems: "center",
    justifyContent: "center",
    borderLeftWidth: 1,
    borderLeftColor: "rgba(255,255,255,0.09)",
  },
  label: { color: "#9ba4b4", fontSize: 12, fontWeight: "700" },
  time: { color: "#f2f0ea", fontWeight: "900", fontVariant: ["tabular-nums"] },
  first: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    paddingHorizontal: 3,
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.09)",
    borderRadius: 12,
    backgroundColor: "#1b2130",
  },
  firstText: { flexShrink: 1, color: "#f2f0ea", fontSize: 15, fontWeight: "900" },
  pressed: { backgroundColor: "rgba(255,255,255,0.12)" },
});
