import React, { useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { router } from "expo-router";
import { ApiError, request } from "../src/api";
import { CharacterGrid } from "../src/character-picker";
import { playableCharacters } from "../src/character-pool";
import { CardImageViewer } from "../src/card-image-viewer";
import { localized } from "../src/core";
import { deckDescription } from "../src/deck-display";
import {
  SCORE_KEYS,
  SCORE_LABELS,
  scoresToSend,
  type ScoreKey,
  type Scores,
} from "../src/encyclopedia-model";
import { userMessage } from "../src/errors";
import { useApp } from "../src/provider";
import {
  Button,
  CachedImage,
  Input,
  ListRow,
  ListSection,
  Notice,
  Segmented,
  Skeleton,
  Stepper,
  colors,
  radius,
  space,
  styles,
  type,
} from "../src/ui";

interface CharacterInfo {
  id: number;
  graph: (number | null)[];
  playing: string;
  key_cards: { card_id: number; name: string; text: string }[];
  passives: { card_id: number; name: string; img: string }[];
  skins: string[];
  tokens: string[];
  my_comment: ({ comment: string } & Scores) | null;
  comments: ({
    id: number;
    author: string;
    created: string;
    comment: string;
  } & Scores)[];
}

const emptyScores = { power: 0, combo: 0, reversal: 0, safety: 0, tempo: 0 };

/** 캐릭터 정보(웹의 캐릭터 화면): 성향, 중요한 카드, 패시브·스킨·토큰 그림, 코멘트. */
export default function Characters() {
  const { catalog, language, online, user, t } = useApp();
  const characters = playableCharacters(catalog?.characters ?? []);
  const [picked, setPicked] = useState<number | null>(null);
  const [width, setWidth] = useState(0);
  const [info, setInfo] = useState<{ key: string; data: CharacterInfo } | null>(
    null,
  );
  const [message, setMessage] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [art, setArt] = useState("skins");
  const [viewing, setViewing] = useState("");
  const character =
    characters.find((item) => item.id === picked) ?? characters[0];
  const id = character?.id;
  const key = `${id}:${language}:${user?.id ?? ""}`;
  useEffect(() => {
    if (!id) return;
    let live = true;
    setMessage("");
    setArt("skins");
    request(`/characters/${id}?language=${language}`, {}, !!user)
      .then((data: CharacterInfo) => live && setInfo({ key, data }))
      .catch((error) => {
        if (!live) return;
        setMessage(
          error instanceof ApiError && error.status === 404
            ? "아직 공개되지 않은 캐릭터입니다."
            : userMessage(error),
        );
      });
    return () => {
      live = false;
    };
  }, [key, online, attempt]);
  const data = info?.key === key ? info.data : null;
  const images: Record<string, string[]> = {
    // 기본 그림이 스킨 목록에도 들어 있어 같은 주소는 한 번만 보인다.
    skins: [...new Set(data?.skins ?? [])],
    passives: data?.passives.map((item) => item.img).filter(Boolean) ?? [],
    tokens: [...new Set(data?.tokens ?? [])],
  };
  const arts = [
    { key: "skins", label: "스킨" },
    { key: "passives", label: "패시브" },
    { key: "tokens", label: "토큰" },
  ].filter((item) => images[item.key]!.length);
  const name = character ? localized(character, language) : "";
  const playing = data ? deckDescription(data.playing) : "";
  return (
    <ScrollView
      style={styles.screen}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{
        width: "100%",
        maxWidth: 760,
        alignSelf: "center",
        paddingBottom: 48,
      }}
    >
      <CardImageViewer
        url={viewing}
        title={name}
        onClose={() => setViewing("")}
      />
      <View onLayout={(event) => setWidth(event.nativeEvent.layout.width)}>
        {width > 0 && (
          <CharacterGrid
            characters={characters}
            value={String(id ?? "")}
            onChange={(value) => setPicked(Number(value))}
            width={width}
            horizontal
          />
        )}
      </View>
      {character && (
        <View style={{ marginTop: space.lg }}>
          <Text style={type.display}>{name}</Text>
          <Text style={styles.muted}>
            {localized(character, language, "group")} · HP{" "}
            {character.initial_hp}
          </Text>
          <Text style={[styles.text, { marginTop: space.sm, lineHeight: 22 }]}>
            {deckDescription(localized(character, language, "description"))}
          </Text>
        </View>
      )}
      <Notice text={message} />
      {!!message && (
        <Button
          label="다시 시도"
          icon="refresh"
          size="sm"
          onPress={() => setAttempt((value) => value + 1)}
        />
      )}
      {!data && !message && (
        <View style={{ gap: space.md, marginTop: space.lg }}>
          <Skeleton height={200} rounded={radius.lg} />
          <Skeleton height={140} rounded={radius.lg} />
        </View>
      )}
      {data && (
        <>
          {arts.length > 0 && (
            <View style={{ marginTop: space.lg }}>
              {arts.length > 1 && (
                <Segmented values={arts} value={art} onChange={setArt} />
              )}
              <ScrollView
                horizontal
                showsHorizontalScrollIndicator={false}
                contentContainerStyle={{ gap: space.md }}
              >
                {(images[art] ?? []).map((url) => (
                  <Pressable
                    key={url}
                    accessibilityRole="imagebutton"
                    accessibilityLabel={t("카드 이미지 크게 보기")}
                    onPress={() => setViewing(url)}
                    style={{ width: 170 }}
                  >
                    <CachedImage url={url} fill height={238} />
                  </Pressable>
                ))}
              </ScrollView>
            </View>
          )}

          {data.graph.length === SCORE_KEYS.length && (
            <>
              <Text style={pageStyles.heading}>{t("성향")}</Text>
              <View style={[styles.panel, { gap: space.sm }]}>
                {SCORE_KEYS.map((score, index) => {
                  const value = Number(data.graph[index]) || 0;
                  return (
                    <View
                      key={score}
                      accessible
                      accessibilityLabel={`${t(SCORE_LABELS[score])} ${value}/10`}
                      style={pageStyles.bar}
                    >
                      <Text style={pageStyles.barLabel}>
                        {t(SCORE_LABELS[score])}
                      </Text>
                      <View style={pageStyles.track}>
                        <View
                          style={[
                            pageStyles.fill,
                            {
                              width: `${Math.min(10, Math.max(0, value)) * 10}%`,
                            },
                          ]}
                        />
                      </View>
                      <Text style={pageStyles.barValue}>{value}</Text>
                    </View>
                  );
                })}
              </View>
            </>
          )}

          {!!playing && (
            <>
              <Text style={pageStyles.heading}>{t("특징")}</Text>
              <View style={styles.panel}>
                <Text style={[styles.text, { lineHeight: 22 }]}>{playing}</Text>
              </View>
            </>
          )}
          {data.key_cards.length > 0 && (
            <View style={{ marginTop: space.xl }}>
              <ListSection title="중요한 카드">
                {data.key_cards.map((card) => (
                  <ListRow
                    key={card.card_id}
                    icon="albums-outline"
                    title={card.name}
                    subtitle={card.text || undefined}
                    onPress={() =>
                      router.push({
                        pathname: "/card/[id]",
                        params: { id: String(card.card_id) },
                      })
                    }
                  />
                ))}
              </ListSection>
            </View>
          )}

          <Text style={pageStyles.heading}>
            {t("캐릭터 코멘트")} · {data.comments.length}
          </Text>
          {user ? (
            <CommentForm
              key={key}
              id={data.id}
              initial={data.my_comment}
              onSaved={(next) => setInfo({ key, data: next })}
            />
          ) : (
            <Notice text="로그인하면 코멘트를 쓸 수 있습니다." />
          )}
          {data.comments.map((comment) => (
            <View key={comment.id} style={[styles.panel, { gap: space.xs }]}>
              <Text style={[styles.text, { fontWeight: "700" }]}>
                {comment.author}
              </Text>
              <Text style={styles.muted}>
                {SCORE_KEYS.map(
                  (score) =>
                    `${t(SCORE_LABELS[score])} ${comment[score] || t("미평가")}`,
                ).join(" · ")}
              </Text>
              {!!comment.comment && (
                <Text style={[styles.text, { lineHeight: 21 }]}>
                  {comment.comment}
                </Text>
              )}
            </View>
          ))}
        </>
      )}
    </ScrollView>
  );
}

