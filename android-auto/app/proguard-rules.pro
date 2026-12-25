# R8 rules for the release build (minify + shrink resources). Everything the manifest, XML, WebView or the
# system reaches by NAME must keep its name; the rest may be renamed and shrunk.

# --- WebView bridges: JS calls these by name (ClaudeControlAndroid, CCBio). Keep the classes, and every
# @JavascriptInterface method un-renamed. The bridge classes live in BoardBridges.kt (the old BoardActivity$Bridge
# names no longer exist, so the keeps below name the real classes).
-keepattributes JavascriptInterface,*Annotation*,Signature,InnerClasses,EnclosingMethod
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
-keep class app.claudecontrol.phone.BoardBridge { *; }
-keep class app.claudecontrol.phone.BoardBioBridge { *; }

# --- Manifest components (also kept by AAPT2-generated rules; stated here so they survive if that changes).
-keep class app.claudecontrol.App
-keep class app.claudecontrol.phone.*Activity
-keep class app.claudecontrol.car.ClaudeCarAppService
-keep class app.claudecontrol.usage.UsageWidgetSmall
-keep class app.claudecontrol.usage.UsageWidgetMedium
-keep class app.claudecontrol.glance.Glance*
-keep class app.claudecontrol.update.InstallReceiver

# --- Car App Library: Screens/Session are created by the library through the service; the host validator and
# template classes ship their own consumer rules. Keep ours by name for stable logs and host calls.
-keep class * extends androidx.car.app.CarAppService { *; }
-keep class * extends androidx.car.app.Session { *; }
-keep class * extends androidx.car.app.Screen { *; }

# --- WorkManager: UsageWorker is instantiated reflectively (by class name stored in the work database).
-keep class * extends androidx.work.ListenableWorker {
    public <init>(android.content.Context, androidx.work.WorkerParameters);
}

# --- Keystore wrappers: key generation/ciphers go through JCA by string; nothing of ours is reflected, but keep the
# wrappers' names stable for stored data and logs.
-keep class app.claudecontrol.auth.SecretBox { *; }
-keep class app.claudecontrol.auth.AndroidBio { *; }

# --- OkHttp / Okio optional platforms (not on the classpath).
-dontwarn okhttp3.internal.platform.**
-dontwarn org.bouncycastle.**
-dontwarn org.conscrypt.**
-dontwarn org.openjsse.**

# Stack traces stay readable with mapping.txt.
-keepattributes SourceFile,LineNumberTable
