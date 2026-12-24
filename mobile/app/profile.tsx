import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Linking,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { router } from "expo-router";
import type { WebView } from "react-native-webview";
import { absoluteUrl, request } from "../src/api";
import {
  BottomSheet,
  CharacterAvatar,
  CharacterGrid,
} from "../src/character-picker";
import { playableCharacters } from "../src/character-pool";
import { userMessage } from "../src/errors";
import {
  joinedSummary,
  profilePath,
  sameSelection,
  savedSelection,
  type AchievementGroup,
  type ProfileData,
  type ProfileSelection,
} from "../src/profile-model";
import {
  achievementsHtml,
  faceScript,
  pickerHtml,
  pickerMessage,
} from "../src/profile-swatches";
import { useApp } from "../src/provider";
import { SwatchView } from "../src/swatch-view";
import { displayName } from "../src/types";
import {
  Button,
  EmptyState,
  Icon,
  Input,
  ListRow,
  ListSection,
  Notice,
  Segmented,
  colors,
  space,
  styles,
} from "../src/ui";

type Tab = "customize" | "achievements" | "tournaments" | "account";

/** 마이페이지: 꾸미기(선호 캐릭터·프로필 패널·카드 슬리브), 업적, 대회 기록, 계정(닉네임). 서버 데이터라 로그인과 연결이 필요하다. */
export default function Profile() {
  const { user, language, online } = useApp();
  const [data, setData] = useState<ProfileData | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("customize");
  const userId = user?.id ?? 0;
  const owner = useRef(userId);
  owner.current = userId;

  const load = useCallback(async () => {
    if (!userId) return;
    setError("");
    try {
      const next = await request(profilePath(language), {}, true, false, userId);
      if (owner.current === userId) setData(next);
    } catch (err) {
      if (owner.current === userId) setError(userMessage(err));
    }
  }, [userId, language]);
  useEffect(() => {
    setData(null);
    if (online) void load();
    else setError("인터넷에 연결되면 마이페이지를 볼 수 있습니다.");
  }, [load, online]);

  if (!user)
    return (
      <View style={styles.screen}>
        <EmptyState
          icon="person-circle-outline"
          title="마이페이지를 보려면 로그인해주세요."
          action={{
            label: "로그인",
            icon: "log-in-outline",
            onPress: () => router.replace("/settings"),
          }}
        />
      </View>
    );
  if (!data)
    return (
      <View style={[styles.screen, { justifyContent: "center" }]}>
        {error ? (
          <EmptyState
            icon="cloud-offline-outline"
            title={error}
            action={{ label: "다시 시도", icon: "refresh", onPress: load }}
          />
        ) : (
          <ActivityIndicator color={colors.accent} />
        )}
      </View>
    );
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={screenStyles.tabs}>
        <Segmented
          value={tab}
          onChange={(value) => setTab(value as Tab)}
          values={[
            { key: "customize", label: "꾸미기" },
            { key: "achievements", label: "업적" },
            { key: "tournaments", label: "대회" },
            { key: "account", label: "계정" },
          ]}
        />
      </View>
      {/* 업적을 보고 돌아와도 저장하지 않은 선택이 남도록 탭을 옮겨도 떼지 않는다. 언어나 닉네임이 바뀌면 새로 그린다. */}
      <View style={{ flex: 1, display: tab === "customize" ? "flex" : "none" }}>
        <Customize
          key={`${language}:${displayName(data)}`}
          data={data}
          onSaved={setData}
        />
      </View>
      {tab === "achievements" && <Achievements groups={data.achievement_groups} />}
      {tab === "tournaments" && <Tournaments data={data.tournaments} />}
      {tab === "account" && <Account onRenamed={load} />}
    </View>
  );
}

