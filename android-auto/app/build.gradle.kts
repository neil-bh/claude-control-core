import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Build-time settings: -P<name>=... on the command line, or a line in gradle.properties / ~/.gradle/gradle.properties.
//   appId    the Android application id (default app.claudecontrol; also read from env CC_APP_ID; a debug build adds ".debug")
//   feedUrl  where this app looks for newer builds (also env CC_FEED_URL): a latest.json URL, or a base URL holding <id>/latest.json. Default: none, so the check is off
//   boardHost  the host name in your board's links (also env CC_BOARD_HOST): https links to it under /s/ and /files/ open in the app
//   keystoreProperties (or env CC_KEYSTORE_PROPERTIES): path to a properties file with storeFile, storePassword,
//            keyAlias, keyPassword, used to sign release builds. Never committed. Without it, release is unsigned
//            and debug uses the default debug key.
val ccAppId: String = (findProperty("appId") as String?) ?: System.getenv("CC_APP_ID") ?: "app.claudecontrol"
val ccFeedUrl: String = (findProperty("feedUrl") as String?) ?: System.getenv("CC_FEED_URL") ?: ""
val ccBoardHost: String = ((findProperty("boardHost") as String?) ?: System.getenv("CC_BOARD_HOST"))?.trim()?.lowercase()?.takeIf { it.isNotEmpty() } ?: "cc.example.com"
val ccKeystoreProps: Properties? = ((findProperty("keystoreProperties") as String?) ?: System.getenv("CC_KEYSTORE_PROPERTIES"))
    ?.takeIf { it.isNotBlank() }?.let { path -> Properties().apply { file(path).inputStream().use { load(it) } } }

android {
    namespace = "app.claudecontrol"
    compileSdk = 36

    defaultConfig {
        applicationId = ccAppId
        buildConfigField("String", "FEED_URL", "\"$ccFeedUrl\"")
        buildConfigField("String", "BOARD_HOST", "\"$ccBoardHost\"")
        manifestPlaceholders["boardHost"] = ccBoardHost
        minSdk = 29
        targetSdk = 36
        versionCode = 54
        versionName = "1.15.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildFeatures { buildConfig = true }

    signingConfigs {
        if (ccKeystoreProps != null) create("cc") {
            storeFile = file(ccKeystoreProps.getProperty("storeFile"))
            storePassword = ccKeystoreProps.getProperty("storePassword")
            keyAlias = ccKeystoreProps.getProperty("keyAlias")
            keyPassword = ccKeystoreProps.getProperty("keyPassword")
        }
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            signingConfigs.findByName("cc")?.let { signingConfig = it } // same key as release when given: the phone updates in place
            // The published APK is this variant (same id + debug key so the phone updates in place): R8 it like release.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
        release {
            signingConfigs.findByName("cc")?.let { signingConfig = it }
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions {
        unitTests {
            isIncludeAndroidResources = true
            isReturnDefaultValues = false
        }
    }

    lint {
        abortOnError = true
        warningsAsErrors = false
        checkReleaseBuilds = false
    }
}

kotlin {
    jvmToolchain(21)
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation("androidx.car.app:app:1.7.0")
    implementation("androidx.car.app:app-projected:1.7.0")
    implementation("androidx.core:core-ktx:1.18.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.11.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.1")
    implementation("androidx.work:work-runtime-ktx:2.12.0")
    implementation("androidx.webkit:webkit:1.12.1") // ProxyController, for the built-in Tailscale
    implementation(files("libs/tailnet.aar")) // Tailscale itself: tools/build-tsnet makes it from tsnet/

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
    testImplementation("androidx.test:core:1.6.1")
    testImplementation("androidx.car.app:app-testing:1.7.0")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.1")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.11.0")
    testImplementation("org.json:json:20240303")
}
