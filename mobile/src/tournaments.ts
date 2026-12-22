import { useCallback, useRef, useState } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";
import { ApiError, request } from "./api";
import {
  legacyOverview,
  type TournamentListItem,
  type TournamentOverview,
} from "./tournament-model";
import { preference, setPreference } from "./storage";
import { userMessage } from "./errors";
import { useApp } from "./provider";

export interface TournamentSummary {
  id: number;
  name: string;
  status: string;
  format: string;
  event_date: string;
  venue: string;
  participant_name: string;
  dropped: boolean;
}
export interface TournamentMatch {
  id: number;
  tournament_id: number;
  round_id: number;
  round_number: number;
  stage: string;
  table: string;
  /** 3·4위전(예전 서버는 보내지 않는다) */
  third_place?: boolean;
  round_status: string;
  round_ends_at: string;
  set_count: number;
  status: string;
  is_bye: boolean;
  me: "p1" | "p2";
  players: {
    p1: { id: number; name: string };
    p2: { id: number; name: string } | null;
  };
  score: { p1: number; p2: number };
  winner: string;
  reported_at: string | null;
  can_report: boolean;
  can_open_calculator: boolean;
  /** 서버 2026-12 이후: "offline"(계산기) / "online"(시뮬레이터). 예전 서버는 보내지 않는다. */
  play_mode?: string;
  /** 온라인 대회 매치(BYE 제외)일 때만 있다. */
  game_entry_path?: string | null;
}
export interface TournamentDetail extends TournamentSummary {
  description: string;
  matches: TournamentMatch[];
  decks: { id: number; submission_id: number; slot: number; name: string }[];
}
export const tournamentStatus: Record<string, string> = {
  registration: "참가 접수",
  running: "진행 중",
  finished: "종료",
};

/** Read snapshots are per account. Match mutations are never queued offline. */
export function useTournamentResource<T>(path: string) {
  const { user, online } = useApp();
  const [saved, setSaved] = useState<{ key: string; data: T } | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const key = `${user?.id}:${path}`;
  const generation = useRef(0);
  const flight = useRef(false);
  const refreshRef = useRef<() => Promise<void>>(async () => {});
  useFocusEffect(
    useCallback(() => {
      const ticket = ++generation.current;
      flight.current = false;
      setMessage("");
      if (!user) {
        setSaved(null);
        setBusy(false);
        return;
      }
      const owner = user.id;
      const cache = `tournament:${key}`;
      const refresh = async () => {
        if (flight.current || ticket !== generation.current) return;
        flight.current = true;
        setBusy(true);
        try {
          const data: T = await request(path, {}, true, false, owner);
          if (ticket !== generation.current) return;
          setSaved({ key, data });
          setMessage("");
          await setPreference(cache, data);
        } catch (err) {
          if (ticket === generation.current) setMessage(userMessage(err));
        } finally {
          if (ticket === generation.current) {
            flight.current = false;
            setBusy(false);
          }
        }
      };
      refreshRef.current = refresh;
      void (async () => {
        const data = await preference<T | null>(cache, null).catch(() => null);
        if (ticket !== generation.current) return;
        if (data) setSaved({ key, data });
        await refresh();
      })();
      const timer = setInterval(() => {
        if (online && AppState.currentState === "active") void refresh();
      }, 10000);
      const app = AppState.addEventListener("change", (phase) => {
        if (phase === "active") void refresh();
      });
      return () => {
        generation.current++;
        clearInterval(timer);
        app.remove();
      };
    }, [key, online]),
  );
  return {
    data: saved?.key === key ? saved.data : null,
    message,
    busy,
    refresh: () => refreshRef.current(),
  };
}

// ---------------------------------------------------------------------------
// 대회 둘러보기·상세·참가 신청·운영(앱 1.6.0~, 서버 mobile_api/tournament_ops.py)

/**
 * 대회 상세(overview). 로그인하지 않아도 볼 수 있고, 계정마다 마지막 응답을 저장해 두었다가 먼저 보인다.
 * 서버가 아직 overview를 모르면(404) 예전 참가자 화면으로 대신 채운다(참가한 대회만).
 */
