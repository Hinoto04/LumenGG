import assert from "node:assert/strict";
import { test } from "node:test";
import { playImageKey, playImageReplyScript, playImageRequest } from "../src/play-images";

const origin = "https://lumen.hinoto.kr";
const page = `${origin}/battlelog/play/?game=v&seat=p1&token=t`;
const cdn = "https://images.hinoto.kr/lumendb/webpsm/ST2-004.webp";
const ask = (message: object, from = page) =>
  playImageRequest(JSON.stringify({ type: "image-request", id: "i-1", url: cdn, ...message }), from, origin);

test("only image server addresses asked by the play page are accepted", () => {
  assert.deepEqual(ask({ card: 7, size: "md" }), { id: "i-1", url: cdn, card: 7, size: "md" });
  assert.deepEqual(ask({ card: "7", size: "huge" }), { id: "i-1", url: cdn, card: null, size: null });
  assert.equal(ask({ url: "https://evil.example/a.webp" }), null);
  assert.equal(ask({ url: "https://images.hinoto.kr.evil.example/a.webp" }), null);
  assert.equal(ask({ url: "http://images.hinoto.kr/a.webp" }), null);
  assert.equal(ask({ url: "file:///data/user.db" }), null);
  assert.equal(ask({ id: "');alert(1)" }), null);
  assert.equal(ask({}, "https://evil.example/battlelog/play/"), null);
  assert.equal(ask({ type: "account-request" }), null);
  assert.equal(playImageRequest("not json", page, origin), null);
  assert.equal(playImageRequest("null", page, origin), null);
});

test("cards share the file the app already stored; others follow the catalog version", () => {
  const catalog: any = { version: "v2", cards: [{ id: 7, img: "/c/lg.webp", img_mid: "/c/md.webp", img_sm: "/c/sm.webp" }, { id: 8, img: "/c/8.webp", img_mid: "", img_sm: "" }] };
  const key = (card: number | null, size: any) => playImageKey(catalog, { id: "i", url: cdn, card, size });
  assert.deepEqual(key(7, "sm"), { key: "/c/sm.webp", thumbnail: true });
  assert.deepEqual(key(7, "md"), { key: "/c/md.webp", thumbnail: false });
  assert.deepEqual(key(7, "lg"), { key: "/c/lg.webp", thumbnail: false });
  const loose = { key: `${cdn}#v2`, thumbnail: false };
  assert.deepEqual(key(8, "md"), loose);
  assert.deepEqual(key(99, "md"), loose);
  assert.deepEqual(key(null, null), loose);
  assert.deepEqual(playImageKey(null, { id: "i", url: cdn, card: 7, size: "md" }), { key: `${cdn}#`, thumbnail: false });
});

test("the reply reaches the page as an event", () => {
  const events: any[] = [];
  class CustomEvent {
    constructor(
      public type: string,
      public init: any,
    ) {}
  }
  for (const data of ["QUJD", null])
    new Function("window", "CustomEvent", playImageReplyScript("i-1", data))({ dispatchEvent: (e: any) => events.push(e) }, CustomEvent);
  assert.deepEqual(events.map((e) => [e.type, e.init.detail]), [
    ["lumen-app-image", { id: "i-1", data: "QUJD" }],
    ["lumen-app-image", { id: "i-1", data: null }],
  ]);
});
