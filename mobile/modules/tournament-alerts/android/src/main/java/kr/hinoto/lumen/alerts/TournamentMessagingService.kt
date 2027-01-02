package kr.hinoto.lumen.alerts

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

/** 앱이 꺼져 있어도 푸시를 받아 알림을 고친다. 새 토큰은 앱을 열 때 다시 등록한다(src/tournament-alerts.tsx). */
class TournamentMessagingService : FirebaseMessagingService() {
  override fun onMessageReceived(message: RemoteMessage) {
    if (message.data["type"] == "tournament") TournamentNotifications.show(this, message.data)
  }

  override fun onNewToken(token: String) = Unit
}
