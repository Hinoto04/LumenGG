import type { Side } from "./protocol";

/** 접속할 자동 판정 세션. 좌석 없이 view 토큰만 있으면 관전이다. */
export interface LiveTarget {
  view: string;
  seat: Side | "";
  token: string;
  /** 온라인 대회 운영자 관전(seat=judge 카드 공개 · judge-hidden 비공개). 좌석은 비어 있다. */
  judge?: { token: string; reveal: boolean };
}

/** 지난 게임 다시 보기. seat는 그 게임에서 사람이 앉았던 자리 중 볼 시점(없으면 서버가 고른다). */
export interface ReplayTarget {
  token: string;
  seat: Side | "";
  /** 처음 보여 줄 장면 번호(1부터). 없으면 첫 장면. */
  at?: number;
}

export type AppMode =
  | { kind: "fixtures" }
  | { kind: "live"; target: LiveTarget }
  | { kind: "replay"; target: ReplayTarget }
  | { kind: "combos" }
  | { kind: "lobby" };

/**
 * URL로 화면을 고른다.
 *   ?game=<view_token>&seat=p1&token=<seat_token>  실제 대전(좌석 생략 시 관전)
 *   ?game=<view_token>&seat=judge&token=<judge>     운영자 관전(judge-hidden: 카드 비공개)
 *   ?replay=<record_token>&seat=p1                   리플레이(지난 게임 다시 보기)
 *          &at=12                                    그 장면(1부터)에서 시작(공유의 "타이밍 지정")
 *   ?combos=1                                        콤보 루트 목록(앱의 훈련장 탭)
 *   ?fixtures#step=3&role=p1                         픽스처 보기(개발)
 *   (없음)                                           새 대전 만들기
 */
export function readMode(search = location.search): AppMode {
  const query = new URLSearchParams(search);
  if (query.has("fixtures")) return { kind: "fixtures" };
  const replay = query.get("replay");
  if (replay) {
    const seat = query.get("seat");
    const at = Number(query.get("at"));
    return {
      kind: "replay",
      target: { token: replay, seat: seat === "p1" || seat === "p2" ? seat : "", ...(Number.isInteger(at) && at > 0 ? { at } : {}) },
    };
  }
  const view = query.get("game");
  if (view) {
    const seat = query.get("seat");
    const token = query.get("token") ?? "";
    if ((seat === "judge" || seat === "judge-hidden") && token) {
      return { kind: "live", target: { view, seat: "", token: "", judge: { token, reveal: seat === "judge" } } };
    }
    return {
      kind: "live",
      target: { view, seat: (seat === "p1" || seat === "p2") && token ? seat : "", token },
    };
  }
  if (query.has("combos")) return { kind: "combos" };
  return { kind: "lobby" };
}

export function liveUrl(target: LiveTarget): string {
  const query = new URLSearchParams({ game: target.view });
  if (target.seat && target.token) {
    query.set("seat", target.seat);
    query.set("token", target.token);
  } else if (target.judge) {
    query.set("seat", target.judge.reveal ? "judge" : "judge-hidden");
    query.set("token", target.judge.token);
  }
  return `${location.pathname}?${query}`;
}

export function replayUrl(target: ReplayTarget): string {
  const query = new URLSearchParams({ replay: target.token });
  if (target.seat) query.set("seat", target.seat);
  if (target.at) query.set("at", String(target.at));
  const lang = new URLSearchParams(location.search).get("lang");
  if (lang) query.set("lang", lang);
  return `${location.pathname}?${query}`;
}
