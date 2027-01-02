import { requireOptionalNativeModule } from "expo";

/** 서버(tournament/live_status.py)가 만든 알림 내용. 값은 모두 문자열이다. */
export type TournamentNotification = Record<string, string>;

export interface TournamentAlertsNative {
  /** 알림 권한이 있고 기기 설정에서 막지 않았는지 */
  allowed(): boolean;
  /** 알림을 받을 계정. 0이면 떠 있는 알림을 지우고 푸시를 무시한다. */
  setAccount(userId: number): void;
  sync(items: TournamentNotification[]): Promise<void>;
  /** Firebase 설정 없이 빌드한 앱이면 null */
  pushToken(): Promise<string | null>;
  deletePushToken(): Promise<null>;
}

/** 안드로이드에만 있다. 다른 기기와 모듈이 없는 예전 개발 빌드에서는 null. */
export default requireOptionalNativeModule<TournamentAlertsNative>(
  "TournamentAlerts",
);
