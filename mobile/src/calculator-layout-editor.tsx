import React, { useEffect, useRef, useState } from "react";
import { Alert, Modal, PanResponder, Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, View, useWindowDimensions } from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { useApp } from "./provider";
import { userMessage } from "./errors";
import { Button, colors } from "./ui";
import {
  DRAG_DISTANCE,
  LONG_PRESS_MS,
  PAD_COLUMNS,
  PAD_KINDS,
  PAD_PRESETS,
  PAD_ROWS,
  PAD_SLOTS,
  emptySlots,
  flipSlots,
  isAction,
  moveItem,
  padItem,
  padLabel,
  padTone,
  padValue,
  placeItem,
  rectAt,
  type PadItem,
  type PadKind,
  type PadSlots,
} from "./calculator-pad";
import { CustomPad, TONES } from "./calculator-pad-view";
import { saveCalculatorLayout, useCalculatorLayouts } from "./calculator-layouts-store";
import { useCalculatorAppearance } from "./calculator-appearance-settings";
import { playCalculatorSound } from "./calculator-sound";

const KIND_NAMES: Record<PadKind, string> = {
  damage: "체력 −",
  heal: "체력 +",
  shield_down: "보호막 −",
  shield_up: "보호막 +",
  shield_reset: "보호막 리셋",
  shrink: "열 줄이기",
  // 3버튼 텐키 전용이라 편집기에는 나오지 않는다.
  fp_down: "FP −",
  fp_up: "FP +",
  fp_reset: "FP 초기화",
};
const CHIPS = [100, 200, 300, 500, 1000];
const GAP = 6;
const TILE = 46;

