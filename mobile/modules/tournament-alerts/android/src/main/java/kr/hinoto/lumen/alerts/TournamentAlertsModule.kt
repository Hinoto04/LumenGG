package kr.hinoto.lumen.alerts

import android.content.Context
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import expo.modules.kotlin.Promise
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class TournamentAlertsModule : Module() {
  private val context: Context
    get() = appContext.reactContext?.applicationContext ?: throw Exceptions.ReactContextLost()

  /** google-services.json 없이 빌드한 앱에서는 푸시를 쓸 수 없다. 앱을 열어 둔 동안의 알림만 동작한다. */
  private val messaging: FirebaseMessaging?
    get() = if (FirebaseApp.getApps(context).isEmpty()) null else FirebaseMessaging.getInstance()

  override fun definition() = ModuleDefinition {
    Name("TournamentAlerts")

    OnCreate { TournamentNotifications.inForeground = appContext.currentActivity != null }
    OnActivityEntersForeground { TournamentNotifications.inForeground = true }
    OnActivityEntersBackground { TournamentNotifications.inForeground = false }
    OnDestroy { TournamentNotifications.inForeground = false }

    Function("allowed") { TournamentNotifications.allowed(context) }

    Function("setAccount") { userId: Int -> TournamentNotifications.setAccount(context, userId) }

    AsyncFunction("sync") { items: List<Map<String, String>> -> TournamentNotifications.sync(context, items) }

    /** 이 기기의 푸시 토큰. 쓸 수 없으면 null. */
    AsyncFunction("pushToken") { promise: Promise ->
      val service = messaging
      if (service == null) promise.resolve(null)
      else service.token.addOnCompleteListener { promise.resolve(if (it.isSuccessful) it.result else null) }
    }

    AsyncFunction("deletePushToken") { promise: Promise ->
      val service = messaging
      if (service == null) promise.resolve(null)
      else service.deleteToken().addOnCompleteListener { promise.resolve(null) }
    }
  }
}
