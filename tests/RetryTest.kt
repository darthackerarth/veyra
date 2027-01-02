package org.veyraapp

import java.io.IOException
import javax.net.ssl.SSLException

fun main() {
    val waits = mutableListOf<Long>()
    var calls = 0
    val result = retryTransport({}, { waits.add(it) }) {
        if (++calls < 4) throw IOException()
        "ok"
    }
    check(result == "ok" && waits.size == 3)
    waits.forEachIndexed { i, ms -> check(ms in (150L shl i) until (300L shl i)) }
    for (failure in listOf(SSLException("TLS"), WireFailure("AUTH_DENIED"), IOException())) {
        calls = 0
        val thrown = runCatching {
            retryTransport({}, {}) { calls++; throw failure }
        }.exceptionOrNull()
        check(thrown === failure && calls == if (failure.javaClass == IOException::class.java) 4 else 1)
    }
    var cancelled = false
    calls = 0
    val stopped = runCatching {
        retryTransport({ if (cancelled) throw WireFailure("CANCELLED_LOCAL") }, { cancelled = true }) {
            calls++
            throw IOException()
        }
    }.exceptionOrNull()
    check(stopped is WireFailure && calls == 1)
}
