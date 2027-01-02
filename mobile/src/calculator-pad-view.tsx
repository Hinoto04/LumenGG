import React, { useEffect, useMemo, useRef, useState } from "react";
import { BackHandler, PanResponder, Pressable, StyleSheet, Text, View, type StyleProp, type ViewStyle } from "react-native";
import { useApp } from "./provider";
import {
  DRAG_DISTANCE,
  KEYPAD_SYMBOLS,
  hpKeyRects,
  isAction,
  keypadOpeners,
  keypadRects,
  padButtons,
  padLabel,
  rectAt,
  typeHp,
  type KeypadKind,
  type OpenerKind,
  type PadButton,
  type PadItem,
  type PadSlots,
  type PadTone,
  type Piece,
  type Rect,
} from "./calculator-pad";
import { playCalculatorSound } from "./calculator-sound";

export const TONES: Record<PadTone, { text: string; edge: string; face: string; pressed: string }> = {
  damage: { text: "#ff6f6f", edge: "#6d353b", face: "#2b171c", pressed: "#57262e" },
  heal: { text: "#45d0a0", edge: "#225c4c", face: "#11241f", pressed: "#1d4a3d" },
  shield: { text: "#a9d6ff", edge: "#355a80", face: "#13263a", pressed: "#244a70" },
  fp: { text: "#b892ff", edge: "#54447a", face: "#1e1930", pressed: "#3a2f60" },
  none: { text: "#9ba4b4", edge: "#3b4252", face: "#171b25", pressed: "#232936" },
};
/** 화면 읽기용 이름: "HP −500", "보호막 +100", "FP +3", "보호막 초기화". */
export function usePadName() {
  const { t } = useApp();
  return (item: PadItem) => {
    const subject = item.kind.startsWith("shield") ? t("보호막") : item.kind.startsWith("fp") ? "FP" : "HP";
    return `${subject} ${item.kind.endsWith("_reset") ? t("초기화") : padLabel(item)}`;
  };
}

