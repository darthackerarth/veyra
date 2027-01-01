package org.veyraapp

import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.Closeable
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.io.RandomAccessFile
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager
import org.json.JSONObject

internal const val DEFAULT_PORT = 49735
internal const val CHUNK_MAX = 262_144
internal const val LOCAL_FILE_MAX = 1_073_741_824L
private const val FRAME_MAX = 16_384

internal fun hex(bytes: ByteArray): String = buildString(bytes.size * 2) {
    val digits = "0123456789abcdef"
    for (byte in bytes) {
        val value = byte.toInt() and 255
        append(digits[value shr 4])
        append(digits[value and 15])
    }
}
internal fun obj(vararg values: Pair<String, Any>): JSONObject =
    JSONObject().apply { values.forEach { (key, value) -> put(key, value) } }

internal data class Endpoint(val host: String, val port: Int) {
    override fun toString(): String = if (':' in host) "[$host]:$port" else "$host:$port"

    companion object {
        fun parse(raw: String): Endpoint {
            val value = raw.trim()
            val ipv6 = value.startsWith("[")
            val host = if (ipv6) value.substringAfter('[').substringBefore(']') else value.substringBefore(':')
            val portText = if (ipv6) value.substringAfter(']', "") else value.removePrefix(host)
            require(portText.isEmpty() || (portText.startsWith(":") && portText.length > 1))
            val port = if (portText.isEmpty()) DEFAULT_PORT else portText.drop(1).toInt()
            require(port in 1..65535)
            if (ipv6) {
                require(']' in value && ':' in host && host.matches(Regex("[0-9a-fA-F:.]+(%[a-zA-Z0-9_.-]+)?")))
            } else {
                val octets = host.split('.')
                require(octets.size == 4 && octets.all { it.matches(Regex("[0-9]{1,3}")) && it.toInt() in 0..255 })
            }
            return Endpoint(host, port)
        }
    }
}

internal data class Peer(val id: String, val token: String, val pin: String, val address: Endpoint)
internal class WireFailure(val code: String) : IOException(code)

internal class Attempt {
    @Volatile var cancelled = false
        private set
    private var socket: Socket? = null

    @Synchronized fun track(value: Socket) {
        if (cancelled) {
            value.close()
            throw WireFailure("CANCELLED_LOCAL")
        }
        socket = value
    }

    @Synchronized fun cancel() {
        cancelled = true
        runCatching { socket?.close() }
    }

    fun check() {
        if (cancelled) throw WireFailure("CANCELLED_LOCAL")
    }
}

internal class Wire(private val socket: SSLSocket) : Closeable {
    private val input = DataInputStream(BufferedInputStream(socket.inputStream))
    private val output = DataOutputStream(BufferedOutputStream(socket.outputStream))

    private fun write(message: JSONObject) {
        val data = message.toString().toByteArray(Charsets.UTF_8)
        require(data.size in 1..FRAME_MAX)
        output.writeInt(data.size)
        output.write(data)
    }

    private fun reply(): JSONObject {
        val size = input.readInt()
        if (size !in 1..FRAME_MAX) throw WireFailure("BAD_RESPONSE")
        val result = JSONObject(String(ByteArray(size).also { input.readFully(it) }, Charsets.UTF_8))
        if (result.getString("type") == "ERROR") {
            throw WireFailure(result.optString("code", "BAD_RESPONSE").take(60))
        }
        return result
    }

    fun send(type: String, vararg fields: Pair<String, Any>): JSONObject {
        write(obj("type" to type, *fields))
        output.flush()
        return reply()
    }

    fun authenticate(peer: Peer): JSONObject =
        send("AUTH_RESPONSE", "device" to peer.id, "token" to peer.token).expect("CAPABILITIES")

    fun openingStatus(id: String): String =
        send("OPEN_STATUS", "id" to id).expect("OPEN_RESULT").getString("status")

    fun sendUrl(id: String, url: String) {
        send("MEDIA_OFFER", "id" to id, "media" to obj("kind" to "url", "url" to url))
            .expect("TRANSFER_COMPLETE")
    }