function CommentForm({
  id,
  initial,
  onSaved,
}: {
  id: number;
  initial: CharacterInfo["my_comment"];
  onSaved: (data: CharacterInfo) => void;
}) {
  const { user, online, language, t } = useApp();
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState(initial?.comment ?? "");
  const [scores, setScores] = useState<Record<ScoreKey, number>>(() => ({
    ...emptyScores,
    ...Object.fromEntries(
      SCORE_KEYS.map((score) => [score, initial?.[score] ?? 0]),
    ),
  }));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  // 저장하는 동안 다른 캐릭터로 옮기면 이 양식은 사라지므로 결과를 버린다.
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  const save = async () => {
    if (!user || busy) return;
    setBusy(true);
    setMessage("");
    try {
      const data = await request(
        `/characters/${id}/comment?language=${language}`,
        {
          method: "POST",
          body: JSON.stringify({
            comment: comment.trim(),
            ...scoresToSend(scores),
          }),
        },
        true,
        false,
        user.id,
      );
      if (!live.current) return;
      onSaved(data);
      setOpen(false);
    } catch (error) {
      if (live.current) setMessage(userMessage(error));
    } finally {
      if (live.current) setBusy(false);
    }
  };
  if (!open)
    return (
      <View style={{ marginBottom: space.md }}>
        <Button
          label={initial ? "내 코멘트 수정" : "코멘트 쓰기"}
          icon="create-outline"
          onPress={() => setOpen(true)}
        />
      </View>
    );
  return (
    <View style={[styles.panel, { gap: space.sm }]}>
      {SCORE_KEYS.map((score) => (
        <View key={score} style={pageStyles.scoreRow}>
          <Text style={[styles.text, { flex: 1 }]}>
            {t(SCORE_LABELS[score])}
          </Text>
          {scores[score] === 0 && (
            <Text style={styles.muted}>{t("미평가")}</Text>
          )}
          <Stepper
            label={t(SCORE_LABELS[score])}
            value={scores[score]}
            max={10}
            onChange={(value) =>
              setScores((current) => ({ ...current, [score]: value }))
            }
          />
        </View>
      ))}
      <Input
        accessibilityLabel={t("코멘트")}
        placeholder={t("코멘트")}
        multiline
        maxLength={2000}
        value={comment}
        onChangeText={setComment}
      />
      <Notice text={message} />
      <View style={styles.row}>
        <Button label="취소" disabled={busy} onPress={() => setOpen(false)} />
        <Button
          label="저장"
          variant="primary"
          loading={busy}
          disabled={!online}
          onPress={save}
        />
      </View>
    </View>
  );
}

const pageStyles = StyleSheet.create({
  heading: {
    color: colors.muted,
    fontSize: 13,
    fontWeight: "700",
    marginTop: space.xl,
    marginBottom: space.sm,
    marginLeft: space.xs,
  },
  bar: { flexDirection: "row", alignItems: "center", gap: space.sm },
  barLabel: { width: 84, color: colors.text, fontSize: 14 },
  track: {
    flex: 1,
    height: 8,
    borderRadius: radius.pill,
    backgroundColor: colors.surface2,
    overflow: "hidden",
  },
  fill: { height: "100%", backgroundColor: colors.accent },
  barValue: {
    width: 28,
    color: colors.accent,
    fontWeight: "800",
    textAlign: "right",
  },
  scoreRow: { flexDirection: "row", alignItems: "center", gap: space.sm },
});
