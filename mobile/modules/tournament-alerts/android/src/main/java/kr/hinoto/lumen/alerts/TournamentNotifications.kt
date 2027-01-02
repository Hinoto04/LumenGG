package kr.hinoto.lumen.alerts

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import java.util.Date

/**
 * 대회마다 알림을 두 개 쓴다.
 * - 진행 상황: 소리 없이 떠 있으면서 남은 시간을 세고, 새 내용이 오면 그 자리에서 바뀐다.
 * - 소식: 라운드 시작·종료처럼 새 일이 생겼을 때만 소리를 낸다.
 *
 * 내용은 서버(tournament/live_status.py)가 만든다. 푸시와 앱이 직접 받은 목록이 같은 길을 지난다.
 */
object TournamentNotifications {
  private const val LIVE_CHANNEL = "tournament_live"
  private const val NEWS_CHANNEL = "tournament_news"
  private const val LIVE_TAG = "tournament-live"
  private const val NEWS_TAG = "tournament-news"
  private const val HOUR = 3_600_000L
  /** 진행 상황이 같은 내용을 계속 보여 주므로 소식은 오래 남기지 않는다. */
  private const val NEWS_TIMEOUT = HOUR / 4
  /** Notification.EXTRA_REQUEST_PROMOTED_ONGOING(API 36.1) */
  private const val EXTRA_PROMOTED = "android.requestPromotedOngoing"
  private const val PROMOTED_LINES = 3
  private const val PROMOTED_LINE_LENGTH = 36
  const val EXTRA_TOURNAMENT = "tournament_id"

  /** 앱 화면이 보이는 중인지(TournamentAlertsModule이 알려 준다). */
  @Volatile var inForeground = false

  private fun prefs(context: Context): SharedPreferences =
    context.getSharedPreferences("tournament_alerts", Context.MODE_PRIVATE)

  /** 알림을 받을 계정. 0이면 끈 상태이고 떠 있는 알림도 지운다. */
  @Synchronized
  fun setAccount(context: Context, userId: Int) {
    if (prefs(context).getInt("user", 0) == userId) return
    shownIds(context).forEach { cancel(context, it) }
    prefs(context).edit().clear().putInt("user", userId).apply()
  }

  private fun shownIds(context: Context): Set<Int> =
    prefs(context).getStringSet("shown", emptySet()).orEmpty().mapNotNull { it.toIntOrNull() }.toSet()

  private fun setShown(context: Context, id: Int, shown: Boolean) {
    val ids = shownIds(context).let { if (shown) it + id else it - id }
    prefs(context).edit().putStringSet("shown", ids.map { it.toString() }.toSet()).apply()
  }

  private fun cancel(context: Context, id: Int) {
    NotificationManagerCompat.from(context).apply {
      cancel(LIVE_TAG, id)
      cancel(NEWS_TAG, id)
    }
  }

  /** 사용자가 진행 상황 알림을 밀어서 지웠다. 다음 소식이 올 때까지 다시 띄우지 않는다. */
  @Synchronized
  fun dismissed(context: Context, id: Int) {
    prefs(context).edit().putBoolean("dismissed:$id", true).apply()
  }

  /** 서버가 준 목록으로 맞춘다. 목록에 없는 대회의 진행 상황은 지운다. */
  @Synchronized
  fun sync(context: Context, items: List<Map<String, String>>) {
    val ids = items.mapNotNull { it["tournament_id"]?.toIntOrNull() }.toSet()
    (shownIds(context) - ids).forEach {
      NotificationManagerCompat.from(context).cancel(LIVE_TAG, it)
      setShown(context, it, false)
    }
    items.forEach { show(context, it) }
  }

  @Synchronized
  fun show(context: Context, data: Map<String, String>) {
    val prefs = prefs(context)
    val id = data["tournament_id"]?.toIntOrNull() ?: return
    val user = prefs.getInt("user", 0)
    if (user == 0 || data["user_id"]?.toIntOrNull() != user) return
    // 늦게 도착한 옛 내용은 버린다.
    val version = data["v"]?.toLongOrNull() ?: 0L
    if (version < prefs.getLong("version:$id", 0L)) return
    prefs.edit().putLong("version:$id", version).apply()
    if (!allowed(context)) return
    createChannels(context)

    val key = data["alert_key"]
    if (!key.isNullOrEmpty() && key != prefs.getString("alert:$id", null)) {
      prefs.edit().putString("alert:$id", key).remove("dismissed:$id").apply()
      // 앱을 보고 있으면 다음 게임 준비는 화면에 이미 나온다.
      if (!(data["alert_kind"] == "game" && inForeground)) news(context, id, data)
    }
    if (data["state"] == "finished") {
      NotificationManagerCompat.from(context).cancel(LIVE_TAG, id)
      setShown(context, id, false)
    } else if (!prefs.getBoolean("dismissed:$id", false)) {
      live(context, id, data)
    }
  }

  fun allowed(context: Context): Boolean =
    (Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(
      context, Manifest.permission.POST_NOTIFICATIONS,
    ) == PackageManager.PERMISSION_GRANTED) && NotificationManagerCompat.from(context).areNotificationsEnabled()