const place = (rect: Rect) => ({ position: "absolute" as const, left: rect.x, top: rect.y, width: rect.w, height: rect.h });
const inset = (rect: Rect, by: number): Rect => ({ x: rect.x + by, y: rect.y + by, w: rect.w - by * 2, h: rect.h - by * 2 });
const rounded = (piece: Piece, radius: number) => ({
  borderTopLeftRadius: piece.corners[0] ? radius : 0,
  borderTopRightRadius: piece.corners[1] ? radius : 0,
  borderBottomRightRadius: piece.corners[2] ? radius : 0,
  borderBottomLeftRadius: piece.corners[3] ? radius : 0,
});
/** 병합된 버튼 하나. 조각마다 누르는 영역을 두어 ㄱ자 모양도 보이는 대로 눌린다. */
function Shape({ entry, label, disabled, onPress }: { entry: PadButton; label: string; disabled: boolean; onPress?: () => void }) {
  const [pressed, setPressed] = useState(false);
  const tone = TONES[entry.tone];
  const face = pressed ? tone.pressed : tone.face;
  return (
    <View pointerEvents="box-none" style={[StyleSheet.absoluteFill, disabled && { opacity: 0.4 }]}>
      <View pointerEvents="none" style={StyleSheet.absoluteFill}>
        {entry.pieces.map((piece, i) => (
          <View key={`e${i}`} style={[place(piece), rounded(piece, 12), { backgroundColor: tone.edge }]} />
        ))}
        {entry.seams.map((seam, i) => (
          <View key={`s${i}`} style={[place(seam), { backgroundColor: tone.edge }]} />
        ))}
        {entry.pieces.map((piece, i) => (
          <View key={`f${i}`} style={[place(inset(piece, 1)), rounded(piece, 11), { backgroundColor: face }]} />
        ))}
        {entry.seams.map((seam, i) => (
          <View key={`t${i}`} style={[place({ x: seam.x + 1, y: seam.y - 1.5, w: seam.w - 2, h: seam.h + 3 }), { backgroundColor: face }]} />
        ))}
        <View style={[place(entry.box), s.center]}>
          <Text adjustsFontSizeToFit numberOfLines={1} maxFontSizeMultiplier={1} style={[s.label, { fontSize: entry.fontSize, color: tone.text }]}>
            {entry.label}
          </Text>
        </View>
      </View>
      {!!onPress &&
        [...entry.pieces, ...entry.seams].map((rect, i) => (
          <Pressable
            key={i}
            accessible={i === 0}
            importantForAccessibility={i ? "no" : "yes"}
            accessibilityRole="button"
            accessibilityLabel={label}
            accessibilityState={{ disabled }}
            disabled={disabled}
            onPressIn={() => setPressed(true)}
            onPressOut={() => setPressed(false)}
            onPress={onPress}
            style={place(rect)}
          />
        ))}
    </View>
  );
}
/** 자율 레이아웃. onInput이 없으면 미리보기로만 그린다. */
export function CustomPad({
  slots,
  mirrored = false,
  short,
  disabled = false,
  gap,
  maxFont = 40,
  prefix = "",
  onInput,
}: {
  slots: PadSlots;
  mirrored?: boolean;
  short: boolean;
  disabled?: boolean;
  gap: number;
  maxFont?: number;
  prefix?: string;
  onInput?: (item: PadItem) => void;
}) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  const name = usePadName();
  const entries = useMemo(() => padButtons(slots, { ...size, gap, mirrored, short, maxFont }), [slots, size, gap, mirrored, short, maxFont]);
  return (
    <View
      style={{ flex: 1, minHeight: 0 }}
      onLayout={({ nativeEvent: { layout } }) =>
        setSize((old) => (old.width === layout.width && old.height === layout.height ? old : { width: layout.width, height: layout.height }))
      }
    >
      {entries.map((entry) => (
        <Shape key={entry.id} entry={entry} label={prefix + name(entry.item)} disabled={disabled} onPress={onInput && isAction(entry.item) ? () => onInput(entry.item) : undefined} />
      ))}
    </View>
  );
}

/* ---------- 3버튼 텐키 ---------- */
export type KeypadState = { kind: KeypadKind; over: string | null } | null;
/** 텐키 숫자판의 화면 좌표. 끌어서 고를 때 쓴다. */
export type KeypadArea = React.RefObject<{ x: number; y: number; w: number; h: number } | null>;
const KEY_GAP = 6;
const KIND_LABEL: Record<KeypadKind, string> = { damage: "대미지", heal: "회복", shield: "보호막", fp_up: "FP +", fp_down: "FP −" };
const kindTone = (kind: KeypadKind) => TONES[kind === "fp_up" || kind === "fp_down" ? "fp" : kind];

