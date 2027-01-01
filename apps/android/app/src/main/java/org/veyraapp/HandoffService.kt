package org.veyraapp

import android.Manifest
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.net.ConnectivityManager
import android.net.Network
import android.net.LinkProperties
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.view.GestureDetector
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.WindowManager
import android.widget.TextView
import android.widget.Toast
import java.io.IOException
import java.util.concurrent.Executors

class HandoffService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()
    private val monitoring = Executors.newSingleThreadExecutor()
    private val storage by lazy { Peers(this) }
    private val staging by lazy { Staging(this, quick = true) }
    private val settings by lazy { getSharedPreferences("settings", MODE_PRIVATE) }
    private val windows by lazy { getSystemService(WindowManager::class.java) }
    private val notifications by lazy { getSystemService(NotificationManager::class.java) }
    private val connectivity by lazy { getSystemService(ConnectivityManager::class.java) }
    private val resolver by lazy { SessionMediaResolver(this) }
    private val engine = GlobalGestureEngine(::render)
    private val expiry = Runnable { if (engine.state == GestureState.ARMED) engine.advance(GestureState.CANCELLED) }
    private val probe = Runnable { refreshTargets() }
    private lateinit var discovery: Discovery
    private var found = emptyList<Found>()
    private var armedTargets = emptyList<Peer>()
    private var singleTrusted = false
    private var media: ResolvedMedia? = null
    private var overlay: TextView? = null
    private var active: Attempt? = null
    private var started = false
    private var disposed = false
    private var refreshInProgress = false
    private var resumeRequested = false
    private var feedback = R.string.quick_failed
    private var overlayLayout: WindowManager.LayoutParams? = null
    private val networkChanged = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) = networkChanged()
        override fun onLost(network: Network) = networkChanged()
        override fun onLinkPropertiesChanged(network: Network, linkProperties: LinkProperties) = networkChanged()
    }
    private val rediscover = Runnable {
        discovery.stop()
        discovery.start()
        refreshTargets()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP || !settings.getBoolean(ENABLED, false)) {
            settings.edit().putBoolean(ENABLED, false).apply()
            stopSelf()
            return START_NOT_STICKY
        }
        if (!started) {
            notifications.createNotificationChannel(NotificationChannel(CHANNEL,
                getString(R.string.quick_title), NotificationManager.IMPORTANCE_LOW))
            notifications.createNotificationChannel(NotificationChannel(RESULT_CHANNEL,
                getString(R.string.quick_results), NotificationManager.IMPORTANCE_LOW))
            startForeground(NOTIFICATION, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
            started = true
            discovery = Discovery(this, {
                if (!disposed) {
                    found = it
                    main.removeCallbacks(probe)
                    main.postDelayed(probe, 350)
                }
            }) { found = emptyList() }
            connectivity.registerNetworkCallback(NetworkRequest.Builder()
                .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                .addTransportType(NetworkCapabilities.TRANSPORT_ETHERNET)
                .build(), networkChanged)
            discovery.start()
            refreshTargets()
        }
        when (intent?.action) {
            ARM -> arm(false, showTemporarily = true)
            RESUME -> {
                resumeRequested = true
                refreshTargets()
            }
            else -> updateOverlay()
        }
        return START_STICKY
    }

    private fun notification(): Notification {
        val settingsIntent = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.veyra_icon)
            .setContentTitle(getString(R.string.quick_notification))
            .setContentIntent(settingsIntent)
            .setOngoing(true)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .addAction(notificationAction(R.string.quick_arm, ARM, 1))
            .addAction(notificationAction(R.string.retry, RESUME, 2))
            .addAction(notificationAction(R.string.quick_stop, STOP, 3))
            .build()
    }

    private fun notificationAction(label: Int, action: String, request: Int): Notification.Action {
        val intent = PendingIntent.getService(this, request, Intent(this, HandoffService::class.java).setAction(action),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return Notification.Action.Builder(null, getString(label), intent).build()
    }

    private fun networkChanged() {
        main.post {
            if (!disposed) {
                main.removeCallbacks(rediscover)
                main.postDelayed(rediscover, 400)
            }
        }
    }

    private fun refreshTargets() {
        main.removeCallbacks(probe)
        main.postDelayed(probe, 50_000)
        if (disposed || refreshInProgress || active != null) return
        refreshInProgress = true
        val records = found
        val shouldResume = resumeRequested
        resumeRequested = false
        monitoring.execute {
            val trusted = runCatching { storage.load() }.getOrDefault(emptyList())
            if (!shouldResume) trusted.take(4).forEach { peer ->
                runCatching {
                    connect(peer, records, Attempt(), 650).use {
                        it.authenticate(peer)
                        it.send("PING").expect("PONG")
                    }
                }
            }
            main.post {
                if (disposed) return@post
                refreshInProgress = false
                if (shouldResume) {
                    if (engine.state == GestureState.IDLE) restoreTransfer(trusted)
                    else notificationResult(R.string.quick_failed)
                }
                if (resumeRequested) refreshTargets()
            }
        }
    }

    private fun candidates(peer: Peer, records: List<Found>): List<Endpoint> =
        (records.filter {
            val prefix = "Veyra ${peer.pin.take(12)}"
            it.name == prefix || it.name.startsWith("$prefix ")
        }.map { it.address } + peer.address).distinct().take(4).let { endpoints ->
            if (peer.address in endpoints) endpoints else endpoints.take(3) + peer.address
        }

    private fun connect(peer: Peer, records: List<Found>, attempt: Attempt, timeout: Int = 1200): Wire {
        var last: IOException? = null
        for (endpoint in candidates(peer, records)) {
            attempt.check()
            try {
                return Wire.connect(endpoint, peer.pin, attempt, timeout)
            } catch (failure: IOException) {
                last = failure
            }
        }
        throw last ?: WireFailure("NO_TARGET")
    }

    private fun updateOverlay(temporary: Boolean = false) {
        if (!Settings.canDrawOverlays(this) || (!settings.getBoolean(OVERLAY, false) && !temporary)) {
            removeOverlay()
            return
        }
        if (overlay != null) return
        val layout = WindowManager.LayoutParams(dp(52), dp(52),
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT).apply {
            gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
            y = dp(115)
        }
        val button = TextView(this).apply {
            textSize = 14f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setPadding(dp(6), dp(3), dp(6), dp(3))
            setOnClickListener { arm(false) }
        }
        val detector = GestureDetector(this, object : GestureDetector.SimpleOnGestureListener() {
            override fun onDown(event: MotionEvent) = true
            override fun onSingleTapConfirmed(event: MotionEvent): Boolean {
                if (settings.getBoolean(SINGLE_TAP, false)) button.performClick()
                return true
            }
            override fun onDoubleTapEvent(event: MotionEvent): Boolean {
                if (event.actionMasked == MotionEvent.ACTION_UP) arm(true)
                return true
            }
        })
        var swiping = false
        var x = 0f
        var y = 0f
        button.setOnTouchListener { _, event ->
            if (event.actionMasked == MotionEvent.ACTION_DOWN) {
                swiping = engine.state == GestureState.ARMED
                x = event.rawX
                y = event.rawY
            }
            if (swiping) {
                if (event.actionMasked == MotionEvent.ACTION_UP && engine.state == GestureState.ARMED) {
                    swipe(event.rawX - x, event.rawY - y)
                }
                true
            } else {
                detector.onTouchEvent(event)
                true
            }
        }
        if (runCatching { windows.addView(button, layout) }.isSuccess) {
            overlay = button
            overlayLayout = layout
            render(engine.state)
        }
    }

    private fun removeOverlay() {
        overlay?.let { runCatching { windows.removeView(it) } }
        overlay = null
        overlayLayout = null
    }

    private fun arm(doubleTap: Boolean, showTemporarily: Boolean = false) {
        if (engine.state != GestureState.IDLE || getSystemService(KeyguardManager::class.java).isKeyguardLocked) return
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, R.string.quick_overlay_required, Toast.LENGTH_SHORT).show()
            return
        }
        updateOverlay(showTemporarily)
        if (overlay == null) return
        if (doubleTap) engine.advance(GestureState.DOUBLE_TAP_DETECTED)
        engine.advance(GestureState.MEDIA_RESOLVING)
        worker.execute {
            val content = runCatching { resolver.resolve() }.getOrNull()
            val trusted = runCatching { storage.load() }.getOrDefault(emptyList())
            main.post {
                if (disposed || engine.state != GestureState.MEDIA_RESOLVING) return@post
                val permitted = if (trusted.size == 1) trusted else trusted.filter { peer ->
                    Direction.entries.any { settings.getString(it.mapping, null) == peer.id }
                }
                if (content == null || permitted.isEmpty()) {
                    feedback = if (content == null) R.string.quick_share_instead else R.string.quick_no_target
                    engine.advance(GestureState.FAILED)
                    return@post
                }
                media = content
                singleTrusted = trusted.size == 1
                armedTargets = permitted
                engine.advance(GestureState.ARMED)
                val duration = settings.getInt("arm_window", 3).coerceIn(2, 6)
                main.postDelayed(expiry, duration * 1000L)
            }
        }
    }

    private fun swipe(x: Float, y: Float) {
        val direction = Direction.fromDelta(x, y, dp(settings.getInt("distance", 54)).toFloat()) ?: return
        main.removeCallbacks(expiry)
        engine.advance(GestureState.SWIPE_DETECTED)
        val assigned = settings.getString(direction.mapping, null)
        val peer = if (singleTrusted) armedTargets.singleOrNull() else armedTargets.find { it.id == assigned }
        val content = media
        if (peer == null || content == null) {
            feedback = R.string.quick_no_target
            engine.advance(GestureState.FAILED)
            return
        }
        transfer(peer, content)
    }

    private fun transfer(peer: Peer, content: ResolvedMedia?, pending: Pending? = null) {
        engine.advance(GestureState.TARGET_SELECTED)
        engine.advance(GestureState.TRANSFERRING)
        val records = found
        val attempt = Attempt()
        active = attempt
        worker.execute {
            var delivered = false
            var opened = false
            try {
                val entry = pending ?: (content as? ResolvedMedia.File)?.let {
                    if (staging.restore() != null) throw WireFailure("STAGED_FILE_EXISTS")
                    staging.stage(it.uri, peer, attempt) { _, _ -> }
                }
                val id = entry?.id ?: newId()
                val offer: () -> Boolean = {
                    connect(peer, records, attempt).use { wire ->
                        val caps = wire.authenticate(peer)
                        if (entry != null) wire.sendFile(entry, attempt, caps) { _, _ -> }
                        else wire.sendUrl(id, (content as ResolvedMedia.Link).url)
                        caps.optBoolean("open_status")
                    }
                }
                val supportsStatus = try {
                    offer()
                } catch (failure: IOException) {
                    if (failure is WireFailure || failure is javax.net.ssl.SSLException) throw failure
                    attempt.check()
                    offer()
                }
                delivered = true
                main.post { if (!disposed) engine.advance(GestureState.DELIVERED) }
                entry?.let { runCatching { staging.clear(it) } }
                if (supportsStatus) opened = runCatching {
                    connect(peer, records, attempt).use { wire ->
                        wire.authenticate(peer)
                        wire.openingStatus(id) == "accepted"
                    }
                }.getOrDefault(false)
            } catch (_: Exception) {
                // A verified receipt is retained even if the status query failed.
            }
            main.post {
                if (disposed) return@post
                active = null
                when {
                    opened -> engine.advance(GestureState.OPENED)
                    delivered -> finish(GestureState.DELIVERED)
                    else -> {
                        feedback = R.string.quick_failed
                        engine.advance(if (attempt.cancelled) GestureState.CANCELLED else GestureState.FAILED)
                    }
                }
            }
        }
    }

    private fun restoreTransfer(trusted: List<Peer>) {
        worker.execute {
            val pending = runCatching { staging.restore() }.getOrNull()
            main.post {
                if (disposed || engine.state != GestureState.IDLE) return@post
                val peer = trusted.find { it.id == pending?.peer }
                if (pending != null && peer != null) transfer(peer, null, pending)
                else notificationResult(if (pending == null) R.string.quick_nothing_to_retry else R.string.quick_no_target)
            }
        }
    }

    private fun label(peer: Peer): String {
        val prefix = "Veyra ${peer.pin.take(12)}"
        return found.firstOrNull { it.name.startsWith("$prefix ") }?.name?.removePrefix("$prefix ")
            ?: prefix
    }

    private fun render(state: GestureState) {
        if (state in setOf(GestureState.OPENED, GestureState.FAILED, GestureState.CANCELLED)) {
            finish(state)
        }
        val button = overlay ?: return
        if (state == GestureState.IDLE && !settings.getBoolean(OVERLAY, false)) {
            removeOverlay()
            return
        }
        val title = when (state) {
            GestureState.ARMED -> {
                val target = if (singleTrusted) {
                    armedTargets.singleOrNull()?.let(::label).orEmpty()
                } else {
                    Direction.entries.mapNotNull { direction ->
                        val id = settings.getString(direction.mapping, null)
                        armedTargets.find { it.id == id }?.let { "${direction.arrow} ${label(it)}" }
                    }.joinToString(" · ")
                }.take(85)
                val instructions = getString(R.string.quick_armed, target)
                val source = media?.owner?.take(60)
                if (source == null) instructions else "$instructions\n$source"
            }
            GestureState.DOUBLE_TAP_DETECTED, GestureState.MEDIA_RESOLVING -> getString(R.string.quick_resolving)
            GestureState.TRANSFERRING -> getString(R.string.sending)
            GestureState.DELIVERED -> getString(R.string.quick_delivered)
            GestureState.OPENED -> getString(R.string.quick_opened)
            GestureState.FAILED -> getString(feedback)
            GestureState.CANCELLED -> getString(R.string.quick_expired)
            else -> getString(R.string.quick_arm)
        }
        button.contentDescription = title
        button.text = if (state == GestureState.IDLE) "↗" else title
        val layout = overlayLayout ?: return
        layout.width = dp(if (state == GestureState.IDLE) 52 else 235)
        layout.height = if (state == GestureState.IDLE) dp(52) else WindowManager.LayoutParams.WRAP_CONTENT
        button.background = GradientDrawable().apply {
            setColor(if (state == GestureState.ARMED) 0xff4d2b86.toInt() else 0xff281a3d.toInt())
            cornerRadius = dp(18).toFloat()
            setStroke(dp(1), 0xffbda3ff.toInt())
        }
        runCatching { windows.updateViewLayout(button, layout) }
        if (state == GestureState.ARMED) {
            button.performHapticFeedback(HapticFeedbackConstants.CONTEXT_CLICK)
            button.alpha = 0.72f
            button.animate().alpha(1f).setDuration(120).start()
        }
    }

    private fun finish(state: GestureState) {
        when (state) {
            GestureState.DELIVERED, GestureState.OPENED -> {
                overlay?.performHapticFeedback(HapticFeedbackConstants.CONFIRM)
                notificationResult(if (state == GestureState.OPENED) R.string.quick_opened else R.string.quick_delivered)
            }
            GestureState.FAILED -> notificationResult(feedback)
            else -> Unit
        }
        main.postDelayed({
            if (!disposed && engine.state == state) {
                media = null
                armedTargets = emptyList()
                engine.advance(GestureState.IDLE)
            }
        }, 1300)
    }

    private fun notificationResult(message: Int) {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val result = Notification.Builder(this, RESULT_CHANNEL).setSmallIcon(R.drawable.veyra_icon)
            .setContentTitle(getString(message)).setVisibility(Notification.VISIBILITY_PRIVATE)
            .setTimeoutAfter(6000).setAutoCancel(true).build()
        notifications.notify(NOTIFICATION + 1, result)
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()

    override fun onDestroy() {
        live = null
        disposed = true
        active?.cancel()
        main.removeCallbacksAndMessages(null)
        if (started) {
            runCatching { connectivity.unregisterNetworkCallback(networkChanged) }
            discovery.stop()
        }
        removeOverlay()
        worker.shutdownNow()
        monitoring.shutdownNow()
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    override fun onCreate() {
        super.onCreate()
        live = this
    }

    companion object {
        internal const val ENABLED = "quick_enabled"
        internal const val OVERLAY = "quick_overlay"
        internal const val SINGLE_TAP = "quick_single_tap"
        internal const val BOOT = "quick_boot"
        private const val STOP = "org.veyraapp.STOP_HANDOFF"
        private const val ARM = "org.veyraapp.ARM_HANDOFF"
        private const val RESUME = "org.veyraapp.RESUME_HANDOFF"
        private const val CHANNEL = "veyra-quick"
        private const val RESULT_CHANNEL = "veyra-results"
        private const val NOTIFICATION = 49735
        internal var live: HandoffService? = null
            private set

        internal fun requestArm(): Boolean {
            val service = live?.takeIf { it.started } ?: return false
            service.arm(false, showTemporarily = true)
            return true
        }
    }
}

class HandoffBootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val settings = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
        if (intent.action == Intent.ACTION_BOOT_COMPLETED &&
            settings.getBoolean(HandoffService.ENABLED, false) && settings.getBoolean(HandoffService.BOOT, false)
        ) {
            runCatching { context.startForegroundService(Intent(context, HandoffService::class.java)) }
        }
    }
}

class HandoffTile : TileService() {
    override fun onStartListening() {
        super.onStartListening()
        qsTile?.apply {
            state = if (HandoffService.live != null) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
            updateTile()
        }
    }

    override fun onClick() {
        super.onClick()
        unlockAndRun {
            if (!HandoffService.requestArm()) {
                val intent = Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                if (Build.VERSION.SDK_INT >= 34) {
                    startActivityAndCollapse(PendingIntent.getActivity(this, 7, intent, PendingIntent.FLAG_IMMUTABLE))
                } else {
                    collapseOnLegacyAndroid(intent)
                }
            }
        }
    }
    // The PendingIntent overload was introduced in API 34.
    @android.annotation.SuppressLint("StartActivityAndCollapseDeprecated")
    @Suppress("DEPRECATION")
    private fun collapseOnLegacyAndroid(intent: Intent) = startActivityAndCollapse(intent)

}
