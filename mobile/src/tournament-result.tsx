import React, { useState } from "react";
import { Alert, Modal, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useApp } from "./provider";
import { request } from "./api";
import { userMessage } from "./errors";
import type { TournamentMatch } from "./tournaments";
import { resultProblem } from "./tournament-model";
import { Button, Choices, Input, Notice, styles } from "./ui";

/** 결과를 넣을 경기. 참가자 화면은 TournamentMatch를, 운영자 화면은 라운드 표의 경기를 옮겨 넘긴다. */
export type ResultTarget = Pick<
  TournamentMatch,
  | "id"
  | "tournament_id"
  | "round_number"
  | "table"
  | "set_count"
  | "players"
  | "score"
  | "winner"
  | "stage"
> & { me?: "p1" | "p2" };

export function TournamentResult({
  match,
  onClose,
  onSaved,
  operator = false,
}: {
  match: ResultTarget;
  onClose: () => void;
  onSaved: () => Promise<void>;
  /** 운영자 결과 입력·수정(/result). 아니면 참가자 결과 제출(/report). */
  operator?: boolean;
}) {
  const { user, online, t } = useApp();
  const [p1, setP1] = useState(String(match.score.p1)),
    [p2, setP2] = useState(String(match.score.p2));
  const [winner, setWinner] = useState(match.winner || ""),
    [busy, setBusy] = useState(false),
    [message, setMessage] = useState("");
  const problem = resultProblem(
    winner,
    p1,
    p2,
    match.set_count,
    match.stage === "swiss",
  );
  const submit = async () => {
    if (!user || !online || busy) return;
    setBusy(true);
    setMessage("");
    try {
      await request(
        `/tournaments/${match.tournament_id}/matches/${match.id}/${operator ? "result" : "report"}`,
        {
          method: "POST",
          body: JSON.stringify({
            winner,
            player1_score: Number(p1),
            player2_score: Number(p2),
          }),
        },
        true,
        false,
        user.id,
      );
      await onSaved();
      onClose();
    } catch (err) {
      setMessage(userMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      visible
      animationType="slide"
      presentationStyle="fullScreen"
      onRequestClose={() => {
        if (!busy) onClose();
      }}
    >
      <SafeAreaView style={styles.screen}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ paddingBottom: 32 }}
        >
          <Text style={styles.title}>
            {t(operator ? "경기 결과 입력" : "경기 결과 제출")}
          </Text>
          <Text style={styles.muted}>
            R{match.round_number} · {match.table} · {match.set_count}{" "}
            {t("세트")}
          </Text>
          <Notice
            text={
              operator
                ? "운영자로 결과를 입력합니다. 라운드가 끝나기 전까지는 다시 고칠 수 있습니다."
                : "상대와 확인한 경기 결과를 제출해주세요. 제출 후에는 직접 수정할 수 없습니다."
            }
          />
          <Text style={[styles.text, { marginTop: 12 }]}>
            {match.players.p1.name}
            {match.me === "p1" ? ` (${t("나")})` : ""}
          </Text>
          <Input
            accessibilityLabel={t("플레이어1 세트 점수")}
            value={p1}
            onChangeText={setP1}
            keyboardType="number-pad"
          />
          <Text style={styles.text}>
            {match.players.p2?.name}
            {match.me === "p2" ? ` (${t("나")})` : ""}
          </Text>
          <Input
            accessibilityLabel={t("플레이어2 세트 점수")}
            value={p2}
            onChangeText={setP2}
            keyboardType="number-pad"
          />
          <Text style={[styles.text, { marginBottom: 8 }]}>{t("승자")}</Text>
          <Choices
            value={winner}
            onChange={setWinner}
            values={[
              { key: "p1", label: match.players.p1.name },
              { key: "p2", label: match.players.p2?.name || "" },
              ...(match.stage === "swiss"
                ? [{ key: "draw", label: t("무승부") }]
                : []),
            ]}
          />
          {/* 점수를 고치는 중에는 오류 대신 입력 규칙을 미리 보여 준다(승자를 고른 뒤부터). */}
          {!!winner && <Notice text={problem} />}
          <Notice text={message} />
          {!online && (
            <Notice text="연결이 끊겼습니다. 결과는 온라인에서 제출해주세요." />
          )}
          <View style={styles.row}>
            <Button label="취소" onPress={onClose} disabled={busy} />
            <Button
              label="결과 제출"
              disabled={!online || busy || !!problem}
              onPress={() =>
                Alert.alert(
                  t("경기 결과 제출"),
                  `${match.players.p1.name} ${p1} : ${p2} ${match.players.p2?.name}\n${t("승자")}: ${winner === "draw" ? t("무승부") : match.players[winner as "p1" | "p2"]?.name}`,
                  [
                    { text: t("취소"), style: "cancel" },
                    { text: t("결과 제출"), onPress: submit },
                  ],
                )
              }
            />
          </View>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}
