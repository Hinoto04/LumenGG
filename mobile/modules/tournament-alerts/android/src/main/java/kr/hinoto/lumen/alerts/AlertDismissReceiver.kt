package kr.hinoto.lumen.alerts

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

class AlertDismissReceiver : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val id = intent.getIntExtra(TournamentNotifications.EXTRA_TOURNAMENT, 0)
    if (id != 0) TournamentNotifications.dismissed(context, id)
  }
}