  private fun createChannels(context: Context) {
    val manager = context.getSystemService(NotificationManager::class.java)
    manager.createNotificationChannel(
      NotificationChannel(
        LIVE_CHANNEL, context.getString(R.string.lumen_channel_live), NotificationManager.IMPORTANCE_DEFAULT,
      ).apply {
        // 중요도를 낮추면 "무음" 칸으로 밀려 상태 표시줄에 안 보인다. 소리와 진동만 끈다.
        setSound(null, null)
        enableVibration(false)
        setShowBadge(false)
      },
    )
    manager.createNotificationChannel(
      NotificationChannel(
        NEWS_CHANNEL, context.getString(R.string.lumen_channel_news), NotificationManager.IMPORTANCE_HIGH,
      ).apply { enableVibration(true) },
    )
  }

  private fun builder(context: Context, channel: String, data: Map<String, String>) =
    NotificationCompat.Builder(context, channel)
      .setSmallIcon(R.drawable.lumen_ic_tournament)
      .setColor(0xFFD9B45B.toInt())
      .setSubText(data["name"])
      .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
      .setContentIntent(open(context, data["url"]))
      .apply {
        for (prefix in listOf("action", "action2")) {
          val label = data["${prefix}_label"] ?: continue
          val intent = open(context, data["${prefix}_url"]) ?: continue
          addAction(0, label, intent)
        }
      }

  @Suppress("MissingPermission") // show()가 allowed()로 확인한다.
  private fun live(context: Context, id: Int, data: Map<String, String>) {
    val endsAt = data["ends_at"]?.toLongOrNull()
    val lines = (data["lines"]?.takeIf { it.isNotEmpty() } ?: data["text"].orEmpty()).split("\n").toMutableList()
    // Android 16부터: 다른 알림과 묶이지 않고 위에 고정되며 상태 표시줄에 남은 시간이 나온다.
    // 이 모양은 본문을 세 줄까지만 보여 주므로, 남은 매치가 많으면 전부 펼쳐지는 보통 알림으로 둔다.
    val promoted = lines.size <= PROMOTED_LINES && lines.all { it.length <= PROMOTED_LINE_LENGTH }
    if (endsAt != null && !promoted) {
      val time = android.text.format.DateFormat.getTimeFormat(context).format(Date(endsAt))
      lines.add("${data["end_label"].orEmpty()} $time")
    }
    val dismiss = Intent(context, AlertDismissReceiver::class.java).putExtra(EXTRA_TOURNAMENT, id)
    val builder = builder(context, LIVE_CHANNEL, data)
      .setContentTitle(data["title"])
      .setContentText(data["text"])
      .setStyle(NotificationCompat.BigTextStyle().bigText(lines.joinToString("\n")))
      .setOngoing(true)
      .setOnlyAlertOnce(true)
      .setCategory(NotificationCompat.CATEGORY_STATUS)
      .setShowWhen(false)
      .setGroup("$LIVE_TAG-$id")
      .addExtras(Bundle().apply { putBoolean(EXTRA_PROMOTED, promoted) })
      .setTimeoutAfter(12 * HOUR)
      .setDeleteIntent(
        PendingIntent.getBroadcast(
          context, id, dismiss, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        ),
      )
    if (endsAt != null) {
      // 시스템이 직접 세므로 서버나 앱이 깨어 있을 필요가 없다. 시간이 지나면 음수로 넘어간다.
      builder.setWhen(endsAt).setUsesChronometer(true).setChronometerCountDown(true)
    }
    NotificationManagerCompat.from(context).notify(LIVE_TAG, id, builder.build())
    setShown(context, id, true)
  }

  @Suppress("MissingPermission")
  private fun news(context: Context, id: Int, data: Map<String, String>) {
    val notification = builder(context, NEWS_CHANNEL, data)
      .setContentTitle(data["alert_title"])
      .setContentText(data["alert_text"])
      .setStyle(NotificationCompat.BigTextStyle().bigText(data["alert_text"]))
      .setPriority(NotificationCompat.PRIORITY_HIGH)
      .setDefaults(NotificationCompat.DEFAULT_ALL)
      .setCategory(NotificationCompat.CATEGORY_EVENT)
      .setAutoCancel(true)
      .setTimeoutAfter(NEWS_TIMEOUT)
      .build()
    NotificationManagerCompat.from(context).apply {
      // 같은 자리의 이전 소식을 지워야 새 소식이 다시 화면 위로 뜬다.
      cancel(NEWS_TAG, id)
      notify(NEWS_TAG, id, notification)
    }
  }

  /** 앱 안의 대회 화면으로만 연다. */
  private fun open(context: Context, path: String?): PendingIntent? {
    if (path == null || !path.startsWith("/tournament/")) return null
    val intent = Intent(Intent.ACTION_VIEW, Uri.parse("lumendb://$path"))
      .setPackage(context.packageName)
      .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    return PendingIntent.getActivity(
      context, path.hashCode(), intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
  }
}
