import React, { useState } from "react";
import {
  Alert,
  Keyboard,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import {
  SafeAreaView,
  useSafeAreaInsets,
} from "react-native-safe-area-context";
import { StatusBar } from "expo-status-bar";
import { router } from "expo-router";
import type { Action, CalcState, Player } from "./types";
import { useApp } from "./provider";
import { localized } from "./core";
import { PassivePanel } from "./passive-panel";
import { CalculatorHistoryPanel } from "./calculator-history";
import { hpAppearance } from "./calculator-display";
import { playCalculatorSound } from "./calculator-sound";
import { shieldAmount } from "./calculator-shield";
import { ShieldPassiveRow } from "./calculator-shield-controls";
import type { PendingHp, HpTarget } from "./hp-queue";
import { Button, CachedImage, IconButton, Input, Notice, colors, styles } from "./ui";
import { SettingColumn, SettingRow, SettingSection } from "./setting-rows";

const CharacterFrame = React.createContext(false);

export function CalculatorBoard({
  state,
  mode,
  disabled,
  connected,
  now,
  error,
  ready,
  setupOpen,
  onSetup,
  onCloseSetup,
  onShare,
  setup,
  onAction,
  pendingHp,
  pendingFp,
  pendingShield,
  onHp,
  onFp,
  onShield,
  onPartyReturn,
  onPartyComplete,
  onTournamentReturn,
  tournamentControls,
  matchTools,
  renderPlayer,
  appearance,
}: {
  renderPlayer?: (target: "p1" | "p2") => React.ReactNode;
  appearance?: "character";
  state: CalcState | null;
  mode: string;
  disabled: boolean;
  connected: boolean;
  now: number;
  error: string;
  ready: boolean;
  setupOpen: boolean;
  onSetup: () => void;
  onCloseSetup: () => void;
  onShare: () => void;
  setup: React.ReactNode;
  onAction: (action: Action) => Promise<void>;
  pendingHp: PendingHp;
  pendingFp: PendingHp;
  pendingShield: PendingHp;
  /** immediate: 8버튼·3버튼·자율처럼 모으지 않고 바로 보낸다. */
  onHp: (target: HpTarget, amount: number, immediate?: boolean) => void;
  onFp: (target: HpTarget, amount: number, immediate?: boolean) => void;
  /** 체력 텐키로 입력한 값으로 체력을 맞춘다. 보호막은 그대로 둔다. */
  onSetHp?: (target: HpTarget, value: number) => void;
  onShield: (target: HpTarget, amount: number, immediate?: boolean) => void;
  onPartyReturn?: () => void;
  onPartyComplete?: () => void;
  onTournamentReturn?: () => void;
  tournamentControls?: React.ReactNode;
  /** 스톱워치·첫 우선권(대회·파티 계산기에는 없다). */
  matchTools?: (compact: boolean, vertical: boolean) => React.ReactNode;
}) {
  const { catalog, language, t } = useApp();
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [historyOpen, setHistoryOpen] = useState(false);
  const [damageTarget, setDamageTarget] = useState<"p1" | "p2" | null>(null);
  const [damage, setDamage] = useState("100");
  const characterFrame = appearance === "character";
  // 세로 화면: [P1 / 가운데 띠 / P2]로 쌓는다(웹 세로 화면과 같은 구성).
  const portrait = height > width;
  const compact = height < 390;
  const centerWidth = characterFrame
    ? width < 900
      ? 148
      : 164
    : width < 730
      ? 120
      : 144;
  const centerGap = characterFrame ? 6 : 8;
  const toolsShown = !!matchTools && !!state && !state.party && state.type !== "tournament";
  // 낮은 화면(가로로 든 휴대폰)과 세로 화면의 가운데 띠에서는 한 줄로 줄인다.
  const toolsCompact = portrait || height < 400;
  const toolsHeight = toolsShown ? (toolsCompact ? 42 : 100) + centerGap : 0;
  const timerHeight = Math.max(
    toolsShown ? 56 : 84,
    Math.min(
      280,
      height -
        insets.top -
        insets.bottom -
        16 -
        (characterFrame ? 12 : 0) -
        44 -
        44 -
        (state?.party || state?.type === "tournament" ? 96 : 44) -
        (state?.sudden_death ? 44 : 0) -
        centerGap * (state?.sudden_death ? 4 : 3) -
        toolsHeight -
        (error && !setupOpen ? 44 : 0),
    ),
  );
  const timerFontSize = portrait
    ? 30
    : Math.floor(Math.min(96, timerHeight * 0.56, (centerWidth - 24) * 0.75));
  function confirmReset(sudden: boolean) {
    if (!state) return;
    Alert.alert(
      t(sudden ? "서든 데스" : "전체 초기화"),
      t(
        sudden
          ? "HP·FP·패시브를 초기화합니다."
          : "HP·FP·패시브·기록을 초기화합니다.",
      ),
      [
        { text: t("취소"), style: "cancel" },
        {
          text: t("확인"),
          onPress: () =>
            onAction(
              sudden
                ? { action: "sudden_death", enabled: !state.sudden_death }
                : { action: "reset_session" },
            ),
        },
      ],
    );
  }
  function playerPanel(target: "p1" | "p2") {
    if (!state) return null;
    const stored = state.players[target];
    const character =
      mode === "local"
        ? catalog?.characters.find((c) => c.id === stored.character?.id)
        : undefined;
    const player: Player = character
      ? {
          ...stored,
          name: localized(character, language),
          character: {
            ...stored.character,
            passive: localized(character, language, "passive"),
            hand_table: character.hand_table,
          },
        }
      : stored;
    const table = player.character?.hand_table || {};
    const thresholds = Object.keys(table)
      .map(Number)
      .sort((a, b) => a - b);
    const threshold =
      thresholds.find((n) => player.hp <= n) ?? thresholds.at(-1);
    const hand = threshold === undefined ? "—" : table[threshold];
    const label = t(target === "p1" ? "플레이어1" : "플레이어2");
    const health = hpAppearance(player.hp, player.initial_hp);
    return (
      <View style={[board.player, { borderColor: health.border }]}>
        {!!player.character?.img && (
          <View
            pointerEvents="none"
            style={[
              board.portrait,
              target === "p2" && { left: -6, right: undefined },
            ]}
          >
            <CachedImage
              url={player.character.img}
              fill
              height={Math.max(180, height - 70)}
            />
          </View>
        )}
        <View
          style={[
            board.playerHead,
            target === "p2" && { flexDirection: "row-reverse" },
          ]}
        >
          <View style={{ flex: 1 }}>
            <Text
              style={[
                board.playerLabel,
                target === "p2" && { textAlign: "right" },
              ]}
            >
              {label}
            </Text>
            <Text
              numberOfLines={1}
              style={[
                board.playerName,
                target === "p2" && { textAlign: "right" },
              ]}
            >
              {player.name}
            </Text>
          </View>
          <Text style={board.hand}>
            {t("손패")} {hand}
          </Text>
        </View>
        <View
          style={[
            board.hpAndFp,
            target === "p2" && { flexDirection: "row-reverse" },
          ]}
        >
          <View style={{ flex: 1, gap: 5 }}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`${label} HP ${player.hp}, ${t("대미지 적용")}`}
              disabled={disabled}
              onPress={() => setDamageTarget(target)}
              style={[
                board.hp,
                {
                  backgroundColor: health.background,
                  borderColor: health.border,
                  overflow: "hidden",
                },
                compact && { minHeight: 64 },
              ]}
            >
              <View
                pointerEvents="none"
                style={[
                  { position: "absolute", top: 0, bottom: 0, left: 0 },
                  {
                    right: undefined,
                    width: `${health.ratio * 100}%`,
                    backgroundColor: health.fill,
                  },
                ]}
              />
              <Text style={board.hpLabel}>HP</Text>
              <Text
                adjustsFontSizeToFit
                numberOfLines={1}
                style={[
                  board.hpValue,
                  { color: health.strong },
                  compact && { fontSize: 42 },
                ]}
              >
                {player.hp}
                {!!shieldAmount(player) && (
                  <Text
                    style={{ color: "#a9e4ff", fontSize: compact ? 18 : 24 }}
                  >
                    {" "}
                    +{shieldAmount(player)}
                  </Text>
                )}
              </Text>
              {!!pendingHp[target] && (
                <Text
                  accessibilityLabel={`${label} ${t("누적 HP 변화")} ${pendingHp[target]}`}
                  style={[
                    board.pendingHp,
                    {
                      color: pendingHp[target] < 0 ? colors.danger : "#72cbbf",
                    },
                  ]}
                >
                  {pendingHp[target] > 0 ? "+" : "−"}
                  {Math.abs(pendingHp[target])}
                </Text>
              )}
            </Pressable>
            <View style={board.hpButtons}>
              {[-500, -100, 100, 500].map((amount) => (
                <Pressable
                  key={amount}
                  accessibilityRole="button"
                  accessibilityLabel={`${label} HP ${amount > 0 ? "+" : ""}${amount}`}
                  accessibilityState={{ disabled }}
                  disabled={disabled}
                  onPress={() => onHp(target, amount)}
                  style={[
                    board.hpButton,
                    {
                      backgroundColor: amount < 0 ? "#3c2028dd" : "#193b35dd",
                      opacity: disabled ? 0.4 : 1,
                    },
                  ]}
                >
                  <Text
                    adjustsFontSizeToFit
                    numberOfLines={1}
                    style={[
                      board.hpButtonText,
                      { color: amount < 0 ? colors.danger : "#72cbbf" },
                    ]}
                  >
                    {amount > 0 ? "+" : "−"}
                    {Math.abs(amount)}
                  </Text>
                </Pressable>
              ))}
            </View>
          </View>
          <View style={board.fp}>
            <SmallButton
              label={`${label} FP +1`}
              icon={pendingFp[target] > 0 ? `+${pendingFp[target]}` : "+"}
              disabled={disabled}
              onPress={() => onFp(target, 1)}
            />
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`${label} FP ${player.fp}, ${t("초기화")}`}
              disabled={disabled}
              onPress={() => onAction({ action: "fp_reset", target })}
              style={board.fpValue}
            >
              <Text style={board.hpLabel}>FP</Text>
              <Text style={board.fpNumber}>{player.fp}</Text>
            </Pressable>
            <SmallButton
              label={`${label} FP -1`}
              icon={
                pendingFp[target] < 0 ? `−${Math.abs(pendingFp[target])}` : "−"
              }
              disabled={disabled}
              onPress={() => onFp(target, -1)}
            />
          </View>
        </View>
        <ShieldPassiveRow
          player={player}
          target={target}
          disabled={disabled}
          pending={pendingShield[target]}
          onShield={(amount) => onShield(target, amount)}
          onAction={onAction}
        >
          {player.character?.passive?.adapter === "tao" ? (
            <View style={[board.passives, { paddingTop: 6 }]}>
              <PassivePanel
                player={player}
                target={target}
                definition={player.character.passive}
                disabled={disabled}
                onAction={onAction}
              />
            </View>
          ) : (
            <ScrollView
              style={board.passives}
              contentContainerStyle={{ paddingTop: 9, paddingBottom: 8 }}
              keyboardShouldPersistTaps="handled"
            >
              <PassivePanel
                player={player}
                target={target}
                definition={player.character?.passive || {}}
                disabled={disabled}
                onAction={onAction}
              />
            </ScrollView>
          )}
        </ShieldPassiveRow>
      </View>
    );
  }
  const seconds = state?.timer.ends_at
    ? Math.max(0, Math.ceil((Date.parse(state.timer.ends_at) - now) / 1000))
    : state?.timer.duration_seconds || 10;
  return (
    <CharacterFrame.Provider value={characterFrame}>
      <SafeAreaView
        style={[board.screen, characterFrame && { backgroundColor: "#0b0e14" }]}
      >
        <StatusBar hidden />
        {!!error && !setupOpen && <Notice text={error} />}
        <View style={[board.layout, portrait && { flexDirection: "column", gap: 6 }]}>
          {state ? (
            renderPlayer ? (
              renderPlayer("p1")
            ) : (
              playerPanel("p1")
            )
          ) : (
            <View style={board.placeholder}>
              <Text style={styles.text}>{t("플레이어1")}</Text>
            </View>
          )}
          <View
            style={[
              board.center,
              portrait ? board.centerPortrait : { width: centerWidth },
              characterFrame && {
                padding: 6,
                backgroundColor: "#131823",
                borderWidth: 1,
                borderColor: "rgba(255,255,255,0.09)",
                borderRadius: 18,
                gap: 6,
              },
            ]}
          >
            <View style={[board.centerTop, portrait && { width: 150 }]}>
              <SmallButton
                label={
                  state?.party
                    ? t("파티로 돌아가기")
                    : state?.type === "tournament"
                      ? t("대회로 돌아가기")
                      : t("메뉴")
                }
                icon="‹"
                onPress={
                  state?.type === "tournament" && onTournamentReturn
                    ? onTournamentReturn
                    : state?.party && onPartyReturn
                      ? onPartyReturn
                      : () => router.dismissTo("/")
                }
              />
              <Text
                numberOfLines={1}
                style={[
                  board.mode,
                  characterFrame && {
                    position: "absolute",
                    left: 44,
                    right: 44,
                    fontSize: 8,
                  },
                  mode === "shared" && {
                    color: connected ? "#72cbbf" : colors.danger,
                  },
                ]}
              >
                {state?.party
                  ? `${state.party.exchanges}/2`
                  : state?.type === "tournament"
                    ? state.tournament?.table
                    : t(mode === "shared" ? "공유" : "로컬")}
              </Text>
              {!state?.party && state?.type !== "tournament" && (
                <SmallButton
                  label={t("계산기 설정")}
                  icon="⚙"
                  onPress={onSetup}
                />
              )}
            </View>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={t("타이머")}
              accessibilityState={{ disabled }}
              disabled={disabled}
              onPress={() => onAction({ action: "timer" })}
              style={[
                board.timer,
                characterFrame && {
                  backgroundColor: "#1a1812",
                  borderColor: "rgba(232,189,98,0.3)",
                  borderRadius: 16,
                },
                state?.timer.is_running && { borderColor: colors.accent },
                portrait
                  ? { flexGrow: 1, flexDirection: "row", gap: 8, height: 44, minHeight: 44 }
                  : { height: timerHeight, minHeight: timerHeight },
              ]}
            >
              <Text
                style={[
                  board.timerLabel,
                  { fontSize: centerWidth >= 140 ? 14 : 12 },
                ]}
              >
                {t("10초 타이머")}
              </Text>
              <Text
                adjustsFontSizeToFit
                numberOfLines={1}
                style={[board.timerValue, { fontSize: timerFontSize }]}
              >
                {seconds}
              </Text>
            </Pressable>
            <View
              style={[
                board.centerActions,
                portrait && { gap: 6 },
                characterFrame && { gap: 2, justifyContent: "center" },
              ]}
            >
              <SmallButton
                label={t("되돌리기")}
                icon="↶"
                disabled={disabled}
                onPress={() => onAction({ action: "undo" })}
              />
              <SmallButton
                label={t("기록")}
                icon="≡"
                onPress={() => setHistoryOpen(true)}
              />
              {!state?.party && state?.type !== "tournament" && (
                <SmallButton label={t("공유")} icon="↗" onPress={onShare} />
              )}
            </View>
            {state?.type === "tournament" ? (
              tournamentControls
            ) : state?.party ? (
              <View style={{ gap: 8 }}>
                <Button
                  label={
                    state.party.completed
                      ? "전투 종료"
                      : `${state.party.exchanges + 1}번째 공방 완료`
                  }
                  disabled={disabled || state.party.completed}
                  onPress={() => onPartyComplete?.()}
                />
                <Button
                  label="파티로 돌아가기"
                  onPress={() => onPartyReturn?.()}
                />
              </View>
            ) : (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={t("서든 데스")}
                disabled={disabled}
                onPress={() => confirmReset(true)}
                style={[
                  board.sudden,
                  portrait && { flexGrow: 1, minWidth: 110, paddingHorizontal: 12 },
                  characterFrame && { minHeight: 44 },
                  state?.sudden_death && { backgroundColor: "#592631" },
                  disabled && { opacity: 0.4 },
                ]}
              >
                <Text style={board.suddenText}>{t("서든 데스")}</Text>
              </Pressable>
            )}
            {!!state?.sudden_death && (
              <Button
                label={`${t("남은 턴")} ${state.sudden_death_turns_remaining}`}
                disabled={disabled || !state.sudden_death_turns_remaining}
                onPress={() => onAction({ action: "sudden_turn" })}
              />
            )}
            {toolsShown && (
              <View style={portrait && { flexGrow: 1, minWidth: 150 }}>{matchTools?.(toolsCompact, portrait)}</View>
            )}
            {!ready && <Notice text="DB를 불러오는 중입니다." />}
          </View>
          {state ? (
            renderPlayer ? (
              renderPlayer("p2")
            ) : (
              playerPanel("p2")
            )
          ) : (
            <View style={board.placeholder}>
              <Text style={styles.text}>{t("플레이어2")}</Text>
            </View>
          )}
        </View>
        <LandscapeModal
          visible={setupOpen}
          title={t("계산기 설정")}
          onClose={onCloseSetup}
        >
          <Notice text={error} />
          {setup}
          {!!state && (
            <SettingColumn>
              <SettingSection>
                <SettingRow title="전체 초기화" danger>
                  <Button
                    label="초기화"
                    size="sm"
                    disabled={disabled}
                    danger
                    onPress={() => confirmReset(false)}
                  />
                </SettingRow>
              </SettingSection>
            </SettingColumn>
          )}
        </LandscapeModal>
        <CalculatorHistoryPanel
          state={state}
          visible={historyOpen}
          onClose={() => setHistoryOpen(false)}
        />
        <LandscapeModal
          visible={!!damageTarget}
          title={t("대미지 적용")}
          onClose={() => setDamageTarget(null)}
        >
          <Text style={[styles.text, { marginBottom: 12 }]}>
            {damageTarget && state?.players[damageTarget].name}
          </Text>
          <Input
            accessibilityLabel={t("대미지")}
            value={damage}
            onChangeText={setDamage}
            keyboardType="numeric"
            placeholder={t("대미지")}
          />
          <Button
            label="대미지 적용"
            disabled={
              disabled ||
              !Number.isInteger(Number(damage)) ||
              !Number(damage) ||
              Math.abs(Number(damage)) > 50000
            }
            onPress={() => {
              if (!damageTarget) return;
              Keyboard.dismiss();
              onHp(damageTarget, -Math.abs(Number(damage)));
              setDamageTarget(null);
            }}
          />
        </LandscapeModal>
      </SafeAreaView>
    </CharacterFrame.Provider>
  );
}

