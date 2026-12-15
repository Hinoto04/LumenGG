import { test } from "node:test";
import assert from "node:assert/strict";
import {
  cardEditions,
  cardPrintings,
  collectionFilterCount,
  collectionRows,
  emptyCollectionFilters,
  normalizeCategory,
} from "../src/collection-data";
import type { Card, CollectionItem, Pack } from "../src/types";

const item = (
  id: number,
  fields: Partial<CollectionItem> = {},
): CollectionItem => ({
  id,
  card_id: 39,
  character_id: 2,
  pack_id: 1,
  item_type: "card",
  rare: "N",
  code: "ST1-001",
  name: "번개",
  image: "",
  img_sm: "",
  ...fields,
});
const packs: Pack[] = [
  {
    id: 1,
    code: "ST1",
    released: "2024-02-20",
    localized: { ko: { name: "스타터" }, en: {}, ja: {} },
  },
  {
    id: 2,
    code: "PR",
    released: "2023-01-01",
    localized: { ko: { name: "프로모" }, en: {}, ja: {} },
  },
];
test("printing rows combine rarities but preserve reprints, skins and same-code packs", () => {
  const collection = [
    item(1),
    item(2, { rare: "R" }),
    item(3, { rare: "R" }),
    item(4, { pack_id: 2 }),
    item(5, { item_type: "skin" }),
    item(6, { card_id: 99 }),
  ];
  const before = JSON.stringify(collection);
  const rows = cardPrintings(39, { collection, packs });
  assert.equal(rows.length, 3);
  assert.equal(rows[0]!.pack?.id, 2);
  const main = rows.find(
    (row) => row.pack?.id === 1 && row.items[0]?.item_type === "card",
  )!;
  assert.deepEqual(main.rarities, ["N", "R"]);
  assert.equal(main.items.length, 3);
  assert.equal(JSON.stringify(collection), before);
});
test("missing printing references render as unknown packs and absent card links stay absent", () => {
  const rows = cardPrintings(39, {
    packs,
    collection: [
      item(1, { pack_id: null }),
      item(2, { pack_id: 404 }),
      item(3, { card_id: null }),
    ],
  });
  assert.equal(rows.length, 2);
  assert.ok(rows.every((row) => !row.pack));
  assert.deepEqual(cardPrintings(99, { packs, collection: [item(1)] }), []);
});
test("collection filter groups combine and unowned counts react to absolute quantities", () => {
  const catalog = {
    cards: [],
    collection: [
      item(1),
      item(2),
      item(3, { pack_id: 2 }),
      item(4, { character_id: 8 }),
      item(5, { rare: "R" }),
      item(6, { item_type: "skin" }),
    ],
  };
  const filters = {
    ...emptyCollectionFilters,
    pack: "1",
    character: "2",
    rare: "N",
    type: "card",
    onlyZero: true,
  };
  assert.deepEqual(
    collectionRows(catalog, filters, "", { 1: 3 }, "ko").map((row) => row.id),
    [2],
  );
  assert.deepEqual(
    collectionRows(catalog, filters, "", { 1: 0, 2: 1 }, "ko").map(
      (row) => row.id,
    ),
    [1],
  );
});
test("collection search uses displayed translations and preserves code normalization for non-card items", () => {
  const card: Card = {
    id: 39,
    code: "ST1-001",
    character_id: 2,
    type: "공격",
    ultimate: false,
    frame: 5,
    damage: 400,
    pos: "상단",
    body: "손",
    special: "",
    hit: "",
    guard: "",
    counter: "",
    g_top: "",
    g_mid: "",
    g_bot: "",
    img: "",
    img_mid: "",
    img_sm: "",
    localized: {
      ko: { name: "번개" },
      en: { name: "Lightning Strike" },
      ja: {},
    },
  };
  const catalog = {
    cards: [card],
    collection: [
      item(1),
      item(2, {
        card_id: null,
        item_type: "skin",
        code: "PR-12",
        name: "스킨",
      }),
    ],
  };
  assert.deepEqual(
    collectionRows(catalog, emptyCollectionFilters, "LIGHTNING", {}, "en").map(
      (row) => row.id,
    ),
    [1],
  );
  assert.deepEqual(
    collectionRows(catalog, emptyCollectionFilters, "ＰＲ１２", {}, "ja").map(
      (row) => row.id,
    ),
    [2],
  );
});
test("collection category filter keeps hearts, any category or none", () => {
  const catalog = {
    cards: [],
    collection: [item(1), item(2), item(3)],
  };
  const categories = { 1: 2, 3: 5 };
  const ids = (category: string) =>
    collectionRows(
      catalog,
      { ...emptyCollectionFilters, category },
      "",
      {},
      "ko",
      categories,
    ).map((row) => row.id);
  assert.deepEqual(ids(""), [1, 2, 3]);
  assert.deepEqual(ids("any"), [1, 3]);
  assert.deepEqual(ids("5"), [3]);
  assert.deepEqual(ids("4"), []);
  assert.equal(
    collectionFilterCount({ ...emptyCollectionFilters, category: "any" }),
    1,
  );
  assert.deepEqual(
    [3, 0, 6, -1, "2", null, 2.5].map(normalizeCategory),
    [3, 0, 0, 0, 2, 0, 0],
  );
});