export type EditorCharacter = { id: string; name: string };
/** 자율 레이아웃 편집기. 버튼을 2행 4열 칸에 끌어 넣고, 칸을 꾹 눌러 종류와 수치를 바꾼다. */
export function CalculatorLayoutEditor({ characters, initial, onClose, onSaved }: {
  characters: EditorCharacter[];
  initial: string;
  onClose: () => void;
  onSaved: (id: string) => void;
}) {
  const { t } = useApp();
  const { width, height } = useWindowDimensions();
  const wide = width > height;
  const layouts = useCalculatorLayouts();
  const { shortNumbers } = useCalculatorAppearance();
  const read = (id: string) => layouts[id] || { slots: PAD_PRESETS["4"], mirror: true };
  const [id, setId] = useState(initial);
  const [slots, setSlots] = useState<PadSlots>(() => read(initial).slots);
  const [mirror, setMirror] = useState(() => read(initial).mirror);
  const [value, setValue] = useState(100);
  const [picked, setPicked] = useState<PadKind | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ item: PadItem; from: number; x: number; y: number; over: number } | null>(null);
  const [gridWidth, setGridWidth] = useState(0);
  const base = read(id);
  const dirty = JSON.stringify([slots, mirror]) !== JSON.stringify([base.slots, base.mirror]);
  const root = useRef<View>(null);
  const grid = useRef<View>(null);
  const origin = useRef({ root: { x: 0, y: 0 }, grid: { x: 0, y: 0 } });
  const cell = Math.max(0, (gridWidth - GAP * (PAD_COLUMNS - 1)) / PAD_COLUMNS);
  const rects = Array.from({ length: PAD_SLOTS }, (_, index) => ({
    index,
    x: (index % PAD_COLUMNS) * (cell + GAP),
    y: Math.floor(index / PAD_COLUMNS) * (TILE + GAP),
    w: cell,
    h: TILE,
  }));
  const load = (next: string) => {
    const saved = read(next);
    setId(next);
    setSlots(saved.slots);
    setMirror(saved.mirror);
  };
  const guard = (run: () => void) =>
    dirty
      ? Alert.alert(t("저장하지 않은 변경이 있습니다."), undefined, [
          { text: t("취소"), style: "cancel" },
          { text: t("저장하지 않고 계속"), style: "destructive", onPress: run },
        ])
      : run();
  const save = async () => {
    try {
      await saveCalculatorLayout(id, { slots, mirror });
      onSaved(id);
    } catch (error) {
      Alert.alert(t("저장하지 못했습니다."), userMessage(error));
    }
  };
  const over = (x: number, y: number) => rectAt(rects, x - origin.current.grid.x, y - origin.current.grid.y)?.index ?? -1;
  const dragHandlers = (item: PadItem | null, from: number) => ({
    onStart: () => {
      root.current?.measure((_x, _y, _w, _h, x, y) => (origin.current.root = { x, y }));
      grid.current?.measure((_x, _y, _w, _h, x, y) => (origin.current.grid = { x, y }));
    },
    onMove: (x: number, y: number) => item && setDrag({ item, from, x: x - origin.current.root.x, y: y - origin.current.root.y, over: over(x, y) }),
    onDrop: (x: number, y: number) => {
      setDrag(null);
      if (!item) return;
      const to = over(x, y);
      playCalculatorSound("tap");
      if (from < 0) setSlots((old) => (to < 0 ? old : placeItem(old, to, item)));
      else setSlots((old) => (to < 0 ? placeItem(old, from, null) : moveItem(old, from, to)));
    },
    onCancel: () => setDrag(null),
  });
  const slotName = (index: number) => `${Math.floor(index / PAD_COLUMNS) + 1}${t("행")} ${(index % PAD_COLUMNS) + 1}${t("열")}`;
  const current = editing === null ? null : slots[editing];
  const column = wide ? ({ flex: 1, minWidth: 0, gap: 8 } as const) : ({ gap: 8 } as const);
  return (
    <Modal
      visible
      presentationStyle="fullScreen"
      animationType="fade"
      onRequestClose={() => (editing === null ? guard(onClose) : setEditing(null))}
      supportedOrientations={["portrait", "landscape", "landscape-left", "landscape-right"]}
    >
      <SafeAreaProvider>
        <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
          <View ref={root} collapsable={false} style={{ flex: 1 }}>
            <View style={e.head}>
              <Text accessibilityRole="header" style={e.title}>
                {t("자율 레이아웃")}
              </Text>
              <Button label="닫기" variant="ghost" size="sm" onPress={() => guard(onClose)} />
              <Button label="저장" variant="primary" size="sm" disabled={!slots.some(isAction)} onPress={() => void save()} />
            </View>
            <View>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={e.characters}>
                {characters.map((character) => (
                  <Chip
                    key={character.id}
                    label={character.name + (layouts[character.id] ? " ●" : "")}
                    selected={character.id === id}
                    onPress={() => character.id !== id && guard(() => load(character.id))}
                  />
                ))}
              </ScrollView>
            </View>
            {/* 끌기와 스크롤이 손가락을 다투지 않도록 칸과 버튼 목록은 스크롤 밖에 두고, 나머지만 스크롤한다. */}
            <View style={[e.body, wide && { flexDirection: "row", gap: 16 }]}>
              <View style={wide ? column : { gap: 8 }}>
                <Text style={e.label}>{t("배치")}</Text>
                <View ref={grid} collapsable={false} style={{ height: TILE * PAD_ROWS + GAP * (PAD_ROWS - 1) }} onLayout={(event) => setGridWidth(event.nativeEvent.layout.width)}>
                  {rects.map(({ index, x, y, w, h }) => {
                    const item = slots[index] ?? null;
                    return (
                      <Tile
                        key={index}
                        item={item}
                        name={`${slotName(index)} · ${item ? `${t(KIND_NAMES[item.kind])} ${padLabel(item)}` : t("빈칸")}`}
                        style={{ position: "absolute", left: x, top: y, width: w, height: h }}
                        highlighted={drag?.over === index}
                        faded={drag?.from === index}
                        onTap={() => (picked ? setSlots((old) => placeItem(old, index, padItem(picked, value))) : setEditing(index))}
                        onLongPress={() => setEditing(index)}
                        {...dragHandlers(item, index)}
                      />
                    );
                  })}
                </View>
                <View>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 6 }}>
                  <Chip label={t("4버튼 불러오기")} onPress={() => setSlots(PAD_PRESETS["4"])} />
                  <Chip label={t("8버튼 불러오기")} onPress={() => setSlots(PAD_PRESETS["8"])} />
                  <Chip label={t("좌우 뒤집기")} onPress={() => setSlots(flipSlots)} />
                  <Chip label={t("비우기")} onPress={() => setSlots(emptySlots())} />
                </ScrollView>
                </View>
                <Text style={e.label}>{t("미리보기")}</Text>
                <View style={wide ? { flex: 1, minHeight: 40, maxHeight: 140 } : { height: 84 }}>
                  <CustomPad slots={slots} short={shortNumbers} gap={GAP} maxFont={24} />
                </View>
              </View>
              <View style={[column, { flex: 1, minHeight: 0 }]}>
                <Text style={e.label}>{t("버튼")}</Text>
                <View style={e.palette}>
                  {PAD_KINDS.map((kind) => {
                    const item = padItem(kind, value);
                    return (
                      <Tile
                        key={kind}
                        item={item}
                        caption={t(KIND_NAMES[kind])}
                        name={t(KIND_NAMES[kind])}
                        selected={picked === kind}
                        style={{ width: "31.8%", height: TILE }}
                        onTap={() => setPicked((old) => (old === kind ? null : kind))}
                        {...dragHandlers(item, -1)}
                      />
                    );
                  })}
                </View>
                <ScrollView style={{ flex: 1 }} keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: 8, paddingBottom: 16 }}>
                <Text style={e.label}>{t("넣을 수치")}</Text>
                <ValueField value={value} onChange={setValue} />
                <Text style={e.help}>{t("버튼을 칸으로 끌어 넣으세요. 칸을 꾹 누르면 종류와 수치를 바꿀 수 있습니다. 같은 버튼을 붙여 놓으면 하나로 합쳐집니다.")}</Text>
                <View style={e.switchRow}>
                  <Text style={{ color: colors.text, flex: 1 }}>{t("2P 자리에서는 좌우를 뒤집어 보여주기")}</Text>
                  <Switch accessibilityLabel={t("2P 자리에서는 좌우를 뒤집어 보여주기")} value={mirror} onValueChange={setMirror} trackColor={{ true: colors.accent }} />
                </View>
                {!!layouts[id] && (
                  <Button
                    label="저장된 레이아웃 삭제"
                    variant="danger"
                    size="sm"
                    onPress={() =>
                      Alert.alert(t("이 캐릭터의 레이아웃을 삭제할까요?"), undefined, [
                        { text: t("취소"), style: "cancel" },
                        {
                          text: t("삭제"),
                          style: "destructive",
                          onPress: () =>
                            void saveCalculatorLayout(id, null)
                              .then(() => {
                                setSlots(PAD_PRESETS["4"]);
                                setMirror(true);
                              })
                              .catch((error) => Alert.alert(t("저장하지 못했습니다."), userMessage(error))),
                        },
                      ])
                    }
                  />
                )}
                </ScrollView>
              </View>
            </View>
            {!!drag && (
              <View pointerEvents="none" style={[e.ghost, { left: drag.x - 42, top: drag.y - TILE }]}>
                <TileFace item={drag.item} />
              </View>
            )}
            {editing !== null && (
              <Pressable accessible={false} style={e.backdrop} onPress={() => setEditing(null)}>
                <Pressable accessible={false} style={e.sheet} onPress={() => undefined}>
                  <Text style={e.sheetTitle}>
                    {t("버튼 바꾸기")} · {slotName(editing)}
                  </Text>
                  <View style={e.chips}>
                    {PAD_KINDS.map((kind) => (
                      <Chip
                        key={kind}
                        label={t(KIND_NAMES[kind])}
                        selected={current?.kind === kind}
                        onPress={() => setSlots((old) => placeItem(old, editing, padItem(kind, old[editing]?.value || value)))}
                      />
                    ))}
                  </View>
                  {!!current?.value && <ValueField value={current.value} onChange={(next) => setSlots((old) => placeItem(old, editing, padItem(current.kind, next)))} />}
                  <View style={{ flexDirection: "row", justifyContent: "flex-end", gap: 8 }}>
                    <Button
                      label="비우기"
                      variant="ghost"
                      size="sm"
                      onPress={() => {
                        setSlots((old) => placeItem(old, editing, null));
                        setEditing(null);
                      }}
                    />
                    <Button label="확인" variant="primary" size="sm" onPress={() => setEditing(null)} />
                  </View>
                </Pressable>
              </Pressable>
            )}
          </View>
        </SafeAreaView>
      </SafeAreaProvider>
    </Modal>
  );
}