function Customize({
  data,
  onSaved,
}: {
  data: ProfileData;
  onSaved: (data: ProfileData) => void;
}) {
  const { user, language, online, catalog, t } = useApp();
  const web = useRef<WebView>(null);
  const saved = useMemo(() => savedSelection(data), [data]);
  const [selection, setSelection] = useState<ProfileSelection>(saved);
  const [picking, setPicking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  // 문서는 처음 받은 값으로 한 번만 만든다. 고른 것은 문서 안에서 바뀌므로 저장해도 다시 그리지 않는다(스크롤이 유지된다).
  const [html] = useState(() => pickerHtml(data));
  const characters = useMemo(
    () => playableCharacters(catalog?.characters ?? []),
    [catalog],
  );
  const chosen = data.characters.find(
    (item) => item.id === selection.character_id,
  );
  const changed = !sameSelection(selection, saved);

  const chooseCharacter = (value: string) => {
    const id = value ? Number(value) : null;
    const icon = data.characters.find((item) => item.id === id)?.icon ?? "";
    setPicking(false);
    setMessage("");
    setSelection((current) => ({ ...current, character_id: id }));
    web.current?.injectJavaScript(faceScript(icon, displayName(data)));
  };
  const save = async () => {
    if (!user) return;
    setSaving(true);
    try {
      onSaved(
        await request(
          profilePath(language),
          { method: "POST", body: JSON.stringify(selection) },
          true,
          false,
          user.id,
        ),
      );
      setMessage("꾸미기를 저장했습니다. 다음 대전부터 적용됩니다.");
    } catch (err) {
      setMessage(userMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <View style={{ flex: 1 }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${t("선호 캐릭터")}: ${chosen?.name ?? t("선택 안 함")}`}
        onPress={() => setPicking(true)}
        style={({ pressed }) => [
          screenStyles.character,
          pressed && { backgroundColor: colors.surface2 },
        ]}
      >
        <CharacterAvatar
          character={characters.find(
            (item) => item.id === selection.character_id,
          )}
          size={40}
        />
        <Text style={[styles.text, { flex: 1 }]}>{t("선호 캐릭터")}</Text>
        <Text style={{ color: colors.muted }}>
          {chosen?.name ?? t("선택 안 함")}
        </Text>
        <Icon name="chevron-forward" size={18} color={colors.subtle} />
      </Pressable>
      <SwatchView
        ref={web}
        html={html}
        onMessage={(raw) => {
          const picked = pickerMessage(raw);
          if (picked) {
            setMessage("");
            setSelection((current) => {
              const { field, key, character } = picked;
              if (character === undefined) return { ...current, [field]: key };
              const chosen = current[field];
              return {
                ...current,
                [field]: {
                  ...(typeof chosen === "object" ? chosen : {}),
                  [character]: key,
                },
              };
            });
          }
        }}
      />
      <View style={screenStyles.footer}>
        {!!message && <Notice text={message} />}
        <Button
          label="저장"
          variant="primary"
          block
          loading={saving}
          disabled={!changed || !online}
          onPress={save}
        />
      </View>
      <BottomSheet
        visible={picking}
        title="선호 캐릭터"
        onClose={() => setPicking(false)}
      >
        {(width) => (
          <CharacterGrid
            characters={characters}
            value={selection.character_id ? String(selection.character_id) : ""}
            allLabel="선택 안 함"
            width={width}
            onChange={chooseCharacter}
          />
        )}
      </BottomSheet>
    </View>
  );
}

function Achievements({ groups }: { groups: AchievementGroup[] }) {
  const { t } = useApp();
  const html = useMemo(() => achievementsHtml(groups, t), [groups, t]);
  return <SwatchView html={html} />;
}

/** 닉네임 변경. 로그아웃·계정 삭제는 설정 화면에 있다. */
function Account({ onRenamed }: { onRenamed: () => Promise<void> }) {
  const { user, language, online, t, updateUser, sync } = useApp();
  const current =
    user?.nickname && user.nickname !== user.username ? user.nickname : "";
  const [nickname, setNickname] = useState(current);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  if (!user) return null;
  const save = async () => {
    setSaving(true);
    try {
      const response = await request(
        `/auth/nickname?language=${language}`,
        { method: "POST", body: JSON.stringify({ nickname }) },
        true,
        false,
        user.id,
      );
      await updateUser(response.user);
      setMessage(t("닉네임을 바꿨습니다."));
      await onRenamed();
      // 저장해 둔 내 덱의 작성자 이름도 새로 받는다.
      void sync();
    } catch (err) {
      setMessage(userMessage(err));
    } finally {
      setSaving(false);
    }
  };
  return (
    <ScrollView
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={screenStyles.list}
    >
      <ListSection title="닉네임">
        <View style={{ padding: space.md, gap: space.sm }}>
          <Input
            value={nickname}
            onChangeText={(value) => {
              setNickname(value);
              setMessage("");
            }}
            autoCapitalize="none"
            autoCorrect={false}
            placeholder={user.username}
            accessibilityLabel={t("닉네임")}
          />
          <Text style={styles.muted}>
            {t(
              "다른 사람에게 보이는 이름입니다. 20자까지이고 다른 사람과 겹칠 수 없습니다. 비워 두면 아이디로 표시됩니다.",
            )}
          </Text>
          {!!message && <Notice text={message} />}
          <Button
            label="저장"
            variant="primary"
            block
            loading={saving}
            disabled={!online || nickname.trim() === current}
            onPress={save}
          />
        </View>
      </ListSection>
      <ListSection title="아이디" footer="로그인할 때 씁니다.">
        <ListRow icon="person-outline" title={user.username} />
      </ListSection>
    </ScrollView>
  );
}

function Tournaments({ data }: { data: ProfileData["tournaments"] }) {
  const { t } = useApp();
  const open = (id: number | null, url = "") => {
    if (id) router.push({ pathname: "/tournament/[id]", params: { id: String(id) } });
    else if (url) void Linking.openURL(absoluteUrl(url));
  };
  return (
    <ScrollView contentContainerStyle={screenStyles.list}>
      <ListSection
        title={`${t("참가한 대회")} ${data.joined_count}`}
        footer={
          data.joined.length
            ? "전적은 승-무-패 순서이며, 부전승은 승으로 셉니다."
            : "참가한 대회가 없습니다."
        }
      >
        {data.joined.map((row, index) => (
          <ListRow
            key={`${row.tournament_id ?? row.url}:${index}`}
            title={row.name}
            subtitle={joinedSummary(row)}
            value={row.result}
            onPress={() => open(row.tournament_id, row.url)}
          />
        ))}
      </ListSection>
      <ListSection
        title={`${t("주최한 대회")} ${data.hosted_count}`}
        footer={data.hosted.length ? undefined : "주최한 대회가 없습니다."}
      >
        {data.hosted.map((row) => (
          <ListRow
            key={row.tournament_id}
            title={row.name}
            subtitle={`${row.date} · ${t("참가")} ${row.participants}`}
            value={row.status}
            onPress={() => open(row.tournament_id)}
          />
        ))}
      </ListSection>
    </ScrollView>
  );
}

const screenStyles = StyleSheet.create({
  tabs: {
    width: "100%",
    maxWidth: 760,
    alignSelf: "center",
    paddingHorizontal: space.lg,
    paddingTop: space.md,
  },
  character: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    width: "100%",
    maxWidth: 760,
    alignSelf: "center",
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
  },
  footer: {
    width: "100%",
    maxWidth: 760,
    alignSelf: "center",
    paddingHorizontal: space.lg,
    paddingVertical: space.sm,
  },
  list: {
    width: "100%",
    maxWidth: 760,
    alignSelf: "center",
    padding: space.lg,
    paddingBottom: 48,
  },
});