test("판본은 같은 그림을 합치고 가장 낮은 레어도 정보로 보이며 기본 이미지를 처음 판본으로 고른다", () => {
  const packs: Pack[] = [
    { id: 1, code: "CB01", released: "2024-01-01", localized: {} as any },
    { id: 2, code: "CB02", released: "2025-01-01", localized: {} as any },
    { id: 3, code: "CB09", released: "2099-01-01", localized: {} as any },
  ];
  const card = { id: 39, img: "/b.png", code: "CB01-001" };
  const collection: CollectionItem[] = [
    item(1, { pack_id: 2, code: "CB02-010", rare: "SAR", image: "/c.png" }),
    item(2, {
      pack_id: 1,
      code: "CB01-001",
      rare: "SR",
      image: "/b.png",
      img_sm: "/b-sm.png",
    }),
    item(3, {
      pack_id: 1,
      code: "CB01-001",
      rare: "N",
      image: "/b.png",
      img_sm: "/b-n.png",
    }),
    item(4, { pack_id: 3, code: "CB09-001", rare: "SP", image: "/d.png" }),
    item(5, { pack_id: 1, code: "CB01-001", rare: "AN", image: "" }),
    item(6, { card_id: 40, pack_id: 1, image: "/other.png" }),
  ];
  const editions = cardEditions(card, { collection, packs }, "2026-12-15");
  assert.deepEqual(
    editions.map((e) => [
      e.image,
      e.code,
      e.rare,
      e.pack?.code,
      e.released,
      e.initial,
      e.thumb,
    ]),
    [
      ["/b.png", "CB01-001", "N", "CB01", true, true, "/b-n.png"],
      ["/c.png", "CB02-010", "SAR", "CB02", true, false, "/c.png"],
      ["/d.png", "CB09-001", "SP", "CB09", false, false, "/d.png"],
    ],
  );
});

test("판본 그림이 없으면 카드 기본 이미지 하나만 기본 판본으로 둔다", () => {
  const packs: Pack[] = [
    { id: 1, code: "CB09", released: "2099-01-01", localized: {} as any },
  ];
  const card = { id: 39, img: "/base.png", code: "CB09-001" };
  assert.deepEqual(
    cardEditions(
      card,
      { collection: [item(1, { image: "" })], packs },
      "2026-12-15",
    ),
    [
      {
        image: "/base.png",
        thumb: "/base.png",
        code: "CB09-001",
        rare: "",
        released: false,
        initial: true,
      },
    ],
  );
  assert.deepEqual(
    cardEditions({ ...card, img: "" }, { collection: [], packs }, "2026-12-15"),
    [],
  );
  // 다른 판본이 없으면 기본 그림이 아닌 첫 판본이 처음 보인다.
  const only = cardEditions(
    { ...card, img: "/missing.png" },
    { collection: [item(2, { image: "/x.png" })], packs },
    "2026-12-15",
  );
  assert.equal(only[0]!.initial, true);
});