function Chip({ label, selected = false, onPress }: { label: string; selected?: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ selected }}
      onPress={onPress}
      style={({ pressed }) => [e.chip, selected && { backgroundColor: colors.accent, borderColor: colors.accent }, pressed && { opacity: 0.7 }]}
    >
      <Text style={[e.chipText, selected && { color: colors.onAccent }]}>{label}</Text>
    </Pressable>
  );
}
function ValueField({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  const { t } = useApp();
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const step = (delta: number) => (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${t("넣을 수치")} ${delta > 0 ? "+" : "−"}${Math.abs(delta)}`}
      onPress={() => value + delta > 0 && onChange(padValue(value + delta, value))}
      style={({ pressed }) => [e.step, pressed && { opacity: 0.6 }]}
    >
      <Text style={{ color: colors.text, fontSize: 20, fontWeight: "800" }}>{delta > 0 ? "+" : "−"}</Text>
    </Pressable>
  );
  return (
    <View style={{ gap: 6 }}>
      <View style={{ flexDirection: "row", gap: 6 }}>
        {step(-100)}
        <TextInput
          accessibilityLabel={t("넣을 수치")}
          value={text}
          keyboardType="number-pad"
          maxLength={4}
          selectTextOnFocus
          onChangeText={(next) => {
            const digits = next.replace(/\D/g, "");
            setText(digits);
            if (Number(digits) > 0) onChange(padValue(digits, value));
          }}
          onBlur={() => setText(String(value))}
          style={e.input}
        />
        {step(100)}
      </View>
      <View style={e.chips}>
        {CHIPS.map((amount) => (
          <Chip key={amount} label={String(amount)} selected={amount === value} onPress={() => onChange(amount)} />
        ))}
      </View>
    </View>
  );
}
function TileFace({ item, caption, selected = false, highlighted = false }: { item: PadItem | null; caption?: string; selected?: boolean; highlighted?: boolean }) {
  const { t } = useApp();
  const tone = TONES[item ? padTone(item.kind) : "none"];
  const shrink = item?.kind === "shrink";
  return (
    <View
      style={[
        e.tile,
        { borderColor: tone.edge, backgroundColor: item ? (highlighted ? tone.pressed : tone.face) : highlighted ? "rgba(255,255,255,0.14)" : "rgba(255,255,255,0.03)" },
        { borderStyle: !item || shrink ? "dashed" : "solid" },
        (selected || highlighted) && { borderColor: colors.accent, borderWidth: 2, borderStyle: "solid" },
      ]}
    >
      {!!item && (
        <Text adjustsFontSizeToFit numberOfLines={1} maxFontSizeMultiplier={1} style={{ color: tone.text, fontWeight: "900", fontSize: shrink ? 13 : 18 }}>
          {shrink ? t(KIND_NAMES.shrink) : padLabel(item)}
        </Text>
      )}
      {!!caption && !shrink && (
        <Text numberOfLines={1} maxFontSizeMultiplier={1} style={{ color: tone.text, fontSize: 10.5, opacity: 0.85 }}>
          {caption}
        </Text>
      )}
    </View>
  );
}
type TileProps = {
  item: PadItem | null;
  name: string;
  caption?: string;
  style: React.ComponentProps<typeof View>["style"];
  selected?: boolean;
  highlighted?: boolean;
  faded?: boolean;
  onTap: () => void;
  onLongPress?: () => void;
  onStart: () => void;
  onMove: (x: number, y: number) => void;
  onDrop: (x: number, y: number) => void;
  onCancel: () => void;
};
/** 누르기 · 꾹 누르기 · 끌기를 함께 받는 칸. */
function Tile(props: TileProps) {
  const live = useRef(props);
  live.current = props;
  const [pan] = useState(() => {
    let mode: "press" | "drag" | "done" = "done";
    let timer: ReturnType<typeof setTimeout> | undefined;
    return PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: () => {
        mode = "press";
        live.current.onStart();
        clearTimeout(timer);
        if (live.current.onLongPress)
          timer = setTimeout(() => {
            if (mode !== "press") return;
            mode = "done";
            live.current.onLongPress?.();
          }, LONG_PRESS_MS);
      },
      onPanResponderMove: (_, g) => {
        if (mode === "press" && Math.hypot(g.dx, g.dy) >= DRAG_DISTANCE) {
          clearTimeout(timer);
          mode = live.current.item ? "drag" : "done";
        }
        if (mode === "drag") live.current.onMove(g.moveX, g.moveY);
      },
      onPanResponderRelease: ({ nativeEvent }) => {
        clearTimeout(timer);
        if (mode === "press") live.current.onTap();
        else if (mode === "drag") live.current.onDrop(nativeEvent.pageX, nativeEvent.pageY);
        mode = "done";
      },
      onPanResponderTerminate: () => {
        clearTimeout(timer);
        if (mode === "drag") live.current.onCancel();
        mode = "done";
      },
    });
  });
  return (
    <View
      {...pan.panHandlers}
      accessible
      accessibilityRole="button"
      accessibilityLabel={props.name}
      accessibilityState={{ selected: !!props.selected }}
      accessibilityActions={[{ name: "activate" }]}
      onAccessibilityAction={() => props.onTap()}
      style={[props.style, props.faded && { opacity: 0.35 }]}
    >
      <TileFace item={props.item} caption={props.caption} selected={props.selected} highlighted={props.highlighted} />
    </View>
  );
}
const e = StyleSheet.create({
  head: { flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: 16, paddingTop: 6 },
  title: { flex: 1, color: colors.text, fontSize: 18, fontWeight: "800" },
  characters: { gap: 6, paddingHorizontal: 16, paddingVertical: 6 },
  body: { flex: 1, minHeight: 0, paddingHorizontal: 16, paddingBottom: 8, gap: 8 },
  label: { color: colors.muted, fontSize: 12, fontWeight: "700" },
  help: { color: colors.muted, fontSize: 12, lineHeight: 17 },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  chip: { minHeight: 34, justifyContent: "center", paddingHorizontal: 12, borderRadius: 999, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.surface2 },
  chipText: { color: colors.text, fontSize: 13, fontWeight: "700" },
  palette: { flexDirection: "row", flexWrap: "wrap", gap: GAP },
  tile: { flex: 1, borderRadius: 10, borderWidth: 1, alignItems: "center", justifyContent: "center", paddingHorizontal: 2 },
  switchRow: { flexDirection: "row", alignItems: "center", gap: 8 },
  step: { width: 48, height: 42, borderRadius: 10, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.surface2, alignItems: "center", justifyContent: "center" },
  input: { flex: 1, height: 42, paddingVertical: 0, borderRadius: 10, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.panel, color: colors.text, textAlign: "center", fontSize: 18, fontWeight: "800" },
  ghost: { position: "absolute", width: 84, height: TILE, zIndex: 20, elevation: 20 },
  backdrop: { ...StyleSheet.absoluteFill, zIndex: 30, elevation: 30, backgroundColor: "rgba(2,4,8,0.7)", alignItems: "center", justifyContent: "center", padding: 16 },
  sheet: { width: 440, maxWidth: "100%", gap: 12, padding: 16, borderRadius: 16, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.panel },
  sheetTitle: { color: colors.text, fontSize: 16, fontWeight: "800" },
});
