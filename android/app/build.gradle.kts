import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// -PpublicBuild=true: the ready-made APK attached to each GitHub release. No server, no token and no
// android/custom inside; signed with the key in android/signing (made by android/build.* -Public), so
// every version installs over the last one.
val publicBuild = project.findProperty("publicBuild")?.toString() == "true"

android {
    namespace = "com.wechatbot.app"
    compileSdk = 35
    buildToolsVersion = "35.0.0"

    defaultConfig {
        // -PappId=... (APP_ID in .env) lets two builds, or your own fork, install side by side.
        applicationId = (project.findProperty("appId") as String?)?.ifBlank { null } ?: "com.wechatbot.app"
        minSdk = 26
        targetSdk = 35
        // The project's version comes from brain/VERSION (android/build.* pass it as -PappVersion).
        // versionCode must only go up: 1.2.3 -> 10203.
        val appVersion = (project.findProperty("appVersion") as String?)?.trim()?.ifBlank { null } ?: "0.0.0"
        val (major, minor, patch) = (appVersion.split(".").map { it.toIntOrNull() ?: 0 } + listOf(0, 0, 0)).take(3)
        versionCode = maxOf(1, major * 10000 + minor * 100 + patch)
        versionName = appVersion
        // Baked in at build time (android/build.ps1 passes them) so the app connects on first launch.
        // The token ends up inside the APK: keep the APK to yourself.
        fun quoted(name: String) = "\"" + (project.findProperty(name)?.toString() ?: "")
            .replace("\\", "\\\\").replace("\"", "\\\"") + "\""
        buildConfigField("String", "SERVER_URL", quoted("appServer"))
        buildConfigField("String", "APP_TOKEN", quoted("appToken"))
        // Plain-HTTP servers only for local emulator tests (-PallowCleartext=true); never in the real app.
        val cleartext = (project.findProperty("allowCleartext") ?: "false").toString()
        manifestPlaceholders["cleartext"] = cleartext
        buildConfigField("boolean", "ALLOW_CLEARTEXT", (cleartext == "true").toString())
    }

    // Your own name / icon without touching the repository: put files in android/custom/res
    // (e.g. values/strings.xml with app_name and bot_name, drawable-nodpi/ic_launcher_avatar.png).
    // They override src/main/res in release builds; android/custom is git-ignored.
    if (!publicBuild) sourceSets.getByName("release").res.srcDir("../custom/res")

    signingConfigs {
        if (publicBuild) create("public") {
            val p = Properties()
            rootProject.file("signing/release.properties").inputStream().use { p.load(it) }
            storeFile = rootProject.file("signing/" + p.getProperty("storeFile"))
            storePassword = p.getProperty("password")
            keyAlias = p.getProperty("alias")
            keyPassword = p.getProperty("password")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // Personal app: the release build is signed with the debug key so it installs directly.
            signingConfig = signingConfigs.getByName(if (publicBuild) "public" else "debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
}
