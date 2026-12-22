import React, { useEffect, useState, useSyncExternalStore } from "react";
import { StyleSheet, Switch, View } from "react-native";
import {
  calculatorAppearance,
  defaultAppearance,
  appearanceKey,
  type CalculatorAppearance,
} from "./calculator-appearance";
import { preference, setPreference } from "./storage";
import { useApp } from "./provider";
import { Button, IconButton, Segmented, colors, radius } from "./ui";
import { SettingRow } from "./setting-rows";
import { BUTTON_MODES, isButtonMode, type ButtonMode, type Side } from "./calculator-pad";
import { CalculatorLayoutEditor, type EditorCharacter } from "./calculator-layout-editor";
import { useCalculatorLayouts } from "./calculator-layouts-store";
import { playCalculatorSound, setCalculatorSoundEnabled } from "./calculator-sound";

let current = defaultAppearance,
  loaded = false,
  revision = 0;
let writes = Promise.resolve();
const listeners = new Set<() => void>();
const subscribe = (callback: () => void) => {
  listeners.add(callback);
  return () => {
    listeners.delete(callback);
  };
};
export function setCalculatorAppearance(patch: Partial<CalculatorAppearance>) {
  current = calculatorAppearance({ ...current, ...patch });
  revision++;
  listeners.forEach((callback) => callback());
  const saved = current;
  writes = writes
    .catch(() => undefined)
    .then(async () => {
      await setPreference(appearanceKey, saved);
    });
  void writes.catch(() => undefined);
}
export function useCalculatorAppearance() {
  const value = useSyncExternalStore(subscribe, () => current);
  useEffect(() => {
    if (loaded) return;
    loaded = true;
    const before = revision;
    void preference(appearanceKey, defaultAppearance)
      .then((saved) => {
        if (revision !== before) return;
        current = calculatorAppearance(saved);
        listeners.forEach((callback) => callback());
      })
      .catch(() => undefined);
  }, []);
  return value;
}
const MODE_LABELS: Record<ButtonMode, string> = { "3": "3버튼", "4": "4버튼", "8": "8버튼", custom: "자율" };
/** 계산기 설정 안의 버튼·화면 옵션. 이 기기에만 저장된다. */
export function CalculatorAppearanceRows({
  selected,
  characters,
}: {
  /** 각 자리에서 쓰는 캐릭터 id. */
  selected: Record<Side, string>;
  characters: EditorCharacter[];
}) {
  const { t } = useApp();
  const value = useCalculatorAppearance();
  const layouts = useCalculatorLayouts();
  const [editing, setEditing] = useState<Side | null>(null);
  const setMode = (side: Side, mode: ButtonMode) =>
    setCalculatorAppearance({ buttons: { ...value.buttons, [side]: mode } });
  const nameOf = (side: Side) =>
    characters.find((character) => character.id === selected[side])?.name;
  const step = (delta: number) =>
    setCalculatorAppearance({ brightness: value.brightness + delta });
  return (
    <>
      {(["p1", "p2"] as const).map((side) => {
        const mode = value.buttons[side] || "4";
        const name = nameOf(side);
        return (
          <SettingRow
            key={side}
            title={`${side === "p1" ? "1P" : "2P"} ${t("버튼")}${name ? ` · ${name}` : ""}`}
            description={
              mode === "custom" && !layouts[selected[side]]
                ? "저장된 자율 레이아웃이 없어 4버튼으로 보입니다."
                : undefined
            }
            below={
              <Segmented
                value={mode}
                onChange={(next) => isButtonMode(next) && setMode(side, next)}
                values={BUTTON_MODES.map((key) => ({ key, label: MODE_LABELS[key] }))}
              />
            }
          >
            <Button
              label="레이아웃 편집"
              icon="create-outline"
              size="sm"
              disabled={!selected[side]}
              onPress={() => setEditing(side)}
            />
          </SettingRow>
        );
      })}
      {editing && (
        <CalculatorLayoutEditor
          characters={[
            ...characters.filter((character) => character.id === selected.p1 || character.id === selected.p2),
            ...characters.filter((character) => character.id !== selected.p1 && character.id !== selected.p2),
          ]}
          initial={selected[editing]}
          onClose={() => setEditing(null)}
          onSaved={(id) => {
            // 지금 그 캐릭터를 쓰는 자리에는 바로 적용한다.
            if (id === selected[editing]) setMode(editing, "custom");
            setEditing(null);
          }}
        />
      )}
      <SettingRow title="버튼 숫자에서 00 빼기" description="500 → 5">
        <Switch
          accessibilityLabel={t("버튼 숫자에서 00 빼기")}
          value={value.shortNumbers}
          onValueChange={(shortNumbers) => setCalculatorAppearance({ shortNumbers })}
          trackColor={{ true: colors.accent }}
        />
      </SettingRow>
      <SettingRow title="효과음">
        <Switch
          accessibilityLabel={t("효과음")}
          value={value.sound}
          onValueChange={(sound) => {
            setCalculatorAppearance({ sound });
            setCalculatorSoundEnabled(sound);
            playCalculatorSound("hit2");
          }}
          trackColor={{ true: colors.accent }}
        />
      </SettingRow>
      <SettingRow title="화면 스타일">
        <View style={{ width: 260 }}>
          <Segmented
            value={value.style}
            onChange={(style) =>
              setCalculatorAppearance({
                style: style === "clean" ? "clean" : "illustrated",
              })
            }
            values={[
              { key: "illustrated", label: "일러스트", icon: "image-outline" },
              { key: "clean", label: "깔끔하게", icon: "contrast-outline" },
            ]}
          />
        </View>
      </SettingRow>
      {value.style === "illustrated" && (
        <SettingRow title={t("배경 밝기") + " · " + value.brightness + "%"}>
          <View style={appearanceStyles.brightness}>
            <IconButton
              icon="remove"
              label={t("배경 밝기") + " −10"}
              filled
              disabled={value.brightness === 0}
              onPress={() => step(-10)}
            />
            <View style={appearanceStyles.meter}>
              <View
                style={[
                  appearanceStyles.fill,
                  { width: `${value.brightness}%` },
                ]}
              />
            </View>
            <IconButton
              icon="add"
              label={t("배경 밝기") + " +10"}
              filled
              disabled={value.brightness === 100}
              onPress={() => step(10)}
            />
            <Button
              label="권장 밝기"
              variant="ghost"
              size="sm"
              disabled={value.brightness === defaultAppearance.brightness}
              onPress={() =>
                setCalculatorAppearance({
                  brightness: defaultAppearance.brightness,
                })
              }
            />
          </View>
        </SettingRow>
      )}
    </>
  );
}

const appearanceStyles = StyleSheet.create({
  brightness: { flexDirection: "row", alignItems: "center", gap: 6 },
  meter: {
    width: 90,
    height: 6,
    borderRadius: radius.pill,
    backgroundColor: colors.surface2,
    overflow: "hidden",
  },
  fill: { height: "100%", backgroundColor: colors.accent },
});
