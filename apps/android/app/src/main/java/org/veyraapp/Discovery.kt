package org.veyraapp

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.Looper

internal data class Found(val name: String, val address: Endpoint)

@Suppress("DEPRECATION")
internal class Discovery(
    context: Context,
    private val update: (List<Found>) -> Unit,
    private val failure: () -> Unit
) {
    private val manager = context.getSystemService(NsdManager::class.java)
    private val wifi = context.applicationContext.getSystemService(WifiManager::class.java)
    private var multicast: WifiManager.MulticastLock? = null
    private val main = Handler(Looper.getMainLooper())
    private data class Candidate(val info: NsdServiceInfo, var endpoints: List<Endpoint> = emptyList(), var attempted: Boolean = false)
    private val entries = linkedMapOf<String, Candidate>()
    private var resolving = false
    private var active: NsdManager.DiscoveryListener? = null

    fun start() {
        if (active != null) return
        multicast = runCatching {
            wifi.createMulticastLock("Veyra discovery").apply {
                setReferenceCounted(false)
                acquire()
            }
        }.getOrNull()
        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) = Unit
            override fun onDiscoveryStopped(serviceType: String) = Unit
            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                main.post {
                    if (active === this) {
                        active = null
                        releaseMulticast()
                        failure()
                    }
                }
            }
            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) = Unit
            override fun onServiceFound(service: NsdServiceInfo) {
                main.post {
                    if (active === this && service.serviceType.trimEnd('.') == "_veyra._tcp"
                        && entries.size < 32 && service.serviceName !in entries) {
                        entries[service.serviceName] = Candidate(service)
                        resolve()
                    }
                }
            }
            override fun onServiceLost(service: NsdServiceInfo) {
                main.post {
                    if (active === this) {
                        entries.remove(service.serviceName)
                        render()
                    }
                }
            }
        }
        active = listener
        try {
            manager.discoverServices("_veyra._tcp.", NsdManager.PROTOCOL_DNS_SD, listener)
        } catch (_: Exception) {
            active = null
            releaseMulticast()
            failure()
        }
    }

    fun stop() {
        active?.let { runCatching { manager.stopServiceDiscovery(it) } }
        active = null
        entries.clear()
        render()
        releaseMulticast()
    }

    private fun releaseMulticast() {
        multicast?.let { runCatching { if (it.isHeld) it.release() } }
        multicast = null
    }

    private fun render() = update(entries.flatMap { (name, entry) -> entry.endpoints.map { Found(name, it) } })

    private fun resolve() {
        if (resolving || active == null) return
        val candidate = entries.values.firstOrNull { !it.attempted } ?: return
        candidate.attempted = true
        resolving = true
        val listener = object : NsdManager.ResolveListener {
            override fun onResolveFailed(service: NsdServiceInfo, errorCode: Int) = finish(emptyList())
            override fun onServiceResolved(service: NsdServiceInfo) {
                val version = service.attributes["v"]?.toString(Charsets.UTF_8)
                if (service.port !in 1..65535 || version != "1") {
                    finish(emptyList())
                    return
                }
                val hosts = if (Build.VERSION.SDK_INT >= 34) service.hostAddresses else listOfNotNull(service.host)
                finish(hosts.take(4).mapNotNull { it.hostAddress?.let { host -> Endpoint(host, service.port) } })
            }
            private fun finish(endpoints: List<Endpoint>) {
                main.post {
                    resolving = false
                    if (entries[candidate.info.serviceName] === candidate) {
                        candidate.endpoints = endpoints
                        render()
                    }
                    resolve()
                }
            }
        }
        try {
            manager.resolveService(candidate.info, listener)
        } catch (_: Exception) {
            resolving = false
            failure()
        }
    }
}
