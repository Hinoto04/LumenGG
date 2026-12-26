import React, { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, ScrollView, StyleSheet, Text, View } from "react-native";
import { CharacterAvatar, CharacterTile } from "../src/character-picker";
import { drawCharacter, playableCharacters, toggleExcluded } from "../src/character-pool";
import { request } from "../src/api";
import { localized } from "../src/core";
import { useApp } from "../src/provider";
import type { Character } from "../src/types";
import { Button, EmptyState, colors, radius, space, styles, tapFeedback, type } from "../src/ui";

const ROLL_STEPS = 10;
const ROLL_STEP_MS = 70;
const FACE = 56;

/** 캐릭터 추천: 고른 풀에서 캐릭터 하나를 무작위로 뽑는다. 들어올 때마다 전체 선택으로 시작한다. */
export default function CharacterRandom() {
  const { catalog, language, user, online, t } = useApp();
  const characters = playableCharacters(catalog?.characters ?? []);
  const [excluded, setExcluded] = useState<ReadonlySet<number>>(new Set());
  const [shown, setShown] = useState<Character | null>(null);
  const [rolling, setRolling] = useState(false);
  const [width, setWidth] = useState(0);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const reduceMotion = useRef(false);
  const pool = characters.filter((character) => !excluded.has(character.id));

  useEffect(() => {
    AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => {
        reduceMotion.current = value;
      })
      .catch(() => undefined);
    return () => {
      if (timer.current) clearInterval(timer.current);
    };
  }, []);

  const draw = () => {
    if (rolling) return;
    const picked = drawCharacter(pool);
    if (!picked) return;
    const finish = () => {
      setShown(picked);
      setRolling(false);
      tapFeedback();
      AccessibilityInfo.announceForAccessibility(localized(picked, language));
      if (user && online) {
        void request("/activity", { method: "POST", body: JSON.stringify({ kind: "random_pick" }) }).catch(() => undefined);
      }
    };
    if (reduceMotion.current || pool.length === 1) {
      finish();
      return;
    }
    // 결과는 이미 정해졌다. 얼굴을 잠깐 돌려 같은 캐릭터가 또 나와도 새로 뽑은 것이 보이게 한다.
    setRolling(true);
    let step = 0;
    timer.current = setInterval(() => {
      step += 1;
      if (step < ROLL_STEPS) {
        setShown(drawCharacter(pool));
        return;
      }
      if (timer.current) clearInterval(timer.current);
      timer.current = null;
      finish();
    }, ROLL_STEP_MS);
  };

  if (!characters.length)
    return (
      <View style={styles.screen}>
        <EmptyState icon="people-outline" title="캐릭터 정보가 없습니다." />
      </View>
    );

  const gap = space.sm;
  const columns = Math.max(3, Math.floor((width + gap) / (FACE + 16 + gap)));
  const cell = Math.floor((width - gap * (columns - 1)) / columns);
  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={{ width: "100%", maxWidth: 760, alignSelf: "center", paddingBottom: 40 }}
    >
      <View style={screenStyles.result}>
        <CharacterAvatar character={shown} size={128} selected={!!shown && !rolling} />
        <Text style={[type.title, { textAlign: "center" }]} numberOfLines={1}>
          {shown ? localized(shown, language) : t("누구를 플레이할까요?")}
        </Text>
        <Button
          label="랜덤"
          icon="shuffle"
          variant="primary"
          block
          disabled={rolling || !pool.length}
          onPress={draw}
        />
        {!pool.length && <Text style={styles.muted}>{t("캐릭터를 1명 이상 선택해주세요.")}</Text>}
      </View>
      <View style={screenStyles.poolHead}>
        <Text style={[styles.text, { flex: 1, fontWeight: "700" }]}>
          {t("캐릭터 풀")} {pool.length}/{characters.length}
        </Text>
        <Button
          label="전체 선택"
          size="sm"
          disabled={rolling || pool.length === characters.length}
          onPress={() => setExcluded(new Set())}
        />
        <Button
          label="전체 해제"
          size="sm"
          disabled={rolling || !pool.length}
          onPress={() => setExcluded(new Set(characters.map((character) => character.id)))}
        />
      </View>
      <View style={screenStyles.grid} onLayout={(event) => setWidth(event.nativeEvent.layout.width)}>
        {width > 0 &&
          characters.map((character) => (
            <CharacterTile
              key={character.id}
              character={character}
              label={localized(character, language)}
              selected={!excluded.has(character.id)}
              size={FACE}
              width={cell}
              multiple
              onPress={() => {
                if (!rolling) setExcluded((current) => toggleExcluded(current, character.id));
              }}
            />
          ))}
      </View>
    </ScrollView>
  );
}

const screenStyles = StyleSheet.create({
  result: {
    alignItems: "center",
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.line,
    backgroundColor: colors.panel,
  },
  poolHead: { flexDirection: "row", alignItems: "center", gap: space.sm, marginTop: space.lg, marginBottom: space.md },
  grid: { flexDirection: "row", flexWrap: "wrap", columnGap: space.sm, rowGap: space.md },
});