export function useTournamentOverview(id: string) {
  const { user, online } = useApp();
  const owner = user?.id;
  const [saved, setSaved] = useState<{
    key: string;
    data: TournamentOverview;
  } | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const key = `${owner ?? "guest"}:${id}`;
  const generation = useRef(0);
  const flight = useRef(false);
  const refreshRef = useRef<() => Promise<void>>(async () => {});
  useFocusEffect(
    useCallback(() => {
      const ticket = ++generation.current;
      flight.current = false;
      setMessage("");
      const cache = `tournament-overview:${key}`;
      const load = async (): Promise<TournamentOverview> => {
        try {
          return await request(
            `/tournaments/${id}/overview`,
            {},
            !!owner,
            false,
            owner,
          );
        } catch (err) {
          if (!(err instanceof ApiError) || err.status !== 404 || !owner)
            throw err;
          return legacyOverview(
            await request(`/tournaments/${id}`, {}, true, false, owner),
          );
        }
      };
      const refresh = async () => {
        if (flight.current || ticket !== generation.current) return;
        flight.current = true;
        setBusy(true);
        try {
          const data = await load();
          if (ticket !== generation.current) return;
          setSaved({ key, data });
          setMessage("");
          await setPreference(cache, data);
        } catch (err) {
          if (ticket === generation.current) setMessage(userMessage(err));
        } finally {
          if (ticket === generation.current) {
            flight.current = false;
            setBusy(false);
          }
        }
      };
      refreshRef.current = refresh;
      void (async () => {
        const data = await preference<TournamentOverview | null>(
          cache,
          null,
        ).catch(() => null);
        if (ticket !== generation.current) return;
        if (data) setSaved({ key, data });
        await refresh();
      })();
      const timer = setInterval(() => {
        if (online && AppState.currentState === "active") void refresh();
      }, 10000);
      const app = AppState.addEventListener("change", (phase) => {
        if (phase === "active") void refresh();
      });
      return () => {
        generation.current++;
        clearInterval(timer);
        app.remove();
      };
    }, [key, online]),
  );
  const apply = useCallback(
    (data: TournamentOverview) => {
      setSaved({ key, data });
      void setPreference(`tournament-overview:${key}`, data);
    },
    [key],
  );
  return {
    data: saved?.key === key ? saved.data : null,
    message,
    busy,
    refresh: () => refreshRef.current(),
    /** 조작 응답에 담겨 온 최신 상세를 바로 보인다. */
    apply,
  };
}

/** 대회 조작(참가·운영). 응답의 tournament(최신 상세)를 돌려준다. 오프라인 대기열에 넣지 않는다. */
export async function tournamentAction(
  owner: number,
  path: string,
  body: Record<string, unknown> = {},
): Promise<{ tournament?: TournamentOverview; [key: string]: any }> {
  return request(
    path,
    { method: "POST", body: JSON.stringify(body) },
    true,
    false,
    owner,
  );
}

export interface TournamentPage {
  tournaments: TournamentListItem[];
  page: number;
  has_next: boolean;
}

/** 전체 대회(scope "") 또는 내가 운영하는 대회(scope "operating"). */
export async function browseTournaments(
  scope: "" | "operating",
  status: string,
  page: number,
  signedIn: boolean,
  query = "",
): Promise<TournamentPage> {
  const params = new URLSearchParams({ page: String(page) });
  if (scope) params.set("scope", scope);
  if (status) params.set("status", status);
  if (query.trim()) params.set("q", query.trim());
  return request(`/tournaments/browse?${params}`, {}, signedIn);
}

/** 일부 공개 대회의 참가 코드로 대회 id를 찾는다. */
export async function findByJoinCode(
  code: string,
  signedIn: boolean,
): Promise<{ id: number; join_code: string }> {
  return request(
    `/tournaments/join-code/${encodeURIComponent(code.replace(/\s+/g, "").toUpperCase())}`,
    {},
    signedIn,
  );
}
