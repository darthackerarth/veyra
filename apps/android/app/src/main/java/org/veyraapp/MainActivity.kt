package org.veyraapp

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.GestureDetector
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.Spinner
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import java.io.EOFException
import java.net.SocketException
import java.net.SocketTimeoutException
import java.util.concurrent.Executors
import javax.net.ssl.SSLException
import org.json.JSONArray

class MainActivity : Activity() {
    private val bg = Color.rgb(11, 20, 32)
    private val surface = Color.rgb(22, 37, 54)
    private val accent = Color.rgb(81, 230, 247)
    private val textColor = Color.rgb(238, 247, 255)
    private lateinit var status: TextView
    private lateinit var discoveryStatus: TextView
    private lateinit var fileLabel: TextView
    private lateinit var gesture: TextView
    private lateinit var progress: ProgressBar
    private lateinit var address: EditText
    private lateinit var code: EditText
    private lateinit var url: EditText
    private lateinit var spinner: Spinner
    private lateinit var discovered: LinearLayout
    private lateinit var storage: Peers
    private lateinit var staging: Staging
    private lateinit var discovery: Discovery
    private lateinit var retry: Button
    private lateinit var discard: Button
    private lateinit var pause: Button
    private var pending: Pending? = null
    private var uri: Uri? = null
    private var peers = emptyList<Peer>()
    private var work: Attempt? = null
    private var storageAvailable = true
    private val jobs = Executors.newSingleThreadExecutor()
    private val preferences by lazy { getSharedPreferences("settings", MODE_PRIVATE) }
    private val actions = mutableListOf<Button>()
    private var armedUntil = 0L
    private var distance = 54
    private var lastProgress = 0L
    private lateinit var quickStatus: TextView
    @Volatile private var foundPeers = emptyList<Found>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        storage = Peers(this)
        staging = Staging(this)
        distance = preferences.getInt("distance", 54)
        build()
        try {
            peers = storage.load()
            pending = staging.restore()
        } catch (_: Exception) {
            storageAvailable = false
            status.setText(R.string.storage_failure)
        }
        refreshPeers()
        updateActions()
        discovery = Discovery(this, ::showDiscovery) { discoveryStatus.setText(R.string.discovery_error) }
        if (savedInstanceState == null && storageAvailable) receiveShare(intent)
    }

    override fun onResume() {
        super.onResume()
        updateQuickStatus()
    }

    override fun onStart() {
        super.onStart()
        discovery.start()
    }

    override fun onStop() {
        discovery.stop()
        super.onStop()
    }

    override fun onDestroy() {
        work?.cancel()
        jobs.shutdownNow()
        super.onDestroy()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receiveShare(intent)
    }

    private fun dp(n: Int): Int = (n * resources.displayMetrics.density).toInt()

    private fun build() {
        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(bg)
            setPadding(dp(20), dp(16), dp(20), dp(28))
        }
        val scroll = ScrollView(this).apply { addView(body); isFillViewport = true }
        scroll.setOnApplyWindowInsetsListener { view, insets ->
            @Suppress("DEPRECATION")
            view.setPadding(0, insets.systemWindowInsetTop, 0, insets.systemWindowInsetBottom)
            insets
        }
        setContentView(scroll)

        label(body, R.string.app_name, 35, accent).setTypeface(null, Typeface.BOLD)
        label(body, R.string.slogan, 15)
        status = label(body, R.string.ready, 15, accent).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
        progress = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100; progressTintList = ColorStateList.valueOf(accent)
        }
        body.addView(progress, LinearLayout.LayoutParams(-1, dp(12)))

        section(body, R.string.content).also { card ->
            url = field(card, R.string.link_hint, InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
            fileLabel = label(card, R.string.no_file, 14)
            row(card).also {
                action(it, R.string.choose_file) { chooseFile() }
                action(it, R.string.send) { selected()?.let(::send) ?: status.setText(R.string.select_peer) }
            }
            retry = action(card, R.string.retry, managesBusy = false) { resume() }
            discard = action(card, R.string.discard, managesBusy = false) { cancelPending() }
            pause = action(card, R.string.pause, managesBusy = false) {
                work?.cancel()
                pause.isEnabled = false
            }
        }

        section(body, R.string.devices).also { card ->
            spinner = Spinner(this)
            card.addView(spinner, LinearLayout.LayoutParams(-1, dp(48)))
            row(card).also {
                action(it, R.string.check_peer) { checkPeer() }
                action(it, R.string.forget_peer) { forgetPeer() }
            }
            discoveryStatus = label(card, R.string.discovery_empty, 13)
            discovered = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            card.addView(discovered)
            address = field(card, R.string.address_hint, InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI)
            code = field(card, R.string.code_hint, InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD)
            row(card).also {
                action(it, R.string.pair) { pair() }
                action(it, R.string.update_address) { updateAddress() }
            }
        }

        section(body, R.string.gestures).also { card ->
            gesture = label(card, R.string.gesture_hint, 15, accent).apply {
                gravity = android.view.Gravity.CENTER
                minHeight = dp(108)
                setBackgroundColor(bg)
            }
            installGestures()
            action(card, R.string.map_gesture) { mapGesture() }
            label(card, R.string.distance, 13)
            card.addView(SeekBar(this).apply {
                max = 100
                progress = distance - 30
                setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                    override fun onProgressChanged(bar: SeekBar, value: Int, user: Boolean) {
                        distance = value + 30
                        if (user) preferences.edit().putInt("distance", distance).apply()
                    }
                    override fun onStartTrackingTouch(bar: SeekBar) = Unit
                    override fun onStopTrackingTouch(bar: SeekBar) = Unit
                })
            })
        }

        section(body, R.string.quick_title).also { card ->
            quickStatus = label(card, R.string.quick_service_off, 14)
            toggle(card, R.string.quick_enable, HandoffService.ENABLED) { enabled ->
                if (enabled && Build.VERSION.SDK_INT >= 33 &&
                    checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                    requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 121)
                }
                if (enabled) startQuickService() else stopService(Intent(this, HandoffService::class.java))
                quickStatus.postDelayed(::updateQuickStatus, 450)
            }
            toggle(card, R.string.quick_show_overlay, HandoffService.OVERLAY) { startQuickService() }
            toggle(card, R.string.quick_alternative, HandoffService.SINGLE_TAP) {}
            toggle(card, R.string.quick_start_boot, HandoffService.BOOT) {}
            action(card, R.string.quick_overlay_settings) {
                startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:$packageName")))
            }
            action(card, R.string.quick_media_access) {
                startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
            }
            action(card, R.string.quick_arm_window) {
                val windows = (2..6).toList()
                AlertDialog.Builder(this).setTitle(R.string.quick_arm_window)
                    .setSingleChoiceItems(windows.map { getString(R.string.quick_seconds, it) }.toTypedArray(),
                        preferences.getInt("arm_window", 3) - 2) { dialog, choice ->
                        preferences.edit().putInt("arm_window", windows[choice]).apply()
                        dialog.dismiss()
                    }.show()
            }
        }

        section(body, R.string.activity_history).also { card ->
            action(card, R.string.view_history) {
                val history = JSONArray(preferences.getString("history", "[]"))
                val lines = List(history.length()) { index ->
                    val item = history.getJSONObject(index)
                    val format = java.text.DateFormat.getDateTimeInstance()
                    format.format(java.util.Date(item.getLong("time"))) + " · " +
                        getString(if (item.getString("kind") == "file") R.string.file else R.string.link)
                }
                AlertDialog.Builder(this).setTitle(R.string.activity_history)
                    .setMessage(lines.joinToString("\n").ifEmpty { getString(R.string.no_history) })
                    .setPositiveButton(android.R.string.ok, null).show()
            }
        }
    }

    private fun toggle(parent: LinearLayout, id: Int, key: String, changed: (Boolean) -> Unit) {
        parent.addView(Switch(this).apply {
            if (key == HandoffService.ENABLED) this.id = R.id.quick_service_switch
            setText(id)
            isChecked = preferences.getBoolean(key, false)
            setOnCheckedChangeListener { _, enabled ->
                preferences.edit().putBoolean(key, enabled).apply()
                changed(enabled)
            }
        })
    }

    private fun updateQuickStatus() {
        if (!::quickStatus.isInitialized) return
        val service = when {
            HandoffService.live != null -> getString(R.string.quick_notification)
            else -> getString(R.string.quick_service_off)
        }
        val notificationManager = getSystemService(android.app.NotificationManager::class.java)
        val allowed = notificationManager.isNotificationListenerAccessGranted(
            android.content.ComponentName(this, VeyraMediaListener::class.java))
        quickStatus.text = listOf(
            service,
            getString(if (Settings.canDrawOverlays(this)) R.string.quick_overlay_on else R.string.quick_overlay_required),
            getString(if (allowed) R.string.quick_media_on else R.string.quick_media_off)
        ).joinToString(" · ")
        startQuickService()
    }

    private fun startQuickService() {
        if (!preferences.getBoolean(HandoffService.ENABLED, false)) return
        runCatching { startForegroundService(Intent(this, HandoffService::class.java)) }
    }

    private fun section(parent: LinearLayout, title: Int): LinearLayout = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        setBackgroundColor(surface)
        setPadding(dp(12), dp(10), dp(12), dp(10))
        val layout = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14) }
        parent.addView(this, layout)
        label(this, title, 19).setTypeface(null, Typeface.BOLD)
    }

    private fun row(parent: LinearLayout) = LinearLayout(this).also { parent.addView(it) }

    private fun label(parent: LinearLayout, title: Int, size: Int, color: Int = textColor) =
        TextView(this).apply {
            setText(title)
            textSize = size.toFloat()
            setTextColor(color)
            setPadding(dp(2), dp(4), dp(2), dp(4))
            parent.addView(this)
        }

    private fun field(parent: LinearLayout, hintId: Int, type: Int) = EditText(this).apply {
        setHint(hintId)
        inputType = type
        setSingleLine()
        textSize = 15f
        parent.addView(this, LinearLayout.LayoutParams(-1, -2))
    }

    private fun action(parent: LinearLayout, id: Int, managesBusy: Boolean = true, callback: () -> Unit) =
        Button(this).apply {
            setText(id)
            isAllCaps = false
            val horizontal = parent.orientation == LinearLayout.HORIZONTAL
            parent.addView(this, LinearLayout.LayoutParams(if (horizontal) 0 else -1, -2, if (horizontal) 1f else 0f))
            setOnClickListener { callback() }
            if (managesBusy) actions.add(this)
        }

    private fun selected(): Peer? = peers.getOrNull(spinner.selectedItemPosition)

    private fun refreshPeers(preferred: String? = null) {
        val labels = peers.map(::peerLabel).ifEmpty { listOf(getString(R.string.no_peers)) }
        spinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_item, labels).apply {
            setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item)
        }
        val index = peers.indexOfFirst { it.id == preferred }
        if (index >= 0) spinner.setSelection(index)
    }

    private fun peerLabel(peer: Peer): String = "Veyra " + peer.pin.take(12) + " · " + peer.address

    private fun showDiscovery(found: List<Found>) {
        foundPeers = found
        discovered.removeAllViews()
        discoveryStatus.setText(if (found.isEmpty()) R.string.discovery_empty else R.string.discovery_found)
        found.take(12).forEach {
            Button(this).apply {
                text = it.name + " · " + it.address
                isAllCaps = false
                setOnClickListener { _ -> address.setText(it.address.toString()) }
                discovered.addView(this)
            }
        }
    }

    private fun chooseFile() {
        startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "*/*"
        }, 100)
    }

    @Deprecated("Using platform document picker callback")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == 100 && resultCode == RESULT_OK) {
            data?.data?.let(::selectFile)
        }
    }

    private fun receiveShare(intent: Intent) {
        if (intent.action != Intent.ACTION_SEND || work != null || !storageAvailable) return
        when (val media = SharedMediaResolver.resolve(intent)) {
            is ResolvedMedia.File -> selectFile(media.uri)
            is ResolvedMedia.Link -> {
                uri = null
                url.setText(media.url)
                updateActions()
            }
            null -> status.setText(R.string.bad_content)
        }
    }

    private fun selectFile(value: Uri) {
        if (value.scheme != "content" || work != null) return
        uri = value
        url.setText("")
        updateActions()
    }

    private fun pair() {
        val endpoint = parseAddress() ?: return
        val invite = code.text.toString().trim().split(':')
        if (invite.size != 3 || invite[0] != "veyra1" || !invite[1].matches(Regex("[0-9a-f]{64}"))
            || !invite[2].matches(Regex("[0-9a-f]{32}"))) {
            status.setText(R.string.bad_code)
            return
        }
        if (peers.any { it.pin == invite[1] }) {
            status.setText(R.string.already_paired)
            return
        }
        code.setText("")
        val prior = peers
        runJob(R.string.pairing) { attempt ->
            val peer = Wire.connect(endpoint, invite[1], attempt).use { wire ->
                val label = Build.MODEL.take(24).filterNot { it.isISOControl() }.ifBlank { "Android" }
                val result = wire.send("PAIR_REQUEST", "code" to invite[2], "label" to label).expect("PAIR_RESPONSE")
                val id = result.getString("device")
                val token = result.getString("token")
                require(id.matches(Regex("[a-f0-9]{32}")) && token.matches(Regex("[a-f0-9]{64}")))
                Peer(id, token, invite[1], endpoint)
            }
            storage.save(prior + peer)
            post {
                peers = prior + peer
                refreshPeers(peer.id)
                status.setText(R.string.paired)
            }
        }
    }

    private fun parseAddress(): Endpoint? = try {
        Endpoint.parse(address.text.toString())
    } catch (_: Exception) {
        status.setText(R.string.bad_address)
        null
    }

    private fun updateAddress() {
        val peer = selected() ?: return status.setText(R.string.select_peer)
        val endpoint = parseAddress() ?: return
        val replacement = peer.copy(address = endpoint)
        val next = peers.map { if (it.id == peer.id) replacement else it }
        runJob(R.string.checking) { attempt ->
            Wire.connect(endpoint, peer.pin, attempt).use { wire ->
                wire.authenticate(peer)
                wire.send("PING").expect("PONG")
            }
            storage.save(next)
            post {
                peers = next
                refreshPeers(peer.id)
                status.setText(R.string.connected)
            }
        }
    }

    private fun checkPeer() {
        val peer = selected() ?: return status.setText(R.string.select_peer)
        runJob(R.string.checking) { attempt ->
            connectPaired(peer, attempt).use {
                it.authenticate(peer)
                it.send("PING").expect("PONG")
            }
            post { status.setText(R.string.connected) }
        }
    }

    private fun forgetPeer() {
        val peer = selected() ?: return status.setText(R.string.select_peer)
        if (pending?.peer == peer.id) return status.setText(R.string.pending_first)
        AlertDialog.Builder(this).setMessage(R.string.forget_confirmation)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(android.R.string.ok) { _, _ ->
                val next = peers.filterNot { it.id == peer.id }
                runJob(R.string.checking) {
                    storage.save(next)
                    post {
                        peers = next
                        refreshPeers()
                        status.setText(R.string.forgotten)
                    }
                }
            }.show()
    }

    private fun send(peer: Peer) {
        if (work != null || !storageAvailable) return
        if (pending != null) return status.setText(R.string.pending_first)
        val link = url.text.toString().trim()
        val file = uri
        if (link.isNotEmpty()) {
            if (!link.matches(Regex("https?://[^\\s]+", RegexOption.IGNORE_CASE))
                || link.toByteArray().size > 4096) return status.setText(R.string.bad_content)
            val id = newId()
            runJob(R.string.sending) { attempt ->
                reconnect(attempt) {
                    connectPaired(peer, attempt).use {
                        it.authenticate(peer)
                        it.sendUrl(id, link)
                    }
                }
                post { complete("url") }
            }
        } else if (file != null) {
            runJob(R.string.preparing) { attempt ->
                val entry = staging.stage(file, peer, attempt, ::report)
                post {
                    pending = entry
                    status.setText(R.string.sending)
                    updateActions()
                }
                sendPending(peer, entry, attempt)
            }
        } else {
            status.setText(R.string.bad_content)
        }
    }

    private fun resume() {
        val entry = pending ?: return
        val peer = peers.find { it.id == entry.peer } ?: return status.setText(R.string.select_peer)
        runJob(R.string.sending) { attempt -> sendPending(peer, entry, attempt) }
    }

    private fun sendPending(peer: Peer, entry: Pending, attempt: Attempt) {
        reconnect(attempt) {
            connectPaired(peer, attempt).use {
                val capabilities = it.authenticate(peer)
                it.sendFile(entry, attempt, capabilities, ::report)
            }
        }
        staging.clear(entry)
        post {
            pending = null
            uri = null
            complete("file")
        }
    }

    private fun connectPaired(peer: Peer, attempt: Attempt): Wire {
        val prefix = "Veyra ${peer.pin.take(12)}"
        val discovered = foundPeers.firstOrNull { it.name == prefix || it.name.startsWith("$prefix ") }?.address
        if (discovered != null && discovered != peer.address) {
            try {
                return Wire.connect(discovered, peer.pin, attempt, 1200)
            } catch (_: java.io.IOException) {
                attempt.check()
            }
        }
        return Wire.connect(peer.address, peer.pin, attempt)
    }

    private fun reconnect(attempt: Attempt, block: () -> Unit) {
        try {
            block()
        } catch (failure: java.io.IOException) {
            if (failure !is SocketException && failure !is EOFException && failure !is SocketTimeoutException) throw failure
            attempt.check()
            Thread.sleep(500)
            attempt.check()
            block()
        }
    }

    private fun cancelPending() {
        val entry = pending ?: return
        val peer = peers.find { it.id == entry.peer }
        AlertDialog.Builder(this).setMessage(R.string.discard_confirmation)
            .setNegativeButton(android.R.string.cancel, null)
            .setNeutralButton(R.string.local_only) { _, _ -> clearPending(entry, null) }
            .setPositiveButton(android.R.string.ok) { _, _ ->
                if (peer != null) clearPending(entry, peer) else status.setText(R.string.select_peer)
            }.show()
    }

    private fun clearPending(entry: Pending, peer: Peer?) {
        runJob(R.string.checking) { attempt ->
            if (peer != null) {
                connectPaired(peer, attempt).use {
                    it.authenticate(peer)
                    it.send("CANCEL", "id" to entry.id).expect("CANCEL")
                }
            }
            staging.clear(entry)
            post {
                pending = null
                uri = null
                status.setText(R.string.discarded)
            }
        }
    }

    private fun runJob(message: Int, task: (Attempt) -> Unit) {
        if (work != null || !storageAvailable) return
        val attempt = Attempt()
        work = attempt
        status.setText(message)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        lastProgress = 0L
        progress.progress = 0
        updateActions()
        jobs.execute {
            try {
                task(attempt)
            } catch (failure: Exception) {
                post {
                    val messageId = when {
                        attempt.cancelled -> R.string.paused
                        failure is SSLException -> R.string.tls_failure
                        failure is WireFailure && failure.code == "PAIR_DENIED" -> R.string.pair_denied
                        failure is WireFailure && failure.code == "AUTH_DENIED" -> R.string.auth_denied
                        failure is WireFailure && failure.code == "BAD_FILE" -> R.string.file_limit
                        failure is WireFailure && failure.code == "INTEGRITY" -> R.string.integrity_failure
                        failure is WireFailure && failure.code == "STAGING_LIMIT" -> R.string.staging_limit
                        else -> R.string.network_failure
                    }
                    status.setText(messageId)
                    status.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                }
            } finally {
                post {
                    work = null
                    window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    updateActions()
                }
            }
        }
    }

    private fun post(block: () -> Unit) {
        runOnUiThread { if (!isDestroyed && !isFinishing) block() }
    }

    private fun report(done: Long, total: Long) {
        val now = android.os.SystemClock.elapsedRealtime()
        if (now - lastProgress < 100 && done != total) return
        lastProgress = now
        post {
            progress.isIndeterminate = total == 0L
            if (total > 0) progress.progress = (done * 100 / total).toInt()
        }
    }

    private fun complete(kind: String) {
        val saved = JSONArray(preferences.getString("history", "[]"))
        val history = JSONArray().put(obj("kind" to kind, "time" to System.currentTimeMillis()))
        repeat(minOf(49, saved.length())) { history.put(saved.getJSONObject(it)) }
        preferences.edit().putString("history", history.toString()).apply()
        progress.isIndeterminate = false
        progress.progress = 100
        status.setText(R.string.sent)
        status.performHapticFeedback(HapticFeedbackConstants.CONFIRM)
    }

    private fun updateActions() {
        val idle = work == null && storageAvailable
        actions.forEach { it.isEnabled = idle }
        retry.visibility = if (pending != null) View.VISIBLE else View.GONE
        discard.visibility = retry.visibility
        retry.isEnabled = idle
        discard.isEnabled = idle
        pause.visibility = if (work != null) View.VISIBLE else View.GONE
        pause.isEnabled = work?.cancelled == false
        fileLabel.setText(if (pending != null) R.string.file_pending else if (uri != null) R.string.file_selected else R.string.no_file)
        if (work == null) progress.isIndeterminate = false
    }

    private fun mapGesture() {
        val peer = selected() ?: return status.setText(R.string.select_peer)
        val names = arrayOf(R.string.right, R.string.left, R.string.up, R.string.down)
        AlertDialog.Builder(this).setTitle(R.string.map_gesture)
            .setItems(names.map(::getString).toTypedArray()) { _, index ->
                preferences.edit().putString("direction_" + index, peer.id).apply()
                Toast.makeText(this, R.string.mapped, Toast.LENGTH_SHORT).show()
            }.show()
    }

    private fun installGestures() {
        val detector = GestureDetector(this, object : GestureDetector.SimpleOnGestureListener() {
            override fun onDown(event: MotionEvent): Boolean = true
            override fun onDoubleTap(event: MotionEvent): Boolean {
                val now = android.os.SystemClock.elapsedRealtime()
                val duration = preferences.getInt("arm_window", 3).coerceIn(2, 6) * 1000L
                armedUntil = now + duration
                gesture.setText(R.string.armed)
                gesture.performHapticFeedback(HapticFeedbackConstants.CONTEXT_CLICK)
                gesture.postDelayed({
                    if (android.os.SystemClock.elapsedRealtime() >= armedUntil) gesture.setText(R.string.gesture_hint)
                }, duration + 50)
                return true
            }
            override fun onFling(first: MotionEvent?, last: MotionEvent, vx: Float, vy: Float): Boolean {
                if (first == null || android.os.SystemClock.elapsedRealtime() > armedUntil) return false
                val direction = Direction.fromDelta(last.x - first.x, last.y - first.y, dp(distance).toFloat())
                    ?: return false
                armedUntil = 0
                gesture.setText(R.string.gesture_hint)
                val id = preferences.getString(direction.mapping, null)
                val destination = peers.singleOrNull() ?: peers.find { it.id == id }
                if (destination != null) send(destination) else status.setText(R.string.unmapped)
                return true
            }
        })
        gesture.setOnTouchListener { view, event ->
            if (event.actionMasked == MotionEvent.ACTION_DOWN) view.parent.requestDisallowInterceptTouchEvent(true)
            if (event.actionMasked == MotionEvent.ACTION_UP || event.actionMasked == MotionEvent.ACTION_CANCEL) {
                view.parent.requestDisallowInterceptTouchEvent(false)
                if (event.actionMasked == MotionEvent.ACTION_UP) view.performClick()
            }
            detector.onTouchEvent(event)
        }
    }
}