    fun sendFile(pending: Pending, attempt: Attempt, caps: JSONObject, progress: (Long, Long) -> Unit) {
        val maxChunk = caps.getInt("chunk_max")
        if (maxChunk !in 1..CHUNK_MAX) throw WireFailure("BAD_RESPONSE")
        if (pending.size > caps.getLong("file_max")) throw WireFailure("BAD_FILE")
        val offer = send("MEDIA_OFFER", "id" to pending.id, "media" to obj(
            "kind" to "file", "name" to pending.name, "size" to pending.size, "sha256" to pending.digest
        ))
        if (offer.getString("type") == "TRANSFER_COMPLETE") return
        var cursor = offer.expect("MEDIA_ACCEPT").getLong("offset")
        if (cursor !in 0..pending.size) throw WireFailure("BAD_RESPONSE")
        val bytes = ByteArray(maxChunk)
        RandomAccessFile(pending.file, "r").use { file ->
            file.seek(cursor)
            progress(cursor, pending.size)
            while (cursor < pending.size) {
                attempt.check()
                val length = minOf(maxChunk.toLong(), pending.size - cursor).toInt()
                file.readFully(bytes, 0, length)
                write(obj("type" to "FILE_CHUNK", "offset" to cursor, "length" to length))
                output.write(bytes, 0, length)
                output.flush()
                cursor += length
                if (reply().expect("TRANSFER_PROGRESS").getLong("offset") != cursor) {
                    throw WireFailure("BAD_RESPONSE")
                }
                progress(cursor, pending.size)
            }
        }
        send("TRANSFER_COMPLETE").expect("TRANSFER_COMPLETE")
    }

    override fun close() = socket.close()

    companion object {
        private val contexts = LinkedHashMap<String, SSLContext>(16, .75f, true)

        @Synchronized private fun contextFor(pin: String): SSLContext {
            contexts[pin]?.let { return it }
            require(pin.matches(Regex("[a-f0-9]{64}")))
            val expected = pin.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
            val trust = object : X509TrustManager {
                override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
                override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) =
                    throw CertificateException("Client authentication disabled")
                override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
                    if (chain.size != 1) throw CertificateException("Unexpected certificate chain")
                    val certificate = chain[0]
                    certificate.checkValidity()
                    val actual = MessageDigest.getInstance("SHA-256").digest(certificate.encoded)
                    if (!MessageDigest.isEqual(expected, actual)) throw CertificateException("Veyra identity mismatch")
                }
            }
            val context = SSLContext.getInstance("TLSv1.3")
            context.init(null, arrayOf(trust), null)
            context.clientSessionContext.sessionTimeout = 300
            if (contexts.size >= 16) contexts.remove(contexts.keys.first())
            contexts[pin] = context
            return context
        }

        fun connect(address: Endpoint, pin: String, attempt: Attempt, connectTimeout: Int = 6000): Wire {
            val context = contextFor(pin)
            val raw = Socket()
            try {
                attempt.track(raw)
                raw.connect(InetSocketAddress(InetAddress.getByName(address.host), address.port), connectTimeout)
                val tls = context.socketFactory.createSocket(raw, address.host, address.port, true) as SSLSocket
                tls.enabledProtocols = arrayOf("TLSv1.3")
                tls.soTimeout = if (connectTimeout < 6000) 2500 else 15_000
                tls.tcpNoDelay = true
                tls.startHandshake()
                return Wire(tls).also { wire ->
                    if (wire.send("HELLO", "version" to 1).expect("HELLO").getInt("version") != 1) {
                        throw WireFailure("VERSION_OR_HELLO")
                    }
                    tls.soTimeout = 15_000
                }
            } catch (failure: Exception) {
                runCatching { raw.close() }
                throw failure
            }
        }
    }
}

internal fun JSONObject.expect(type: String): JSONObject {
    if (getString("type") != type) throw WireFailure("BAD_RESPONSE")
    return this
}
