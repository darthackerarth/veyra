package org.veyraapp

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.security.KeyStore
import java.security.MessageDigest
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONArray
import org.json.JSONObject

internal fun newId(): String = UUID.randomUUID().toString().replace("-", "")

internal class Peers(context: Context) {
    private val prefs = context.getSharedPreferences("trust", Context.MODE_PRIVATE)
    private val alias = "org.veyraapp.peer-store.v1"

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        return store.getKey(alias, null) as? SecretKey
            ?: KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setKeySize(256)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .build())
                generateKey()
            }
    }

    fun load(): List<Peer> {
        val encrypted = prefs.getString("peers", null) ?: return emptyList()
        val decoded = Base64.decode(encrypted, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, decoded, 0, 12))
        val rows = JSONArray(String(cipher.doFinal(decoded, 12, decoded.size - 12), Charsets.UTF_8))
        return List(rows.length()) { index ->
            val peer = rows.getJSONObject(index)
            Peer(peer.getString("id"), peer.getString("token"), peer.getString("pin"),
                Endpoint.parse(peer.getString("address")))
        }
    }

    fun save(peers: List<Peer>) {
        val rows = JSONArray()
        peers.forEach {
            rows.put(obj("id" to it.id, "pin" to it.pin, "token" to it.token, "address" to it.address.toString()))
        }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val encrypted = cipher.iv + cipher.doFinal(rows.toString().toByteArray(Charsets.UTF_8))
        if (!prefs.edit().putString("peers", Base64.encodeToString(encrypted, Base64.NO_WRAP)).commit()) {
            throw IOException("Peer store write failed")
        }
    }
}

internal data class Pending(val id: String, val peer: String, val name: String, val size: Long, val digest: String, val file: File)

internal class Staging(private val context: Context, quick: Boolean = false) {
    private val prefs = context.getSharedPreferences(if (quick) "quick-transfer" else "transfer", Context.MODE_PRIVATE)
    private val directory = File(context.filesDir, if (quick) "quick-outbox" else "outbox").apply { mkdirs() }

    fun restore(): Pending? {
        val pending = prefs.getString("pending", null)?.let { encoded ->
            val data = JSONObject(encoded)
            val id = data.getString("id")
            require(id.matches(Regex("[a-f0-9]{32}")))
            val file = File(directory, id)
            Pending(id, data.getString("peer"), data.getString("name"), data.getLong("size"),
                data.getString("digest"), file).takeIf { file.isFile && file.length() == it.size }
        }
        // Ignore files from an interrupted staging operation and completed transfers.
        directory.listFiles()?.filter { it != pending?.file }?.forEach { it.delete() }
        return pending
    }

    fun stage(uri: Uri, peer: Peer, attempt: Attempt, progress: (Long, Long) -> Unit): Pending {
        val id = newId()
        val dest = File(directory, id)
        val resolver = context.contentResolver
        val rawName = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        } ?: "media.bin"
        val sanitized = rawName.replace(Regex("[^\\p{L}\\p{N} ._()-]"), "_")
            .trim(' ', '.')
        val extension = sanitized.substringAfterLast('.', "").takeIf { it.matches(Regex("[a-zA-Z0-9]{1,10}")) && '.' in sanitized }
        val stem = if (extension != null) sanitized.substringBeforeLast('.') else sanitized
        val name = stem.take(30).trimEnd(' ', '.').ifEmpty { "media" } + (extension?.let { ".$it" } ?: "")
        val hash = MessageDigest.getInstance("SHA-256")
        var size = 0L
        try {
            val source = resolver.openInputStream(uri) ?: throw IOException("File provider unavailable")
            source.use { input ->
                FileOutputStream(dest).use { output ->
                    val buffer = ByteArray(CHUNK_MAX)
                    while (true) {
                        attempt.check()
                        val count = input.read(buffer)
                        if (count < 0) break
                        size += count
                        if (size > LOCAL_FILE_MAX) throw WireFailure("BAD_FILE")
                        output.write(buffer, 0, count)
                        hash.update(buffer, 0, count)
                        progress(size, 0)
                    }
                    output.fd.sync()
                }
            }
            val entry = Pending(id, peer.id, name, size, hex(hash.digest()), dest)
            if (!prefs.edit().putString("pending", obj("id" to id, "peer" to peer.id, "size" to size,
                    "name" to name, "digest" to entry.digest).toString()).commit()) {
                throw IOException("Transfer state write failed")
            }
            return entry
        } catch (failure: Exception) {
            dest.delete()
            throw failure
        }
    }

    fun clear(pending: Pending) {
        if (!prefs.edit().remove("pending").commit()) throw IOException("Transfer state write failed")
        pending.file.delete()
    }
}