export type CalculatorBoardProps = React.ComponentProps<typeof CalculatorBoard>;

function SmallButton({
  label,
  icon,
  onPress,
  disabled = false,
}: {
  label: string;
  icon: string;
  onPress: () => void;
  disabled?: boolean;
}) {
  const characterFrame = React.useContext(CharacterFrame);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={() => {
        playCalculatorSound("tap");
        onPress();
      }}
      hitSlop={characterFrame ? 0 : 4}
      style={[
        board.smallButton,
        characterFrame && {
          width: 44,
          height: 44,
          borderRadius: 12,
          backgroundColor: "#1b2130",
          borderColor: "rgba(255,255,255,0.09)",
        },
        disabled && { opacity: 0.4 },
      ]}
    >
      <Text adjustsFontSizeToFit numberOfLines={1} style={board.smallIcon}>
        {icon}
      </Text>
    </Pressable>
  );
}
export function LandscapeModal({
  visible,
  title,
  onClose,
  children,
}: {
  visible: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const { t } = useApp();
  return (
    <Modal
      visible={visible}
      onRequestClose={onClose}
      presentationStyle="fullScreen"
      animationType="fade"
      supportedOrientations={["portrait", "landscape", "landscape-left", "landscape-right"]}
    >
      <SafeAreaView style={board.modal}>
        <View style={board.modalHead}>
          <Text style={board.modalTitle}>{title}</Text>
          <IconButton icon="close" label={t("닫기")} onPress={onClose} />
        </View>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          contentContainerStyle={{ padding: 16, paddingBottom: 40 }}
        >
          {children}
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

const board = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg, padding: 8 },
  layout: { flex: 1, flexDirection: "row", gap: 8 },
  player: {
    flex: 1,
    minWidth: 0,
    borderWidth: 1,
    borderRadius: 12,
    backgroundColor: colors.panel,
    padding: 8,
    overflow: "hidden",
  },
  portrait: {
    position: "absolute",
    right: -6,
    top: 30,
    width: "85%",
    opacity: 0.16,
  },
  playerHead: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginBottom: 8,
  },
  playerLabel: { color: colors.muted, fontSize: 10 },
  playerName: { color: colors.text, fontSize: 19, fontWeight: "800" },
  hand: {
    color: colors.accent,
    fontSize: 12,
    fontWeight: "700",
    borderWidth: 1,
    borderColor: colors.line,
    padding: 5,
    borderRadius: 6,
  },
  hpAndFp: { flexDirection: "row", gap: 6 },
  hp: {
    minHeight: 84,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#111111bb",
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.line,
  },
  hpLabel: { color: colors.muted, fontSize: 10, fontWeight: "700" },
  pendingHp: {
    position: "absolute",
    top: 5,
    right: 6,
    backgroundColor: "#161616dd",
    borderRadius: 7,
    paddingVertical: 3,
    paddingHorizontal: 6,
    fontSize: 14,
    fontWeight: "800",
  },
  hpValue: {
    fontSize: 54,
    lineHeight: 60,
    fontWeight: "900",
    fontVariant: ["tabular-nums"],
  },
  hpButtons: { flexDirection: "row", gap: 4 },
  hpButton: {
    flex: 1,
    minWidth: 0,
    minHeight: 42,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 7,
    paddingHorizontal: 2,
    borderWidth: 1,
    borderColor: colors.line,
  },
  hpButtonText: { fontWeight: "800", fontSize: 16 },
  fp: {
    width: 44,
    alignItems: "center",
    justifyContent: "space-between",
    gap: 4,
  },
  fpValue: {
    flex: 1,
    alignSelf: "stretch",
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#111111bb",
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 7,
  },
  fpNumber: { color: colors.accent, fontSize: 23, fontWeight: "800" },
  passives: { flex: 1, marginTop: 4 },
  center: { gap: 8 },
  // 세로 화면의 가운데 띠: 한두 줄로 감아 플레이어 칸에 높이를 남긴다.
  centerPortrait: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    justifyContent: "center",
  },
  centerTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: 2,
  },
  mode: { flex: 1, color: colors.muted, fontSize: 10, textAlign: "center" },
  smallButton: {
    width: 36,
    height: 36,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 7,
    backgroundColor: colors.panel,
  },
  smallIcon: { color: colors.accent, fontSize: 27, fontWeight: "600" },
  timer: {
    minHeight: 118,
    justifyContent: "center",
    alignItems: "center",
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 10,
    backgroundColor: colors.panel,
  },
  timerLabel: { fontSize: 12, color: colors.muted },
  timerValue: {
    fontSize: 64,
    fontWeight: "900",
    color: colors.accent,
    fontVariant: ["tabular-nums"],
  },
  centerActions: {
    flexDirection: "row",
    justifyContent: "space-between",
    gap: 4,
  },
  sudden: {
    minHeight: 40,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: "#64333c",
    borderRadius: 8,
    backgroundColor: "#2b1b20",
  },
  suddenText: { color: colors.danger, fontSize: 16, fontWeight: "800" },
  placeholder: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 12,
  },
  modal: { flex: 1, backgroundColor: colors.bg },
  modalHead: {
    minHeight: 52,
    paddingHorizontal: 16,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    borderBottomWidth: 1,
    borderColor: colors.line,
  },
  modalTitle: { color: colors.text, fontSize: 21, fontWeight: "700" },
});
