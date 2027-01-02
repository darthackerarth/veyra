plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "org.veyraapp"
    compileSdk = 35
    buildToolsVersion = "35.0.0"
    defaultConfig {
        applicationId = "org.veyraapp"
        minSdk = 29
        targetSdk = 35
        versionCode = 3
        versionName = "0.3.0-alpha"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    jvmToolchain(17)
}

tasks.register("veyraDependencyInventory") {
    val report = layout.buildDirectory.file("reports/veyra-dependencies.tsv")
    val graphs = mapOf(
        "runtime" to listOf(configurations.getByName("debugRuntimeClasspath"),
            configurations.getByName("releaseRuntimeClasspath")),
        "build" to listOf(rootProject.buildscript.configurations.getByName("classpath"),
            buildscript.configurations.getByName("classpath"))
    )
    outputs.file(report)
    outputs.upToDateWhen { false }
    doLast {
        val rows = graphs.flatMap { (scope, inputs) ->
            inputs.flatMap { configuration ->
                configuration.incoming.resolutionResult.allComponents.mapNotNull { component ->
                    val id = component.id as? org.gradle.api.artifacts.component.ModuleComponentIdentifier
                    id?.let { "$scope\t${it.group}\t${it.module}\t${it.version}" }
                }
            }
        }.distinct().sorted()
        val output = report.get().asFile
        output.parentFile.mkdirs()
        output.writeText(rows.joinToString("\n", postfix = "\n"))
    }
}
