import React, { useState } from "react";
import {
  FlatList,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import { useLocalSearchParams, router, Stack } from "expo-router";
import { useApp } from "../../src/provider";
import { localized } from "../../src/core";
import { relatedCards } from "../../src/encyclopedia-model";
import { CardOnlineInfo } from "../../src/site-info";
import {
  Badge,
  CachedImage,
  EmptyState,
  Icon,
  ListRow,
  ListSection,
  RichText,
  colors,
  radius,
  space,
  styles,
  type as text,
} from "../../src/ui";
import { CardStats } from "../../src/card-stats";
import { CardImageViewer } from "../../src/card-image-viewer";
import { cardEditions, cardPrintings } from "../../src/collection-data";
import { BottomSheet } from "../../src/character-picker";

export default function CardDetail() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { catalog, language, t } = useApp();
  const { width, height } = useWindowDimensions();
  const landscape = width > height;
  const [viewing, setViewing] = useState(false);
  // 고른 판본(이미지 주소). 비어 있으면 처음 판본(카드 기본 이미지)을 보인다.
  const [editionImage, setEditionImage] = useState("");
  const [choosingEdition, setChoosingEdition] = useState(false);
  const card = catalog?.cards.find((c) => c.id === Number(id));
  if (!card)
    return (
      <View style={styles.screen}>
        <EmptyState
          icon="alert-circle-outline"
          title="사용할 수 없는 카드가 있습니다."
        />
      </View>
    );
  const name = localized(card, language);
  const effect = localized(card, language, "text");
  const detail = localized(card, language, "detail_text");
  const character = catalog?.characters.find((c) => c.id === card.character_id);
  const qna = catalog?.qna.filter((q) => q.card_ids.includes(card.id)) || [];
  const related = catalog ? relatedCards(card, catalog.cards) : [];
  const printings = catalog ? cardPrintings(card.id, catalog) : [];
  const today = new Date(Date.now() + 9 * 60 * 60 * 1000)
    .toISOString()
    .slice(0, 10);
  // 카드 비율(약 1:1.4)을 유지하되 태블릿에서 지나치게 커지지 않게 한다.
  // 가로에서는 화면 높이에 맞춰 이미지를 왼쪽에 두고 정보를 오른쪽에 놓는다.
  const imageWidth = landscape
    ? Math.min(width * 0.38, (height - 140) / 1.4, 360)
    : Math.min(width - space.lg * 2, 360);
  const editions = catalog ? cardEditions(card, catalog, today) : [];
  const edition =
    editions.find((item) => item.image === editionImage) ??
    editions.find((item) => item.initial);
  const editionLabel = (item: (typeof editions)[number]) =>
    item.pack ? localized(item.pack, language) : t("기본 판본");
  const image = edition?.image || card.img || card.img_mid || card.img_sm;
  const tags = [card.pos, card.body, card.special].filter(Boolean);
  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={{ paddingBottom: 48 }}
    >
      <Stack.Screen options={{ title: name || "LumenDB" }} />
      <CardImageViewer
        url={viewing ? image : ""}
        title={name}
        onClose={() => setViewing(false)}
      />
      <BottomSheet
        visible={choosingEdition}
        title="판본 선택"
        onClose={() => setChoosingEdition(false)}
      >
        {() =>
          editions.map((item) => {
            const selected = item === edition;
            return (
              <Pressable
                key={item.image}
                accessibilityRole="radio"
                accessibilityState={{ selected }}
                accessibilityLabel={editionLabel(item)}
                onPress={() => {
                  setEditionImage(item.image);
                  setChoosingEdition(false);
                }}
                style={({ pressed }) => [
                  detailStyles.editionOption,
                  selected && detailStyles.editionSelected,
                  pressed && { backgroundColor: colors.surface2 },
                ]}
              >
                <CachedImage url={item.thumb} height={84} />
                <View style={{ flex: 1, gap: 4 }}>
                  <Text style={text.heading} numberOfLines={2}>
                    {editionLabel(item)}
                  </Text>
                  <Text style={styles.muted}>
                    {item.code + (item.rare ? " / " + item.rare : "")}
                  </Text>
                  {!item.released && <Badge label="미발매" tone="danger" />}
                </View>
                {selected && (
                  <Icon
                    name="checkmark-circle"
                    size={22}
                    color={colors.accent}
                  />
                )}
              </Pressable>
            );
          })
        }
      </BottomSheet>
      <View style={landscape ? detailStyles.split : undefined}>
        <View style={landscape ? { width: imageWidth } : undefined}>
          <Pressable
            accessibilityRole="imagebutton"
            accessibilityLabel={t("카드 이미지 크게 보기")}
            onPress={() => setViewing(true)}
            style={({ pressed }) => [
              detailStyles.image,
              { width: imageWidth },
              pressed && { opacity: 0.9 },
            ]}
          >
            <CachedImage
              url={edition?.image || card.img || card.img_mid}
              large
              height={imageWidth * 1.4}
            />
            <View style={detailStyles.zoomHint}>
              <Icon name="expand-outline" size={16} color={colors.text} />
            </View>
          </Pressable>
          {editions.length > 1 && edition && (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={t("판본 선택")}
              accessibilityHint={editionLabel(edition)}
              onPress={() => setChoosingEdition(true)}
              style={({ pressed }) => [
                detailStyles.editionButton,
                { width: imageWidth },
                pressed && { backgroundColor: colors.surface2 },
              ]}
            >
              <Icon name="images-outline" size={16} color={colors.accent} />
              <Text style={detailStyles.editionLabel} numberOfLines={1}>
                {editionLabel(edition) +
                  (edition.rare ? " · " + edition.rare : "")}
              </Text>
              <Text style={styles.muted}>
                {editions.indexOf(edition) + 1 + "/" + editions.length}
              </Text>
              <Icon name="chevron-down" size={16} color={colors.muted} />
            </Pressable>
          )}
        </View>
        <View style={landscape ? { flex: 1 } : undefined}>
          <Text style={[text.display, { marginTop: landscape ? 0 : space.lg }]}>
            {name}
          </Text>
          <View style={detailStyles.meta}>
            <Text style={styles.muted}>{card.code || "—"}</Text>
            {character && <Badge label={localized(character, language)} />}
            <Badge label={card.type} tone="accent" />
            {card.ultimate && <Badge label="얼티밋" tone="danger" />}
            {tags.map((tag) => (
              <Badge key={tag} label={tag} />
            ))}
          </View>

          <View style={{ marginTop: space.lg }}>
            <CardStats card={card} />
          </View>

          {!!effect && (
            <Section title="효과">
              <RichText text={effect} />
            </Section>
          )}
          {!!detail && (
            <Section title="보충 설명">
              <RichText text={detail} />
            </Section>
          )}
          <CardOnlineInfo id={card.id} />
        </View>
      </View>

      <Text style={detailStyles.heading}>{t("수록 정보")}</Text>
      {printings.length === 0 ? (
        <View style={styles.panel}>
          <Text style={styles.muted}>{t("수록 정보가 없습니다.")}</Text>
        </View>
      ) : (
        printings.map((printing) => {
          const thumb = printing.items.find(
            (item) => item.img_sm || item.image,
          );
          const released = printing.pack?.released;
          const upcoming = !released || released > today;
          return (
            <View key={printing.key} style={[styles.panel, detailStyles.print]}>
              {!!thumb && (
                <CachedImage url={thumb.img_sm || thumb.image} height={96} />
              )}
              <View style={{ flex: 1, gap: 4 }}>
                <Text style={text.heading} numberOfLines={2}>
                  {printing.pack
                    ? localized(printing.pack, language)
                    : t("팩 정보 없음")}
                </Text>
                <Text style={styles.muted}>
                  {t("수록번호") + " · " + (printing.code || "—")}
                </Text>
                <View style={detailStyles.meta}>
                  {printing.rarities.map((rarity) => (
                    <Badge key={rarity} label={rarity} tone="accent" />
                  ))}
                  <Badge label={printing.items[0]!.item_type} />
                  {upcoming && <Badge label="미발매" tone="danger" />}
                </View>
                {!!released && (
                  <Text style={styles.muted}>
                    {t("발매일") + " · " + released}
                  </Text>
                )}
              </View>
            </View>
          );
        })
      )}

      {related.length > 0 && (
        <>
          <Text style={detailStyles.heading}>{t("관련 카드")}</Text>
          {related.map((group) => (
            <View key={group.keyword} style={{ marginBottom: space.md }}>
              <Text style={[styles.muted, { marginBottom: space.xs }]}>
                {t(group.keyword) + " · " + group.cards.length}
              </Text>
              <FlatList
                horizontal
                showsHorizontalScrollIndicator={false}
                data={group.cards}
                keyExtractor={(item) => String(item.id)}
                initialNumToRender={5}
                contentContainerStyle={{ gap: space.sm }}
                renderItem={({ item }) => (
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={localized(item, language)}
                    onPress={() =>
                      router.push({
                        pathname: "/card/[id]",
                        params: { id: item.id },
                      })
                    }
                    style={{ width: 94, gap: 4 }}
                  >
                    <CachedImage
                      url={item.img_sm || item.img_mid || item.img}
                    />
                    <Text style={styles.muted} numberOfLines={2}>
                      {localized(item, language)}
                    </Text>
                  </Pressable>
                )}
              />
            </View>
          ))}
        </>
      )}

      {qna.length > 0 && (
        <View style={{ marginTop: space.xl }}>
          <ListSection title={t("관련 Q&A") + " · " + qna.length}>
            {qna.map((q) => (
              <ListRow
                key={q.id}
                icon="chatbubble-ellipses-outline"
                title={q.title}
                subtitle={q.tags || undefined}
                onPress={() =>
                  router.push({ pathname: "/qna/[id]", params: { id: q.id } })
                }
              />
            ))}
          </ListSection>
        </View>
      )}
    </ScrollView>
  );
}

