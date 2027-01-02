package org.veyraapp

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.MediaMetadata
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.net.Uri
import android.os.SystemClock
import android.service.notification.NotificationListenerService
import java.net.URI
import kotlin.math.abs

internal enum class GestureState {
    IDLE, DOUBLE_TAP_DETECTED, MEDIA_RESOLVING, ARMED, SWIPE_DETECTED,
    TARGET_SELECTED, TRANSFERRING, DELIVERED, OPENED, FAILED, CANCELLED
}

internal enum class Direction(val mapping: String, val arrow: String) {
    RIGHT("direction_0", "→"), LEFT("direction_1", "←"), UP("direction_2", "↑"), DOWN("direction_3", "↓");

    companion object {
        fun fromDelta(x: Float, y: Float, min: Float): Direction? {
            if (maxOf(abs(x), abs(y)) < min) return null
            return if (abs(x) >= abs(y)) {
                if (x > 0) RIGHT else LEFT
            } else if (y < 0) UP else DOWN
        }
    }
}

internal sealed interface ResolvedMedia {
    val owner: String?
    data class Link(val url: String, override val owner: String? = null) : ResolvedMedia
    data class File(val uri: Uri, override val owner: String? = null) : ResolvedMedia
}

internal class GlobalGestureEngine(private val changed: (GestureState) -> Unit) {
    var state = GestureState.IDLE
        private set

    fun advance(next: GestureState) {
        check(next in transitions.getValue(state)) { "Invalid gesture transition $state → $next" }
        state = next
        changed(next)
    }

    companion object {
        private val terminal = setOf(GestureState.IDLE)
        private val transitions = mapOf(
            GestureState.IDLE to setOf(GestureState.DOUBLE_TAP_DETECTED, GestureState.MEDIA_RESOLVING, GestureState.TARGET_SELECTED),
            GestureState.DOUBLE_TAP_DETECTED to setOf(GestureState.MEDIA_RESOLVING, GestureState.CANCELLED),
            GestureState.MEDIA_RESOLVING to setOf(GestureState.ARMED, GestureState.FAILED, GestureState.CANCELLED),
            GestureState.ARMED to setOf(GestureState.SWIPE_DETECTED, GestureState.CANCELLED),
            GestureState.SWIPE_DETECTED to setOf(GestureState.TARGET_SELECTED, GestureState.FAILED),
            GestureState.TARGET_SELECTED to setOf(GestureState.TRANSFERRING, GestureState.FAILED),
            GestureState.TRANSFERRING to setOf(GestureState.DELIVERED, GestureState.FAILED, GestureState.CANCELLED),
            GestureState.DELIVERED to setOf(GestureState.OPENED, GestureState.IDLE),
            GestureState.OPENED to terminal,
            GestureState.FAILED to terminal,
            GestureState.CANCELLED to terminal
        )
    }
}

private fun validatedWebUrl(raw: String): URI? {
    if (raw.toByteArray(Charsets.UTF_8).size > 4096 || raw.any { it.isISOControl() || it == '\\' }) return null
    val uri = runCatching { URI(raw) }.getOrNull() ?: return null
    return uri.takeIf { it.scheme?.lowercase() in setOf("http", "https") && it.host != null && it.rawUserInfo == null }
}

internal object SharedMediaResolver {
    fun resolve(intent: Intent): ResolvedMedia? {
        if (intent.action != Intent.ACTION_SEND) return null
        @Suppress("DEPRECATION")
        val stream = runCatching { intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM) }.getOrNull()
        if (stream?.scheme == "content") return ResolvedMedia.File(stream)
        val shared = runCatching { intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString() }.getOrNull()
        val url = shared?.take(8192)?.let { Regex("https?://[^\\s<>\"]+", RegexOption.IGNORE_CASE).find(it)?.value }
        return url?.let(::validatedWebUrl)?.let { ResolvedMedia.Link(it.toString()) }
    }
}

class VeyraMediaListener : NotificationListenerService()

internal class SessionMediaResolver(private val context: Context) {
    private val listener = ComponentName(context, VeyraMediaListener::class.java)
    private val manager = context.getSystemService(MediaSessionManager::class.java)

    fun resolve(): ResolvedMedia? {
        val session = runCatching { manager.getActiveSessions(listener) }.getOrNull()
            ?.filter { it.playbackState?.state == PlaybackState.STATE_PLAYING }
            ?.singleOrNull() ?: return null
        val value = session.metadata?.getString(MediaMetadata.METADATA_KEY_MEDIA_URI) ?: return null
        val uri = Uri.parse(value)
        if (uri.scheme == "content" && context.checkUriPermission(
                uri, android.os.Process.myPid(), android.os.Process.myUid(), Intent.FLAG_GRANT_READ_URI_PERMISSION
            ) == PackageManager.PERMISSION_GRANTED &&
            context.contentResolver.getType(uri)?.startsWith("video/") == true
        ) {
            return ResolvedMedia.File(uri, session.packageName)
        }
        val web = validatedWebUrl(value) ?: return null
        val playback = session.playbackState
        val seconds = playback?.let {
            if (it.position < 0) null else {
                val elapsed = if (it.lastPositionUpdateTime > 0)
                    (SystemClock.elapsedRealtime() - it.lastPositionUpdateTime).coerceAtLeast(0L) else 0L
                ((it.position + elapsed * it.playbackSpeed.toDouble()) / 1000).toLong().coerceAtLeast(0)
            }
        }
        return ResolvedMedia.Link(withYouTubeTimestamp(web, seconds), session.packageName)
    }

    private fun withYouTubeTimestamp(url: URI, seconds: Long?): String {
        val host = url.host.lowercase()
        if (seconds == null || seconds == 0L || url.port !in listOf(-1, 80, 443)) return url.toString()
        val parsed = Uri.parse(url.toString())
        val id = when {
            host == "youtu.be" -> parsed.pathSegments.singleOrNull()
            host in setOf("youtube.com", "www.youtube.com", "m.youtube.com") && url.path == "/watch" ->
                parsed.getQueryParameter("v")
            else -> null
        }
        if (id == null || !id.matches(Regex("[A-Za-z0-9_-]{11}"))) return url.toString()
        return "https://www.youtube.com/watch?v=$id&t=${seconds}s"
    }
}
