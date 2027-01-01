import assert from "node:assert/strict";
import { test } from "node:test";
import { bridgeReplyScript, bridgeRequest, bridgeSetupScript } from "../src/play-bridge";

const origin = "https://lumen.hinoto.kr";
const page = `${origin}/battlelog/play/?game=v&seat=p1&token=t`;
const ask = (method: string, url: string, body?: unknown, from = page) =>
  bridgeRequest(JSON.stringify({ type: "account-request", id: "a-1", method, url, body }), from, origin);

test("allowed requests map to the app API", () => {
  assert.deepEqual(ask("GET", "/battlelog/play/api/combo-routes/?mine=1&q=a"), {
    id: "a-1",
    path: "/simulator/combo-routes?mine=1&q=a",
    init: { method: "GET" },
  });
  assert.deepEqual(ask("POST", "/battlelog/play/api/combo-routes/7/", { delete: true }), {
    id: "a-1",
    path: "/simulator/combo-routes/7",
    init: { method: "POST", body: '{"delete":true}' },
  });
  assert.equal(ask("POST", "/battlelog/play/api/replays/tok_1-a/save/", {})?.path, "/simulator/replays/tok_1-a/save");
  assert.equal(ask("GET", "/battlelog/play/api/replays/tok/account/")?.path, "/simulator/replays/tok/account");
});

test("everything else is ignored", () => {
  assert.equal(ask("GET", "/battlelog/play/api/records/"), null);
  assert.equal(ask("GET", "/battlelog/play/api/replays/tok/save/"), null);
  assert.equal(ask("DELETE", "/battlelog/play/api/combo-routes/7/"), null);
  assert.equal(ask("POST", "/battlelog/play/api/combo-routes/../../auth/logout/", {}), null);
  assert.equal(ask("GET", "https://evil.example/battlelog/play/api/combo-routes/"), null);
  assert.equal(ask("GET", "/battlelog/play/api/combo-routes/", undefined, "https://evil.example/battlelog/play/"), null);
  assert.equal(ask("GET", "/battlelog/play/api/combo-routes/", undefined, `${origin}/qna/1/`), null);
  assert.equal(bridgeRequest("not json", page, origin), null);
  assert.equal(bridgeRequest("null", page, origin), null);
});

test("scripts deliver the reply without breaking out of the string", () => {
  const events: any[] = [];
  const window: any = { dispatchEvent: (event: any) => events.push(event) };
  class CustomEvent {
    constructor(
      public type: string,
      public init: any,
    ) {}
  }
  const data = { name: `"');</script>\u2028\n` };
  new Function("window", "CustomEvent", bridgeReplyScript("a-1", 200, data))(window, CustomEvent);
  assert.equal(events[0].type, "lumen-app-reply");
  assert.deepEqual(events[0].init.detail, { id: "a-1", status: 200, data });
  new Function("window", bridgeSetupScript(true))(window);
  assert.deepEqual(window.LumenAppBridge, { version: 1, signedIn: true, images: true });
});
