buildscript {
    configurations.getByName("classpath").resolutionStrategy.eachDependency {
        // Upgrade the affected build-tool libraries without adding them to the APK.
        val patched = when {
            requested.group == "io.netty" && requested.version?.startsWith("4.1.") == true -> "4.1.142.Final"
            requested.group == "org.bouncycastle" && requested.name in
                setOf("bcpkix-jdk18on", "bcprov-jdk18on", "bcutil-jdk18on") -> "1.84"
            else -> when ("${requested.group}:${requested.name}") {
                "com.google.guava:guava" -> "33.7.2-jre"
                "org.apache.commons:commons-compress" -> "1.28.0"
                "org.bitbucket.b_c:jose4j" -> "0.9.6"
                "org.jdom:jdom2" -> "2.0.6.1"
                else -> null
            }
        }
        if (patched != null) useVersion(patched)
    }
}

plugins {
    id("com.android.application") version "8.13.2" apply false
    id("org.jetbrains.kotlin.android") version "2.3.21" apply false
}