type DragProps = {
  disabled: boolean;
  area: KeypadArea;
  onOpen: (kind: KeypadKind) => void;
  onOver: (id: string | null) => void;
  onChoose: (item: PadItem) => void;
  onCancel: () => void;
};
/** 누르면 onTap, 누른 채 끌면 텐키를 열어 놓은 자리의 숫자를 쓴다. */
function useKeypadDrag(kind: KeypadKind, { area, ...props }: DragProps & { onTap: () => void }) {
  const [pressed, setPressed] = useState(false);
  const live = useRef(props);
  live.current = props;
  const dragging = useRef(false);
  const [pan] = useState(() => {
    const keyAt = (x: number, y: number) => {
      const grid = area.current;
      return grid ? rectAt(keypadRects(kind, { x: 0, y: 0, w: grid.w, h: grid.h }, KEY_GAP), x - grid.x, y - grid.y) : null;
    };
    return PanResponder.create({
      onStartShouldSetPanResponder: () => !live.current.disabled,
      onPanResponderTerminationRequest: () => false,
      onPanResponderGrant: () => {
        dragging.current = false;
        setPressed(true);
      },
      onPanResponderMove: (_, g) => {
        if (!dragging.current) {
          if (Math.hypot(g.dx, g.dy) < DRAG_DISTANCE) return;
          dragging.current = true;
          area.current = null;
          live.current.onOpen(kind);
        }
        live.current.onOver(keyAt(g.moveX, g.moveY)?.id ?? null);
      },
      onPanResponderRelease: ({ nativeEvent }) => {
        setPressed(false);
        if (!dragging.current) {
          live.current.onTap();
          return;
        }
        // 빠르게 끌면 마지막 이동 위치가 뒤처지므로 손을 뗀 위치를 쓴다.
        const key = keyAt(nativeEvent.pageX, nativeEvent.pageY);
        if (key && !live.current.disabled) live.current.onChoose(key.item);
        else live.current.onCancel();
      },
      onPanResponderTerminate: () => {
        setPressed(false);
        if (dragging.current) live.current.onCancel();
      },
    });
  });
  return { pressed, handlers: pan.panHandlers };
}
function Opener({ kind, height, prefix, ...drag }: DragProps & { kind: OpenerKind; height: number; prefix: string }) {
  const { t } = useApp();
  const { disabled, onOpen } = drag;
  const { pressed, handlers } = useKeypadDrag(kind, { ...drag, onTap: () => onOpen(kind) });
  const tone = kindTone(kind);
  return (
    <View
      {...handlers}
      accessible
      accessibilityRole="button"
      accessibilityLabel={prefix + t(KIND_LABEL[kind])}
      accessibilityState={{ disabled }}
      accessibilityActions={[{ name: "activate" }]}
      onAccessibilityAction={() => !disabled && onOpen(kind)}
      style={[s.opener, { height, borderColor: tone.edge, backgroundColor: pressed ? tone.pressed : tone.face }, disabled && { opacity: 0.4 }]}
    >
      <Text maxFontSizeMultiplier={1} style={[s.label, { fontSize: Math.min(56, height * 0.6), color: tone.text }]}>
        {KEYPAD_SYMBOLS[kind]}
      </Text>
    </View>
  );
}
/** FP + · −. 누르면 1씩, 끌면 FP 텐키. 모양은 부르는 쪽(FP 열)이 정한다. */
export function FpDragStep({ kind, label, style, pressedStyle, onTap, children, ...drag }: DragProps & {
  kind: "fp_up" | "fp_down";
  label: string;
  style: StyleProp<ViewStyle>;
  pressedStyle: StyleProp<ViewStyle>;
  onTap: () => void;
  children: React.ReactNode;
}) {
  const { disabled } = drag;
  const { pressed, handlers } = useKeypadDrag(kind, { ...drag, onTap });
  return (
    <View
      {...handlers}
      accessible
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled }}
      accessibilityActions={[{ name: "activate" }]}
      onAccessibilityAction={() => !disabled && onTap()}
      style={[style, pressed && pressedStyle]}
    >
      {children}
    </View>
  );
}
/** − · 0 · + 세 버튼. 누르면 텐키를 열고, 누른 채 끌면 놓은 자리의 숫자를 바로 쓴다. */
export function KeypadOpeners({ mirrored, gap, ...rest }: { mirrored: boolean; gap: number } & Omit<React.ComponentProps<typeof Opener>, "kind" | "height">) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  const height = Math.min(size.height, Math.max(56, Math.min(size.height * 0.78, size.width * 0.4)));
  return (
    <View style={[s.openers, { gap }]} onLayout={(e) => setSize(e.nativeEvent.layout)}>
      {height > 0 && keypadOpeners(mirrored).map((kind) => <Opener key={kind} kind={kind} height={height} {...rest} />)}
    </View>
  );
}
function useBackToClose(onClose: () => void) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const back = BackHandler.addEventListener("hardwareBackPress", () => {
      close.current();
      return true;
    });
    return () => back.remove();
  }, []);
}
/** 체력 숫자를 누르면 여는 텐키. 입력한 값이 그대로 체력이 된다. */
export function HpKeypad({ hp, maximum, prefix, onApply, onClose }: { hp: number; maximum: number; prefix: string; onApply: (value: number) => void; onClose: () => void }) {
  const { t } = useApp();
  const [text, setText] = useState("");
  const [size, setSize] = useState({ w: 0, h: 0 });
  useBackToClose(onClose);
  const keys = size.w ? hpKeyRects({ x: 0, y: 0, ...size }, KEY_GAP) : [];
  return (
    <View style={[StyleSheet.absoluteFill, s.keypad]}>
      <View style={s.keypadHead}>
        {/* 좁은 화면에서는 입력값과 적용 버튼이 먼저다. */}
        {size.w >= 290 && <Text numberOfLines={1} maxFontSizeMultiplier={1.1} style={s.keypadTitle}>{t("체력 입력")}</Text>}
        <Text numberOfLines={1} adjustsFontSizeToFit maxFontSizeMultiplier={1} style={[s.keypadHp, { color: text ? "#f2f0ea" : "#687183" }]}>
          {text || hp}
          {maximum > 0 && <Text style={s.keypadMax}> / {maximum}</Text>}
        </Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${prefix}${t("체력 입력")} ${t("적용")}`}
          accessibilityState={{ disabled: !text }}
          disabled={!text}
          onPress={() => onApply(Number(text))}
          style={({ pressed }) => [s.keypadApply, !text && { opacity: 0.35 }, pressed && { opacity: 0.7 }]}
        >
          <Text maxFontSizeMultiplier={1.1} style={{ color: "#17130a", fontSize: 15, fontWeight: "900" }}>{t("적용")}</Text>
        </Pressable>
        <Pressable accessibilityRole="button" accessibilityLabel={t("닫기")} onPress={onClose} style={({ pressed }) => [s.keypadClose, pressed && { opacity: 0.6 }]}>
          <Text style={{ color: "#f2f0ea", fontSize: 16, fontWeight: "800" }}>✕</Text>
        </Pressable>
      </View>
      <View style={{ flex: 1 }} onLayout={({ nativeEvent: { layout } }) => setSize({ w: layout.width, h: layout.height })}>
        {keys.map((key) => (
          <Pressable
            key={key.id}
            accessibilityRole="button"
            accessibilityLabel={key.id === "back" ? t("하나 지우기") : key.label}
            onPress={() => {
              playCalculatorSound("tap");
              setText((old) => typeHp(old, key.id, maximum));
            }}
            style={({ pressed }) => [place(key), s.center, s.key, { borderColor: "rgba(255,255,255,0.18)", backgroundColor: pressed ? "#333d54" : "#171c28" }]}
          >
            <Text maxFontSizeMultiplier={1} style={[s.label, { color: "#f2f0ea", fontSize: Math.max(18, Math.min(48, key.h * 0.5, key.w * 0.34)) }]}>
              {key.label}
            </Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}
/** 플레이어 영역 전체를 덮는 텐키. */
export function Keypad({ state, value, valueColor, prefix, area, onChoose, onClose }: {
  state: NonNullable<KeypadState>;
  /** 제목 줄에 보여 줄 지금 값(체력 또는 FP). */
  value: number;
  valueColor: string;
  prefix: string;
  area: KeypadArea;
  onChoose: (item: PadItem) => void;
  onClose: () => void;
}) {
  const { t } = useApp();
  const name = usePadName();
  const grid = useRef<View>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useBackToClose(onClose);
  const tone = kindTone(state.kind);
  const keys = size.w ? keypadRects(state.kind, { x: 0, y: 0, ...size }, KEY_GAP) : [];
  return (
    <View style={[StyleSheet.absoluteFill, s.keypad]}>
      <View style={s.keypadHead}>
        <Text style={s.keypadTitle}>{t(KIND_LABEL[state.kind])}</Text>
        <Text maxFontSizeMultiplier={1} style={[s.keypadHp, { color: valueColor }]}>
          {value}
        </Text>
        <Pressable accessibilityRole="button" accessibilityLabel={t("닫기")} onPress={onClose} style={({ pressed }) => [s.keypadClose, pressed && { opacity: 0.6 }]}>
          <Text style={{ color: "#f2f0ea", fontSize: 16, fontWeight: "800" }}>✕</Text>
        </Pressable>
      </View>
      <View
        ref={grid}
        style={{ flex: 1 }}
        onLayout={({ nativeEvent: { layout } }) => {
          setSize({ w: layout.width, h: layout.height });
          grid.current?.measure((_x, _y, w, h, x, y) => {
            area.current = { x, y, w, h };
          });
        }}
      >
        {keys.map((key) => (
          <Pressable
            key={key.id}
            accessibilityRole="button"
            accessibilityLabel={prefix + name(key.item)}
            onPress={() => onChoose(key.item)}
            style={({ pressed }) => [
              place(key),
              s.center,
              s.key,
              { borderColor: tone.edge, backgroundColor: pressed || state.over === key.id ? tone.pressed : tone.face },
              state.over === key.id && { borderColor: tone.text, borderWidth: 2 },
            ]}
          >
            <Text maxFontSizeMultiplier={1} style={[s.label, { color: tone.text, fontSize: Math.max(20, Math.min(56, key.h * 0.5, key.w * (key.span > 1 ? 0.2 : 0.5))) }]}>
              {key.label}
            </Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}
/** 텐키 열림 상태와 끌기 좌표를 함께 다룬다. openers가 꺼지면(3버튼이 아니면) 대미지·회복·보호막 텐키는 닫는다. */
export function useKeypad(active: boolean, openers: boolean, onInput: (item: PadItem) => void) {
  const [state, setState] = useState<KeypadState>(null);
  const area = useRef<{ x: number; y: number; w: number; h: number } | null>(null) as KeypadArea;
  useEffect(() => {
    if (!active) setState(null);
    else if (!openers) setState((old) => (old && old.kind in KEYPAD_SYMBOLS ? null : old));
  }, [active, openers]);
  const close = () => setState(null);
  return {
    state: active ? state : null,
    area,
    close,
    open: (kind: KeypadKind) => {
      playCalculatorSound("tap");
      setState({ kind, over: null });
    },
    over: (id: string | null) => setState((old) => (old && old.over !== id ? { ...old, over: id } : old)),
    choose: (item: PadItem) => {
      close();
      onInput(item);
    },
  };
}
const s = StyleSheet.create({
  center: { alignItems: "center", justifyContent: "center" },
  label: { fontWeight: "900", letterSpacing: -0.5, fontVariant: ["tabular-nums"], textAlign: "center" },
  openers: { flex: 1, minHeight: 0, flexDirection: "row", alignItems: "center", justifyContent: "center" },
  opener: { flex: 1, maxWidth: 170, borderRadius: 16, borderWidth: 1, alignItems: "center", justifyContent: "center" },
  keypad: { zIndex: 8, elevation: 8, padding: 8, gap: 6, backgroundColor: "#090c12" },
  keypadHead: { flexDirection: "row", alignItems: "center", gap: 10, height: 36, paddingLeft: 4 },
  keypadTitle: { color: "#9ba4b4", fontSize: 15, fontWeight: "800" },
  keypadHp: { flex: 1, fontSize: 24, fontWeight: "900", fontVariant: ["tabular-nums"] },
  keypadMax: { color: "#9ba4b4", fontSize: 13, fontWeight: "700" },
  keypadApply: { height: 36, paddingHorizontal: 16, borderRadius: 10, backgroundColor: "#e8bd62", alignItems: "center", justifyContent: "center" },
  keypadClose: { width: 48, height: 36, borderRadius: 10, borderWidth: 1, borderColor: "rgba(255,255,255,0.18)", backgroundColor: "#1b2130", alignItems: "center", justifyContent: "center" },
  key: { borderWidth: 1, borderRadius: 14 },
});
