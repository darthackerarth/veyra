package org.veyraapp

import java.io.IOException
import javax.net.ssl.SSLException
import kotlin.random.Random

internal class WireFailure(val code: String) : IOException(code)

// Runs on the transfer worker. Keep the same transfer ID across attempts.
internal fun <T> retryTransport(
    checkActive: () -> Unit,
    pause: (Long) -> Unit = { Thread.sleep(it) },
    send: () -> T
): T {
    var delay = 150L
    while (true) {
        checkActive()
        try {
            return send()
        } catch (failure: IOException) {
            if (failure is WireFailure || failure is SSLException || delay > 600L) throw failure
            checkActive()
            pause(Random.nextLong(delay, delay * 2))
            delay *= 2
        }
    }
}