function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  const { t } = useApp();
  return (
    <View>
      <Text style={detailStyles.heading}>{t(title)}</Text>
      <View style={styles.panel}>{children}</View>
    </View>
  );
}

const detailStyles = StyleSheet.create({
  image: {
    alignSelf: "center",
    borderRadius: radius.lg,
    overflow: "hidden",
  },
  zoomHint: {
    position: "absolute",
    right: space.sm,
    bottom: space.sm,
    width: 32,
    height: 32,
    borderRadius: radius.pill,
    backgroundColor: "rgba(0, 0, 0, 0.55)",
    alignItems: "center",
    justifyContent: "center",
  },
  meta: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    gap: 6,
    marginTop: space.sm,
  },
  heading: {
    color: colors.muted,
    fontSize: 13,
    fontWeight: "700",
    marginBottom: space.sm,
    marginTop: space.xl,
    marginLeft: space.xs,
  },
  print: { flexDirection: "row", gap: space.md, alignItems: "flex-start" },
  editionButton: {
    alignSelf: "center",
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    marginTop: space.sm,
    paddingHorizontal: space.md,
    minHeight: 40,
    borderRadius: radius.md,
    backgroundColor: colors.panel,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.line,
  },
  editionLabel: {
    flex: 1,
    color: colors.text,
    fontSize: 14,
    fontWeight: "600",
  },
  editionOption: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.sm,
    marginBottom: space.sm,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
  },
  editionSelected: {
    borderColor: colors.accent,
    backgroundColor: colors.accentSoft,
  },
  split: { flexDirection: "row", gap: space.xl, alignItems: "flex-start" },
});
