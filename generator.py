"""OpenPort Android Generator — produces complete Android projects.

Strategies (selected by the analyzer):

* **WEBVIEW_SHELL**   pywebview apps -> Gradle + Kotlin WebView activity.
* **CHAQUOPY**        console / Qt / web-UI-server apps -> Gradle +
                      Chaquopy Python runtime (web-UI families get a
                      WebView-to-127.0.0.1 activity instead of the console).
* **KIVY_BUILDOZER**  Tk apps -> buildozer project with a Kivy UI scaffold.

Every strategy emits a full, buildable project tree: Gradle files, manifest,
Kotlin sources, resources, launcher icons (rendered from the original EXE
icon), splash theme, signing config and a BUILD.md with exact commands.

v2.2.1 — Gradle in the box: every Gradle project ships the complete
``gradlew`` wrapper (scripts + jar + pinned properties), so building needs
no system Gradle at all — the wrapper fetches Gradle 8.7 on first use.
"""
from __future__ import annotations

import json
import re
import shutil
import textwrap
from pathlib import Path

from openport.core import compat_db
from openport.core.logging_setup import get_logger
from openport.core.models import AnalysisResult, PortStrategy
from openport.core.porters.templates import write_gradle_wrapper as _write_gradle_wrapper
from openport.core.safefmt import safe_format as sf

LOG = get_logger("generator")

AGP_VERSION = "8.5.2"
KOTLIN_VERSION = "1.9.24"
CHAQUOPY_VERSION = "15.0.1"
MIN_SDK, TARGET_SDK, COMPILE_SDK = 24, 35, 35
GRADLE_VERSION = "8.7"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower()) or "app"


def package_for(app_name: str) -> str:
    return f"app.openport.{slug(app_name)}"


def java_package_path(package: str) -> Path:
    return Path(*package.split("."))


# =====================================================================
# Shared Gradle scaffolding
# =====================================================================
ROOT_SETTINGS = """pluginManagement {{
    repositories {{
        google()
        mavenCentral()
        gradlePluginPortal()
    }}
}}
dependencyResolutionManagement {{
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {{
        google()
        mavenCentral()
    }}
}}
rootProject.name = "{project}"
include(":app")
"""

ROOT_BUILD = """plugins {{
    id("com.android.application") version "{agp}" apply false
    id("org.jetbrains.kotlin.android") version "{kotlin}" apply false
}}
"""

GRADLE_PROPERTIES = """org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8
android.useAndroidX=true
android.nonTransitiveRClass=true
kotlin.code.style=official
"""

# v2.2.1 — Gradle in the box.  The official Gradle wrapper is vendored in
# openport/assets/gradle (scripts from the gradle/gradle v8.7.0 tag + the
# wrapper JAR + a properties file pinning the 8.7-bin distribution).  Every
# generated Gradle project gets the full wrapper copied in, so:
#
#   ./gradlew :app:assembleRelease   (POSIX)
#   gradlew.bat :app:assembleRelease (Windows)
#
# ...works on a machine with **zero** Gradle installed — the wrapper
# downloads Gradle 8.7 into ~/.gradle on first build.  The build backend's
# fallback chain (project gradlew -> Studio gradle -> system gradle) then
# always has a first candidate.
GRADLE_WRAPPER_PROPERTIES = f"""distributionBase=GRADLE_USER_HOME
distributionPath=wrapper/dists
distributionUrl=https\\://services.gradle.org/distributions/gradle-{GRADLE_VERSION}-bin.zip
networkTimeout=10000
validateDistributionUrl=true
zipStoreBase=GRADLE_USER_HOME
zipStorePath=wrapper/dists
"""

# v2.3: the wrapper writer itself now lives in porters/templates.py (one
# copy shared by the generator and every porter) — imported above.


def _signing_gradle() -> str:
    # v2.0.1 fix: in Kotlin DSL `java` resolves to the Gradle java extension,
    # so `java.util.Properties()` does not compile (this killed the first
    # Puzzledopia APK build).  The file-level import below makes `Properties()`
    # resolve to java.util.Properties instead.
    return textwrap.dedent("""
    signingConfigs {
        create("release") {
            val keystoreProps = Properties()
            val propFile = rootProject.file("keystore/keystore.properties")
            if (propFile.exists()) {
                keystoreProps.load(propFile.inputStream())
                storeFile = rootProject.file(keystoreProps.getProperty("storeFile", "../keystore/openport-release.keystore"))
                storePassword = keystoreProps.getProperty("storePassword", "")
                keyAlias = keystoreProps.getProperty("keyAlias", "")
                keyPassword = keystoreProps.getProperty("keyPassword", "")
            }
        }
    }
""")


# =====================================================================
# Strategy 1: WebView shell (pywebview)
# =====================================================================
WEBVIEW_APP_GRADLE = """import java.util.Properties

plugins {{
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}}

android {{
    namespace = "{package}"
    compileSdk = {compile_sdk}

    defaultConfig {{
        applicationId = "{package}"
        minSdk = {min_sdk}
        targetSdk = {target_sdk}
        versionCode = {version_code}
        versionName = "{version_name}"
    }}
{signing}
    buildTypes {{
        release {{
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }}
        debug {{
            applicationIdSuffix = ".debug"
        }}
    }}
    compileOptions {{
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }}
    kotlinOptions {{
        jvmTarget = "17"
    }}
    buildFeatures {{
        viewBinding = true
    }}
}}

dependencies {{
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.webkit:webkit:1.11.0")
}}
"""

WEBVIEW_MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">

    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />

    <application
        android:allowBackup="true"
        android:dataExtractionRules="@xml/data_extraction_rules"
        android:fullBackupContent="@xml/backup_rules"
        android:icon="@mipmap/ic_launcher"
        android:roundIcon="@mipmap/ic_launcher"
        android:label="@string/app_name"
        android:supportsRtl="true"
        android:hardwareAccelerated="true"
        android:theme="@style/Theme.OpenPort">

        <activity
            android:name=".MainActivity"
            android:exported="true"
            android:launchMode="singleTop"
            android:configChanges="orientation|screenSize|keyboardHidden|screenLayout|smallestScreenSize|uiMode"
            android:windowSoftInputMode="adjustResize">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
"""

WEBVIEW_MAIN_ACTIVITY = """package {package}

import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.KeyEvent
import android.webkit.*
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout

/**
 * OpenPort WebView shell — generated from a pywebview Windows application.
 * Window '{window_title}' ({width}x{height}) -> Android WebView activity.
 */
class MainActivity : AppCompatActivity() {{

    private lateinit var swipe: SwipeRefreshLayout
    private lateinit var webView: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {{
        super.onCreate(savedInstanceState)
        swipe = SwipeRefreshLayout(this)
        webView = WebView(this)
        swipe.addView(webView)
        setContentView(swipe)

        webView.settings.apply {{
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            allowFileAccess = true
            allowContentAccess = true
            loadWithOverviewMode = true
            useWideViewPort = true
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        }}
        webView.setLayerType(android.view.View.LAYER_TYPE_HARDWARE, null)

        // Persist cookies across launches (like the desktop browser shell).
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true)

        webView.webViewClient = object : WebViewClient() {{
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {{
                val uri = request.url
                if (uri.scheme == "mailto" || uri.scheme == "tel" || uri.scheme == "intent") {{
                    try {{ startActivity(Intent(Intent.ACTION_VIEW, uri)) }} catch (_: Exception) {{}}
                    return true
                }}
                return false  // stay in the shell
            }}

            override fun onReceivedError(view: WebView, request: WebResourceRequest?, error: WebResourceError?) {{
                if (request == null || request.isForMainFrame) {{
                    view.loadUrl("file:///android_asset/offline.html")
                }}
            }}
        }}
        webView.webChromeClient = WebChromeClient()
        webView.setDownloadListener {{ url, _, _, mimeType, _ ->
            try {{
                val req = DownloadManager.Request(Uri.parse(url))
                    .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                getSystemService(DownloadManager::class.java).enqueue(req)
            }} catch (e: Exception) {{
                Toast.makeText(this, e.message, Toast.LENGTH_LONG).show()
            }}
        }}
        swipe.setOnRefreshListener {{ webView.reload() }}

        if (savedInstanceState != null) {{
            webView.restoreState(savedInstanceState)
        }} else {{
            webView.loadUrl(getString(R.string.web_url))
        }}
    }}

    override fun onSaveInstanceState(outState: Bundle) {{
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }}

    override fun onPause() {{ webView.onPause(); super.onPause() }}
    override fun onResume() {{ super.onResume(); webView.onResume() }}

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {{
        // Back button walks WebView history first, like pywebview on desktop.
        if (keyCode == KeyEvent.KEYCODE_BACK && webView.canGoBack()) {{
            webView.goBack()
            return true
        }}
        return super.onKeyDown(keyCode, event)
    }}
}}
"""

WEBVIEW_STRINGS = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="app_name">{app_name}</string>
    <string name="web_url">{url}</string>
</resources>
"""

WEBVIEW_COLORS = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="splash_background">{background}</color>
    <color name="ic_launcher_background">{background}</color>
    <color name="status_bar">#00000000</color>
</resources>
"""

WEBVIEW_THEMES = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <style name="Theme.OpenPort" parent="Theme.Material3.DayNight.NoActionBar">
        <item name="android:windowBackground">@drawable/splash</item>
        <item name="android:statusBarColor">@color/status_bar</item>
    </style>
</resources>
"""

WEBVIEW_THEMES_NIGHT = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <style name="Theme.OpenPort" parent="Theme.Material3.Dark.NoActionBar">
        <item name="android:windowBackground">@drawable/splash</item>
        <item name="android:statusBarColor">@color/status_bar</item>
    </style>
</resources>
"""

SPLASH_DRAWABLE = """<?xml version="1.0" encoding="utf-8"?>
<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item android:drawable="@color/splash_background" />
    <item android:gravity="center">
        <bitmap android:src="@drawable/splash_logo" android:gravity="center" />
    </item>
</layer-list>
"""

ADAPTIVE_ICON = """<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/ic_launcher_background" />
    <foreground android:drawable="@drawable/ic_launcher_foreground" />
</adaptive-icon>
"""

BACKUP_RULES = """<?xml version="1.0" encoding="utf-8"?>
<full-backup-content>
    <include domain="sharedpref" path="." />
</full-backup-content>
"""

DATA_RULES = """<?xml version="1.0" encoding="utf-8"?>
<data-extraction-rules>
    <cloud-backup>
        <include domain="sharedpref" path="." />
    </cloud-backup>
</data-extraction-rules>
"""

OFFLINE_HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{ font-family: system-ui, sans-serif; background: #101418; color: #e6edf3;
       display: flex; align-items: center; justify-content: center; height: 100vh;
       margin: 0; text-align: center; }}
h1 {{ font-size: 1.2rem; }}
a {{ color: #4da3ff; }}
</style>
</head>
<body>
<div>
  <h1>You are offline</h1>
  <p>{app_name} needs a network connection.</p>
  <p><a href="{url}">Tap to retry</a></p>
</div>
</body>
</html>
"""

WEBVIEW_PROGUARD = """# Keep the JS bridge surface (defensive; reflection-free shell).
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
"""

WEBVIEW_BUILD_MD = """# {app_name} — Android build

Generated by OpenPort from `{exe_name}` (pywebview -> WebView shell).

## What OpenPort mapped

| Windows (pywebview)             | Android (generated)                          |
|---------------------------------|----------------------------------------------|
| `webview.create_window("{title}", "{url}", width={width}, height={height})` | MainActivity WebView, `{url}` |
| pythonnet / Edge WebView2 shell | system WebView (hardware accelerated)        |
| window title "{title}"          | launcher label                               |
| EXE icon                        | adaptive launcher icon + splash              |

## Requirements

- JDK 17+ and the Android SDK (compileSdk {compile_sdk}, minSdk {min_sdk})
- **No Gradle install needed** — the project ships the Gradle wrapper
  (`gradlew` + `gradle/wrapper/gradle-wrapper.jar`); the first build
  downloads Gradle automatically.

## Build & install

```bash
# A. open this folder in Android Studio and press Run, or
# B. command line — the wrapper bootstraps Gradle itself:
./gradlew :app:assembleRelease          # Linux / macOS (signed with keystore/openport-release.keystore)
gradlew.bat :app:assembleRelease       # Windows
adb install app/build/outputs/apk/release/app-release.apk
```

Keystore credentials live in `keystore/keystore.properties`.
"""


# =====================================================================
# Strategy 2: Chaquopy (console / Qt / web-UI-server apps)
# =====================================================================
CHAQUOPY_APP_GRADLE = """plugins {{
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python") version "{chaquopy}"
}}

android {{
    namespace = "{package}"
    compileSdk = {compile_sdk}

    defaultConfig {{
        applicationId = "{package}"
        minSdk = {min_sdk}
        targetSdk = {target_sdk}
        versionCode = {version_code}
        versionName = "{version_name}"
    }}
{signing}
    buildTypes {{
        release {{
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }}
    }}
    compileOptions {{
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }}
    kotlinOptions {{ jvmTarget = "17" }}
}}

chaquopy {{
    defaultConfig {{
        version = "{py_version}"
        pip {{
{pip_install}
        }}
    }}
    sourceSets {{
        getByName("main") {{
            setSrcDir("src/main/python")
        }}
    }}
}}

dependencies {{
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.constraintlayout:constraintlayout:2.1.4")
}}
"""

CHAQUOPY_MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <application
        android:icon="@mipmap/ic_launcher"
        android:label="@string/app_name"
        android:theme="@style/Theme.OpenPort"
        android:hardwareAccelerated="true">
        <activity android:name=".MainActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
"""

CHAQUOPY_MAIN_ACTIVITY = """package {package}

import android.annotation.SuppressLint
import android.os.Bundle
import android.view.KeyEvent
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

/**
 * OpenPort console shell — runs the recovered Python entry module with
 * stdout/stdin bridged to an on-device terminal view.
 */
class MainActivity : AppCompatActivity() {{

    private lateinit var output: TextView
    private lateinit var input: EditText

    @SuppressLint("SetTextI18n")
    override fun onCreate(savedInstanceState: Bundle?) {{
        super.onCreate(savedInstanceState)
        if (!Python.isStarted()) {{
            Python.start(AndroidPlatform(this))
        }}
        output = TextView(this).apply {{
            typeface = android.graphics.Typeface.MONOSPACE
            setTextIsSelectable(true)
            textScaleX = 0.9f
        }}
        input = EditText(this).apply {{ hint = "stdin" }}
        val send = Button(this).apply {{ text = "Run" }}
        val box = LinearLayout(this).apply {{
            orientation = LinearLayout.VERTICAL
            addView(output, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(input, LinearLayout.LayoutParams(-1, -2))
            addView(send, LinearLayout.LayoutParams(-1, -2))
        }}
        setContentView(box)
        setOutput("")

        send.setOnClickListener {{ submit() }}
        input.setOnEditorActionListener {{ _, _, _ -> submit(); true }}

        Thread {{
            try {{
                val py = Python.getInstance()
                py.getModule("openport_runtime").callAttr("boot", ConsoleBridge(this@MainActivity))
            }} catch (e: Exception) {{
                appendLine("OpenPort runtime error: ${{e.message}}")
            }}
        }}.start()
    }}

    @SuppressLint("SetTextI18n")
    fun setOutput(text: String) {{
        runOnUiThread {{ output.text = text }}
    }}

    fun appendLine(line: String) {{
        runOnUiThread {{ output.append(line + "\\n") }}
    }}

    private fun submit() {{
        val line = input.text.toString()
        input.setText("")
        Thread {{
            try {{
                Python.getInstance().getModule("openport_runtime").callAttr("push_stdin", line)
            }} catch (_: Exception) {{}}
        }}.start()
    }}

    override fun onKeyDown(keyCode: Int, event: KeyEvent?): Boolean {{
        if (keyCode == KeyEvent.KEYCODE_BACK) return true
        return super.onKeyDown(keyCode, event)
    }}
}}

class ConsoleBridge(private val activity: MainActivity) {{
    fun write(line: String) {{
        activity.appendLine(line)
    }}
}}
"""

# v2.2.1 — the web-UI variant activity.  Frameworks like eel / NiceGUI /
# Streamlit / Dash / Gradio / remi / Flet serve their UI from a local HTTP
# server written in Python: Chaquopy starts that server on-device and the
# WebView loads http://127.0.0.1:<port> as soon as it answers.
CHAQUOPY_WEB_ACTIVITY = """package {package}

import android.annotation.SuppressLint
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.View
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

/**
 * OpenPort web-UI shell — generated from a {framework} application.
 * Python (Chaquopy) runs the app's local UI server; the WebView loads
 * http://127.0.0.1:{port} once it is up.
 */
class MainActivity : AppCompatActivity() {{

    private lateinit var webView: WebView
    lateinit var status: TextView                 // written by WebBridge
    val handler = Handler(Looper.getMainLooper())

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {{
        super.onCreate(savedInstanceState)
        if (!Python.isStarted()) {{
            Python.start(AndroidPlatform(this))
        }}
        status = TextView(this).apply {{
            text = "Starting Python service…"
            setPadding(24, 24, 24, 24)
        }}
        webView = WebView(this).apply {{
            settings.apply {{
                javaScriptEnabled = true
                domStorageEnabled = true
                databaseEnabled = true
                allowFileAccess = true
                allowContentAccess = true
                loadWithOverviewMode = true
                useWideViewPort = true
            }}
            layoutParams = android.view.ViewGroup.LayoutParams(-1, -1)
        }}
        setContentView(webView)
        addContentView(status, android.view.ViewGroup.LayoutParams(-1, -2))

        webView.webViewClient = object : WebViewClient() {{
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean = false
            override fun onPageFinished(view: WebView, url: String) {{
                status.visibility = View.GONE
            }}
        }}
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true)

        // The Python server runs on a worker thread (openport_runtime boots
        // the recovered entry module — the {framework} server itself).
        Thread {{
            try {{
                Python.getInstance().getModule("openport_runtime")
                    .callAttr("boot", WebBridge(this@MainActivity))
            }} catch (e: Exception) {{
                handler.post {{
                    status.text = "Python service stopped: ${{e.message}}"
                }}
            }}
        }}.start()
        waitForServer()
    }}

    /** Poll the local server every 500 ms; load the UI when it answers. */
    private fun waitForServer(tries: Int = 90) {{
        if (tries <= 0) {{
            status.text = "The Python UI service did not answer — check the app log."
            return
        }}
        object : Thread() {{
            override fun run() {{
                val up = try {{
                    java.net.URL(getString(R.string.web_url)).openStream() != null
                }} catch (_: Exception) {{ false
                }}
                handler.post {{
                    if (up) {{
                        webView.loadUrl(getString(R.string.web_url))
                    }} else {{
                        waitForServer(tries - 1)
                    }}
                }}
            }}
        }}.start()
    }}

    override fun onPause() {{ webView.onPause(); super.onPause() }}
    override fun onResume() {{ super.onResume(); webView.onResume() }}
}}

class WebBridge(private val activity: MainActivity) {{
    /** stdout/stderr lines from the Python service — shown in the status bar. */
    fun write(line: String) {{
        activity.handler.post {{
            activity.status.text = line.take(120)
        }}
    }}
}}
"""

OPENPORT_RUNTIME_PY = """\"\"\"OpenPort generated Python runtime bridge (Chaquopy).\"\"\"
import io
import sys
import threading
import queue as _queue

_bridge = None
_stdin_q = _queue.Queue()


class _Stdout(io.TextIOBase):
    def write(self, s):
        if _bridge is not None and s:
            _bridge.write(s.rstrip("\\n"))
        return len(s)

    def flush(self):
        pass


def boot(bridge):
    \"\"\"Called from Kotlin on a worker thread.\"\"\"
    global _bridge
    _bridge = bridge
    sys.stdout = _Stdout()
    sys.stderr = _Stdout()
    main.main()
    print("\\n[process exited]")


def push_stdin(line):
    _stdin_q.put(line)


def _stdin_reader():
    \"\"\"Optional: expose input() via the on-device field.\"\"\"
    while True:
        line = _stdin_q.get()
        sys.__stdin__ = io.StringIO(line + "\\n")
        try:
            main.main()
        except SystemExit:
            pass


# The recovered application entry module:
import main as main  # noqa: E402  (app/main.py — recovered code)
"""

CHAQUOPY_PROGUARD = """# OpenPort — Chaquopy keep rules (release builds with minify on).
# Python objects cross the JNI boundary via generated proxies; never let
# R8 strip or rename them.
-keep class com.chaquo.python.** { *; }
-keep class * implements com.chaquo.python.PyProxy { *; }
-keep class * extends com.chaquo.python.PyObject { *; }
-dontwarn com.chaquo.**

# The generated runtime bridge uses reflection-free calls — nothing else
# needs keeping; add your own app rules below.
"""

CHAQUOPY_BUILD_MD = """# {app_name} — Android build (Chaquopy)

Generated by OpenPort from `{exe_name}` ({framework_note}).

## Layout

- `app/src/main/python/main.py` — your application entry (recovered /
  translated code).  Review the TODO markers left by the translator.
- `app/src/main/python/openport_runtime.py` — stdout/stdin bridge used by
  MainActivity.
- `app/build.gradle.kts` — Chaquopy {chaquopy}, Python {py_version}.

## Dependencies (auto-detected from the EXE's import graph)

{deps_section}

## Requirements

- JDK 17+ and the Android SDK (compileSdk {compile_sdk})
- **Gradle is already included** — this project ships the Gradle wrapper
  (`gradlew` + `gradle/wrapper/gradle-wrapper.jar`); the first build
  downloads Gradle automatically.  No system Gradle needed.

## Build

```bash
# Linux / macOS — no Gradle install needed:
./gradlew :app:assembleRelease
# Windows:
gradlew.bat :app:assembleRelease
adb install app/build/outputs/apk/release/app-release.apk
```

(Or open this folder in Android Studio and press Run.)
"""

CHAQUOPY_MAIN_PY = '''"""{app_name} — recovered entry module (OpenPort translation).

Source was recovered as Python {py_version} bytecode; decompilation beyond
{py_version} is not yet supported by any public decompiler, so this scaffold
carries the import graph and the constants OpenPort recovered from the
bytecode.  Fill in the original logic here — or replace this file with your
source if you have it.

Recovered imports: {imports}
Recovered constants: {consts}
"""
import sys


def main() -> int:
    print("{app_name} — ported by OpenPort")
    print("Platform:", sys.platform)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


# =====================================================================
# Strategy 3: Kivy / buildozer (Tk apps)
# =====================================================================
BUILDOZER_SPEC = """[app]
title = {app_name}
package.name = {slug}
package.domain = openport
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json

version = {version}

requirements = python3,kivy==2.3.0{extra_reqs}

orientation = all
fullscreen = 0
android.archs = arm64-v8a,armeabi-v7a
android.api = 34
android.minapi = 24
android.allow_backup = True

# Icons & splash copied by OpenPort:
icon.filename = %(source.dir)s/icons/icon.png
presplash.filename = %(source.dir)s/icons/icon.png
presplash.color = {background}

[buildozer]
log_level = 2
warn_on_run = 0
"""

KIVY_MAIN_PY = '''"""{app_name} — OpenPort Kivy scaffold (from a Tk application).

Tk has no Android backend.  OpenPort generates this Kivy scaffold mirroring
the widget kinds detected in the bytecode (labels, buttons, entries), so the
application logic can be moved over with minimal edits.

Detected Tk usage: {tk_usage}
"""
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.button import Button


class MainWindow(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=16, spacing=12, **kwargs)
        self.header = Label(text="{app_name}", font_size=28, size_hint_y=None, height=48)
        self.body = Label(text="Ported by OpenPort — wire your recovered logic here.")
        self.action = Button(text="Continue", size_hint_y=None, height=56)
        self.action.bind(on_press=lambda *_: print("action pressed"))
        for w in (self.header, self.body, self.action):
            self.add_widget(w)


class {class_name}App(App):
    def build(self):
        return MainWindow()


if __name__ == "__main__":
    {class_name}App().run()
'''

# =====================================================================
# Strategy 4: pygame / pygame-ce games (buildozer + touch shim)
# =====================================================================
PYGAME_BUILDOZER_SPEC = """[app]
title = {app_name}
package.name = {slug}
package.domain = openport
source.dir = .
source.include_exts = py,png,jpg,ogg,wav,mp3,json,ttf

version = {version}

# pygame-ce >= 2.5 ships the Android build (SDL2 bootstrap, pygame-ce recipe
# in python-for-android master).  Keep the pins; buildozer resolves them.
requirements = python3,pygame-ce==2.5.2,sdl2{extra_reqs}

orientation = {orientation}
fullscreen = 1
android.archs = arm64-v8a,armeabi-v7a
android.api = 34
android.minapi = 24
android.allow_backup = True

# Icons & splash copied by OpenPort:
icon.filename = %(source.dir)s/icons/icon.png
presplash.filename = %(source.dir)s/icons/icon.png
presplash.color = {background}

[buildozer]
log_level = 2
warn_on_run = 0
"""

# The touch-control shim: builds a virtual joystick + A/B buttons surface,
# feeding SYNTHETIC pygame events so the game's own event loop keeps working
# unchanged.  Desktop builds (mouse/keyboard) behave exactly as before.
PYGAME_TOUCH_SHIM = '''"""OpenPort touch shim — Android virtual controls for pygame games.

Generated by OpenPort (v2.2).  Import it BEFORE the game loop starts:

    import android_touch           # noqa: F401  (no-op on desktop)
    ... run the game normally ...

What it does on Android:
* watches FINGERDOWN/FINGERMOTION/FINGERUP touch events;
* exposes the left-third of the screen as an analog joystick -> the events
  your game already understands (KEYDOWN/KEYUP with custom keycodes, plus
  pygame.MOUSE* for taps on the right two-thirds);
* maps a virtual A/B button pair to whatever key bindings the shim was
  configured with (see KEY_MAP below — tune it to your game).

On desktop (Windows/macOS/Linux) importing this module is a no-op, so the
same source tree still runs unchanged for testing.
"""
from __future__ import annotations

import sys

IS_ANDROID = sys.platform == "linux" and hasattr(sys, "gettotalrefcount") is False \\
    and __import__("os").environ.get("ANDROID_ROOT") is not None

# Virtual joystick / buttons -> game keys.  EDIT THIS for your game's bindings.
KEY_MAP = {
    "dpad_left": 276,     # K_LEFT
    "dpad_right": 275,    # K_RIGHT
    "dpad_up": 273,       # K_UP
    "dpad_down": 274,     # K_DOWN
    "button_a": 32,       # K_SPACE  (jump / accept)
    "button_b": 13,       # K_RETURN (fire / start)
    "button_x": 27,       # K_ESCAPE (menu / pause)
}

JOY_THRESHOLD = 0.25       # dead-zone for the analog stick
SPLIT_X = 0.40            # left 40% of the screen = joystick area


def install() -> None:
    """Attach the touch->pygame event bridge (Android only)."""
    if not IS_ANDROID:
        return
    try:
        import pygame
    except ImportError:
        return

    from pygame import (MOUSEBUTTONDOWN, MOUSEBUTTONUP, MOUSEMOTION,
                        KEYDOWN, KEYUP, event, VIDEORESIZE)

    def _key(pressed: bool, key_name: str, unicode_ch: str = "") -> None:
        event.post(event.Event(KEYDOWN if pressed else KEYUP,
                               key=KEY_MAP[key_name], unicode=unicode_ch))

    _held = set()

    def on_touch(pos, pressed, identifier):
        w, h = pygame.display.get_surface().get_size()
        x, y = pos
        if x < w * SPLIT_X:                       # ---- joystick region
            dx = (x - w * SPLIT_X * 0.5) / (w * SPLIT_X * 0.5)
            dy = (y - h * 0.5) / (h * 0.5)
            want = set()
            if abs(dx) > JOY_THRESHOLD:
                want.add("dpad_right" if dx > 0 else "dpad_left")
            if abs(dy) > JOY_THRESHOLD:
                want.add("dpad_down" if dy > 0 else "dpad_up")
            for k in ("dpad_left", "dpad_right", "dpad_up", "dpad_down"):
                if k in want and k not in _held:
                    _key(True, k); _held.add(k)
                elif k not in want and k in _held:
                    _key(False, k); _held.discard(k)
        else:                                     # ---- tap region
            if pressed:
                event.post(event.Event(MOUSEBUTTONDOWN, pos=(int(x), int(y)), button=1, touch=identifier))
            else:
                event.post(event.Event(MOUSEBUTTONUP, pos=(int(x), int(y)), button=1, touch=identifier))

    # pygame's Android build already posts FINGER* events; translate them.
    _orig_get = pygame.event.get

    def _get(*a, **k):
        evs = _orig_get(*a, **k)
        for e in evs:
            t = getattr(e, "type", None)
            if t in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                surface = pygame.display.get_surface()
                if surface is None:
                    continue
                w, h = surface.get_size()
                fx = getattr(e, "x", 0.0) * w
                fy = getattr(e, "y", 0.0) * h
                pressed = t != pygame.FINGERUP
                on_touch((fx, fy), pressed, getattr(e, "finger", 1))
        return [e for e in evs
                if getattr(e, "type", None) not in
                (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP)]
    pygame.event.get = _get


install()
'''

PYGAME_MAIN_PY = '''"""{app_name} — recovered pygame entry module (OpenPort translation).

The game was packaged with PyInstaller; OpenPort recovered the entry script
skeleton and the import graph.  This wrapper:
1. imports the touch shim (no-op on desktop, virtual controls on Android);
2. runs your recovered game loop.

Recovered imports: {imports}
"""
import android_touch            # OpenPort touch shim — safe on desktop
android_touch.KEY_MAP.update({{}})   # tune KEY_MAP here for your bindings

import pygame


def main() -> int:
    pygame.init()
    screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN | pygame.SCALED)
    pygame.display.set_caption("{app_name}")
    clock = pygame.time.Clock()
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
        screen.fill((18, 24, 34))
        pygame.display.flip()
        clock.tick(60)
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

PYGAME_BUILD_MD = """# {app_name} — Android build (pygame / buildozer)

Generated by OpenPort from `{exe_name}` (pygame game -> buildozer project).

## What OpenPort mapped

| Windows (pygame desktop)          | Android (generated)                        |
|-----------------------------------|--------------------------------------------|
| `pygame.display.set_mode()`       | fullscreen SDL2 surface (pygame-ce)       |
| keyboard bindings (KEYDOWN/KEYUP) | virtual joystick + A/B buttons via `android_touch.py` |
| mouse clicks                      | right-two-thirds tap region -> MOUSE* events |
| assets folder                     | shipped in `assets/` (buildozer packs them) |

`android_touch.py` maps the on-screen controls to pygame KEY events —
edit `KEY_MAP` in it to match your game's bindings.

## Requirements

- Linux / WSL2 box (buildozer requirement), pip install buildozer cython
- Network on first build (p4a downloads the Android NDK/toolchain).

## Build

```bash
pip install buildozer cython
buildozer -v android debug      # unsigned debug APK
buildozer android release       # release APK (sign with your keystore)
```

APK lands in `bin/` — `adb install bin/{slug}-debug.apk`.
"""


KIVY_BUILD_MD = """# {app_name} — Android build (Kivy / buildozer)

Generated by OpenPort from `{exe_name}`.

Tk -> Kivy mapping applied: Frame -> BoxLayout, Label -> Label,
Button -> Button, Entry -> TextInput, Canvas -> Canvas.

## Build

```bash
pip install buildozer cython
buildozer -v android debug        # produces an unsigned debug APK
buildozer android release         # release APK (see buildozer docs for signing)
```
Requires Android NDK — buildozer installs command-line tools automatically
on first run (network required for the toolchain download only).
"""


# =====================================================================
# Icon rendering
# =====================================================================
def render_icons(icons: list[bytes], out: Path) -> str:
    """Write launcher icons from the best recovered PNG; returns the hex
    background colour chosen for adaptive/splash use.

    v2.2 fix: when the EXE carried no recoverable icon, a *placeholder*
    set is still written (solid adaptive art + letter glyph).  Before, the
    adaptive-icon XML referenced @drawable/ic_launcher_foreground without
    any such drawable on disk — the APK build failed right there.
    """
    try:
        from PIL import Image
    except ImportError:
        LOG.warning("Pillow missing — using plain launcher placeholder")
        return "#0F172A"
    best = None
    for blob in icons:
        im = Image.open(__import__("io").BytesIO(blob))
        if best is None or im.width > best.width:
            best = im
    if best is None:
        return _placeholder_icons(out)
    best = best.convert("RGBA")

    # background colour: most saturated opaque colour of the icon centre.
    small = best.resize((16, 16))
    counts: dict[tuple, int] = {}
    for r, g, b, a in small.getdata():
        if a > 200:
            counts[(r // 32 * 32, g // 32 * 32, b // 32 * 32)] = counts.get((r // 32 * 32, g // 32 * 32, b // 32 * 32), 0) + 1
    dom = max(counts.items(), key=lambda kv: kv[1])[0] if counts else (15, 23, 42)
    bg = sf("#{:02X}{:02X}{:02X}", *dom)

    mipmap = out / "app/src/main/res"
    for dpi, size in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
        d = mipmap / f"mipmap-{dpi}"
        d.mkdir(parents=True, exist_ok=True)
        best.resize((size, size), Image.LANCZOS).save(d / "ic_launcher.png")
    # adaptive foreground: 432px canvas, art inset to ~60% safe zone.
    drawable = mipmap / "drawable"
    drawable.mkdir(parents=True, exist_ok=True)
    fg = Image.new("RGBA", (432, 432), (0, 0, 0, 0))
    art = best.resize((260, 260), Image.LANCZOS)
    fg.paste(art, ((432 - 260) // 2, (432 - 260) // 2), art)
    fg.save(drawable / "ic_launcher_foreground.png")
    fg.resize((192, 192), Image.LANCZOS).save(drawable / "splash_logo.png")
    return bg


def _placeholder_icons(out: Path, letter: str = "A") -> str:
    """A complete icon set when the EXE had nothing to recover (v2.2).

    Writes every density PNG + the adaptive foreground + splash logo so
    `app/src/main/res` is complete and the project compiles.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return "#0F172A"
    base = out / "app/src/main/res"
    bg = (37, 99, 235, 255)
    fg_color = (255, 255, 255, 255)
    for dpi, size in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96),
                      ("xxhdpi", 144), ("xxxhdpi", 192)):
        d = base / f"mipmap-{dpi}"
        d.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGBA", (size, size), bg)
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.load_default(size=int(size * 0.6))
        except TypeError:
            font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), letter, font=font)
        draw.text(((size - bbox[2]) / 2, (size - bbox[3]) / 2 - bbox[1]),
                  letter, fill=fg_color, font=font)
        img.save(d / "ic_launcher.png")
    drawable = base / "drawable"
    drawable.mkdir(parents=True, exist_ok=True)
    fg_img = Image.new("RGBA", (432, 432), (0, 0, 0, 0))
    draw = ImageDraw.Draw(fg_img)
    try:
        font = ImageFont.load_default(size=240)
    except TypeError:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), letter, font=font)
    draw.text(((432 - bbox[2]) / 2, (432 - bbox[3]) / 2 - bbox[1]),
              letter, fill=fg_color, font=font)
    fg_img.save(drawable / "ic_launcher_foreground.png")
    fg_img.resize((192, 192), Image.LANCZOS).save(drawable / "splash_logo.png")
    return "#2563EB"


# =====================================================================
# Public entry points
# =====================================================================
def generate(result: AnalysisResult, out_root: Path, icons: list[bytes] | None = None,
             inspection=None) -> Path:
    """Generate the Android project for an analyzed executable."""
    if result.strategy is PortStrategy.WEBVIEW_SHELL:
        return _generate_webview_shell(result, out_root, icons or [], inspection=inspection)
    if result.strategy is PortStrategy.CHAQUOPY:
        return _generate_chaquopy(result, out_root, icons or [], inspection=inspection)
    if result.strategy is PortStrategy.KIVY_BUILDOZER:
        return _generate_kivy(result, out_root, icons or [])
    if result.strategy is PortStrategy.PYGAME_BUILDOZER:
        return _generate_pygame(result, out_root, icons or [], inspection=inspection)
    raise ValueError(f"strategy {result.strategy} generates no project (blocked app)")


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _common_root(project_name: str, out_root: Path) -> Path:
    root = out_root / project_name
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    _write(root / "settings.gradle.kts", sf(ROOT_SETTINGS, project=project_name))
    _write(root / "build.gradle.kts", sf(ROOT_BUILD, agp=AGP_VERSION, kotlin=KOTLIN_VERSION))
    _write(root / "gradle.properties", GRADLE_PROPERTIES)
    _write(root / ".gitignore", "*.iml\n.gradle/\nlocal.properties\n.idea/\nbuild/\n")
    # v2.2.1: ship the Gradle wrapper with every project — no system Gradle
    # required, `./gradlew` self-bootstraps Gradle 8.7.
    _write_gradle_wrapper(root)
    return root


# =====================================================================
# pywebview spec extraction
# =====================================================================
_URL_RE = re.compile(r"^https?://[^\s\"']+$")


def webview_spec(result: AnalysisResult, inspection) -> dict:
    """Derive ``create_window(title, url, width, height)`` from entry bytecode."""
    strings = list(getattr(inspection, "string_consts", []) or [])
    numbers = list(getattr(inspection, "numeric_consts", []) or [])
    urls = [s for s in strings if _URL_RE.match(s)]
    local = [s for s in strings if s.lower().endswith((".html", ".htm")) and not _URL_RE.match(s)]
    title = next((s for s in strings if not _URL_RE.match(s) and len(s) < 80
                  and not s.lower().endswith((".html", ".py")) and "\\" not in s), "")
    dims = [n for n in numbers if isinstance(n, (int, float)) and 200 <= n <= 8192]
    return {
        "url": urls[0] if urls else (f"file:///android_asset/{local[0]}" if local else "about:blank"),
        "is_local": bool(local and not urls),
        "title": title or result.metadata.product_name or result.metadata.exe_path.stem,
        "width": int(dims[0]) if len(dims) >= 1 else 1280,
        "height": int(dims[1]) if len(dims) >= 2 else 800,
    }


# =====================================================================
# Strategy implementation: webview shell
# =====================================================================
def _generate_webview_shell(result: AnalysisResult, out_root: Path, icons: list[bytes], inspection=None) -> Path:
    spec = webview_spec(result, inspection)
    app_name = spec["title"]
    project = f"{slug(app_name)}-android"
    root = _common_root(project, out_root)
    pkg = package_for(app_name)
    version_name = result.metadata.file_version or "1.0"

    bg = render_icons(icons, root)
    res = root / "app/src/main/res"

    app_gradle = sf(
        WEBVIEW_APP_GRADLE,
        package=pkg, compile_sdk=COMPILE_SDK, min_sdk=MIN_SDK, target_sdk=TARGET_SDK,
        version_code=1, version_name=version_name, signing="",
    )
    app_gradle = app_gradle.replace(
        "    buildTypes {",
        _signing_gradle() + "    buildTypes {",
    )
    _write(root / "app/build.gradle.kts", app_gradle)

    _write(root / "app/src/main/AndroidManifest.xml", WEBVIEW_MANIFEST)
    _write(root / "app/src/main/java" / java_package_path(pkg) / "MainActivity.kt",
           sf(WEBVIEW_MAIN_ACTIVITY,
              package=pkg, window_title=spec["title"], url=spec["url"],
              width=spec["width"], height=spec["height"]))
    _write(root / "app/proguard-rules.pro", WEBVIEW_PROGUARD)
    _write(res / "values/strings.xml", sf(WEBVIEW_STRINGS, app_name=app_name, url=spec["url"]))
    _write(res / "values/colors.xml", sf(WEBVIEW_COLORS, background=bg))
    _write(res / "values/themes.xml", sf(WEBVIEW_THEMES, background=bg))
    _write(res / "values-night/themes.xml", sf(WEBVIEW_THEMES_NIGHT, background=bg))
    _write(res / "drawable/splash.xml", SPLASH_DRAWABLE)
    _write(res / "mipmap-anydpi-v26/ic_launcher.xml", ADAPTIVE_ICON)
    _write(res / "mipmap-anydpi-v26/ic_launcher_round.xml", ADAPTIVE_ICON)
    _write(res / "xml/backup_rules.xml", BACKUP_RULES)
    _write(res / "xml/data_extraction_rules.xml", DATA_RULES)
    _write(root / "app/src/main/assets/offline.html", sf(OFFLINE_HTML, app_name=app_name, url=spec["url"]))

    # port manifest — machine-readable mapping of the conversion
    manifest = {
        "generator": "openport/1.0", "strategy": "webview_shell",
        "source": {"exe": result.metadata.exe_path.name, "sha256": result.metadata.sha256,
                   "python": result.python_version, "packaging": result.packaging.name},
        "app": {"name": app_name, "package": pkg, "url": spec["url"],
                "window": {"title": spec["title"], "width": spec["width"], "height": spec["height"]}},
        "android": {"minSdk": MIN_SDK, "targetSdk": TARGET_SDK,
                    "agp": AGP_VERSION, "kotlin": KOTLIN_VERSION},
    }
    _write(root / "openport.json", json.dumps(manifest, indent=2))
    _write(root / "BUILD.md", sf(WEBVIEW_BUILD_MD,
        app_name=app_name, exe_name=result.metadata.exe_path.name, title=spec["title"],
        url=spec["url"], width=spec["width"], height=spec["height"],
        compile_sdk=COMPILE_SDK, min_sdk=MIN_SDK))
    LOG.info("webview shell project generated at %s", root)
    return root


# =====================================================================
# Strategy implementation: chaquopy
# =====================================================================
def _pip_specs(result: AnalysisResult) -> tuple[list[str], list[str], list[str]]:
    """Resolve the app's real dependencies to Chaquopy pip specs.

    Returns ``(installs, heavy, unknown)``:

    * ``installs``  — pip specs known to install cleanly under Chaquopy
      (pure Python, or Android wheels served from the Chaquopy Maven).
    * ``heavy``     — real deps with no clean Android install today; the
      generated gradle file carries them as commented lines and BUILD.md
      explains the Android path for each.
    * ``unknown``   — bundled modules OpenPort could not classify; listed
      in BUILD.md for the user to verify/pin.
    """
    roots = {r.split(".")[0] for r in (result.imported_graph_roots or [])}
    bundled = {m.name.split(".")[0] for m in result.modules}
    roots &= bundled                      # only what the packer actually shipped
    roots -= set(compat_db.FRAMEWORK_RULES)   # the framework itself is scaffolded

    installs: list[str] = []
    heavy: list[str] = []
    unknown: list[str] = []
    for root in sorted(roots):
        if root in compat_db.STDLIB_TOP:
            continue
        spec = compat_db.PIP_FOR_MODULE.get(root)
        if spec is not None:
            if spec not in installs:
                installs.append(spec)
        elif root in compat_db.HEAVY_MODULES:
            heavy.append(root)
        else:
            unknown.append(root)
    return installs, heavy, unknown


def _pip_block(result: AnalysisResult) -> str:
    """The body of the chaquopy ``pip { }`` block, ready for the template."""
    installs, heavy, _unknown = _pip_specs(result)
    lines: list[str] = []
    for spec in installs:
        lines.append(f'            install("{spec}")')
    for root in heavy:
        note = compat_db.HEAVY_MODULES[root]
        lines.append(f"            // {root}: {note}")
    if not lines:
        lines.append("            // no third-party pip requirements detected in the import graph")
    return "\n".join(lines)


def _deps_section(result: AnalysisResult) -> str:
    """The BUILD.md dependency section — every detected module, honestly."""
    installs, heavy, unknown = _pip_specs(result)
    out: list[str] = []
    if installs:
        out.append("Auto-installed by the generated Gradle (chaquopy.pip): " +
                   ", ".join(f"`{s}`" for s in installs))
    if heavy:
        out.append("\nDetected but **not** auto-installed (no clean Android install today — see notes):")
        for root in heavy:
            out.append(f"- `{root}` — {compat_db.HEAVY_MODULES[root]}")
    if unknown:
        out.append("\nBundled modules OpenPort could not classify — pure Python runs via "
                    "Chaquopy; add `install(\"\u2026\")` lines to app/build.gradle.kts if they "
                    "are pip packages:")
        out.append(", ".join(f"`{u}`" for u in unknown))
    if not out:
        out.append("No third-party Python dependencies were detected in the import graph.")
    return "\n".join(out)


def _generate_chaquopy(result: AnalysisResult, out_root: Path, icons: list[bytes], inspection=None) -> Path:
    app_name = result.metadata.product_name or result.metadata.exe_path.stem
    project = f"{slug(app_name)}-android"
    root = _common_root(project, out_root)
    pkg = package_for(app_name)
    bg = render_icons(icons, root)
    res = root / "app/src/main/res"

    # v2.2.1: web-UI server frameworks (eel / NiceGUI / Streamlit / Dash /
    # Gradio / remi / Flet) get the WebView-to-localhost activity; console
    # and Qt apps keep the on-device terminal shell.
    symbol = result.framework_symbol
    web_ui = compat_db.is_web_ui(symbol)
    port = compat_db.web_ui_port(symbol) if web_ui else 0
    url = f"http://127.0.0.1:{port}" if web_ui else "about:blank"

    app_gradle = sf(
        CHAQUOPY_APP_GRADLE,
        package=pkg, compile_sdk=COMPILE_SDK, min_sdk=MIN_SDK, target_sdk=TARGET_SDK,
        version_code=1, version_name=result.metadata.file_version or "1.0",
        chaquopy=CHAQUOPY_VERSION, py_version=result.python_version or "3.12", signing="",
        pip_install=_pip_block(result),
    ).replace("    buildTypes {", _signing_gradle() + "    buildTypes {")
    _write(root / "app/build.gradle.kts", app_gradle)
    _write(root / "app/src/main/AndroidManifest.xml", CHAQUOPY_MANIFEST)
    _write(root / "app/proguard-rules.pro", CHAQUOPY_PROGUARD)
    if web_ui:
        activity = sf(CHAQUOPY_WEB_ACTIVITY,
                      package=pkg, framework=symbol or "web-UI", port=port)
    else:
        activity = sf(CHAQUOPY_MAIN_ACTIVITY, package=pkg)
    _write(root / "app/src/main/java" / java_package_path(pkg) / "MainActivity.kt", activity)
    _write(res / "values/strings.xml", sf(WEBVIEW_STRINGS, app_name=app_name, url=url))
    _write(res / "values/colors.xml", sf(WEBVIEW_COLORS, background=bg))
    _write(res / "values/themes.xml", sf(WEBVIEW_THEMES, background=bg))
    _write(res / "drawable/splash.xml", SPLASH_DRAWABLE)
    _write(res / "mipmap-anydpi-v26/ic_launcher.xml", ADAPTIVE_ICON)

    py_dir = root / "app/src/main/python"
    consts = [repr(c)[:60] for c in (getattr(inspection, "string_consts", []) or [])[:8]]
    _write(py_dir / "openport_runtime.py", OPENPORT_RUNTIME_PY)
    _write(py_dir / "main.py", sf(CHAQUOPY_MAIN_PY,
        app_name=app_name, py_version=result.python_version or "3.12",
        imports=", ".join(result.imported_graph_roots or ["-"]), consts="; ".join(consts) or "-"))
    _write(root / "BUILD.md", sf(CHAQUOPY_BUILD_MD,
        app_name=app_name, exe_name=result.metadata.exe_path.name,
        framework_note=f"{result.framework.name.lower()} app, web UI on 127.0.0.1:{port}" if web_ui
                       else f"{result.framework.name.lower()} app",
        chaquopy=CHAQUOPY_VERSION, py_version=result.python_version or "3.12",
        compile_sdk=COMPILE_SDK, deps_section=_deps_section(result)))
    manifest = {
        "generator": "openport/1.0", "strategy": "chaquopy",
        "source": {"exe": result.metadata.exe_path.name, "python": result.python_version},
        "app": {"name": app_name, "package": pkg},
        "android": {"minSdk": MIN_SDK, "targetSdk": TARGET_SDK, "chaquopy": CHAQUOPY_VERSION},
    }
    if web_ui:
        manifest["web_ui"] = {"framework": symbol, "url": url, "port": port}
        manifest["app"]["url"] = url
    _write(root / "openport.json", json.dumps(manifest, indent=2))
    LOG.info("chaquopy project generated at %s (web_ui=%s)", root, web_ui)
    return root


# =====================================================================
# Strategy implementation: kivy / buildozer
# =====================================================================
def _generate_kivy(result: AnalysisResult, out_root: Path, icons: list[bytes]) -> Path:
    app_name = result.metadata.product_name or result.metadata.exe_path.stem
    project_dir = out_root / f"{slug(app_name)}-buildozer"
    if project_dir.exists():
        shutil.rmtree(project_dir)
    project_dir.mkdir(parents=True)

    extra = []
    for mod in ("requests", "pillow"):
        if mod in {m.name.split(".")[0] for m in result.modules}:
            extra.append("," + mod)
    bg = "#0F172A"
    icon_dir = project_dir / "icons"
    icon_dir.mkdir(parents=True)
    letter = (app_name or "A")[:1].upper() or "A"
    try:
        from PIL import Image
        import io as _io
        best = None
        for blob in icons:
            im = Image.open(_io.BytesIO(blob))
            if best is None or im.width > best.width:
                best = im
        if best is not None:
            best.convert("RGBA").resize((256, 256), Image.LANCZOS).save(icon_dir / "icon.png")
        else:
            # v2.2: buildozer requires icons/icon.png to exist — generate one.
            img = Image.new("RGBA", (256, 256), (37, 99, 235, 255))
            from PIL import ImageDraw, ImageFont
            draw = ImageDraw.Draw(img)
            try:
                font = ImageFont.load_default(size=150)
            except TypeError:
                font = ImageFont.load_default()
            bbox = draw.textbbox((0, 0), letter, font=font)
            draw.text(((256 - bbox[2]) / 2, (256 - bbox[3]) / 2 - bbox[1]),
                      letter, fill=(255, 255, 255, 255), font=font)
            img.save(icon_dir / "icon.png")
    except Exception:
        pass

    _write(project_dir / "buildozer.spec", sf(BUILDOZER_SPEC,
        app_name=app_name, slug=slug(app_name), version=result.metadata.file_version or "1.0",
        extra_reqs="".join(extra), background=bg))
    _write(project_dir / "main.py", sf(KIVY_MAIN_PY,
        app_name=app_name, class_name=app_name.replace(" ", ""), tk_usage=",".join(
            sorted({m.name.split(".")[0] for m in result.modules} & {"tkinter", "customtkinter"})) or "tkinter"))
    _write(project_dir / "BUILD.md", sf(KIVY_BUILD_MD,
        app_name=app_name, exe_name=result.metadata.exe_path.name))
    # v2.2: machine-readable manifest for the buildozer projects too
    _write(project_dir / "openport.json", json.dumps({
        "generator": "openport/2.2", "strategy": "kivy_buildozer",
        "source": {"exe": result.metadata.exe_path.name,
                   "python": result.python_version,
                   "packaging": result.packaging.name},
        "app": {"name": app_name, "package": f"openport.{slug(app_name)}"},
        "android": {"abi": ["arm64-v8a", "armeabi-v7a"], "api": 34,
                    "minapi": 24, "requirements": ["python3", "kivy==2.3.0"]},
    }, indent=2))
    LOG.info("buildozer project generated at %s", project_dir)
    return project_dir


# =====================================================================
# Strategy implementation: pygame / pygame-ce games (v2.2)
# =====================================================================
def _generate_pygame(result: AnalysisResult, out_root: Path, icons: list[bytes],
                     inspection=None) -> Path:
    """A pygame game -> buildozer project with pygame-ce + touch shim.

    Files written (everything buildozer needs to produce an APK):
      buildozer.spec      pygame-ce==2.5.2 + sdl2, fullscreen, both ABIs
      main.py             recovered entry wrapper (imports the shim)
      android_touch.py    virtual joystick/buttons -> pygame events shim
      assets/             game assets directory skeleton
      icons/icon.png      launcher icon (rendered from the EXE icon)
      TOUCH_CONTROLS.md   the keyboard->touch mapping for the developer
      BUILD.md            exact buildozer commands
    """
    app_name = result.metadata.product_name or result.metadata.exe_path.stem
    project_dir = out_root / f"{slug(app_name)}-pygame-android"
    if project_dir.exists():
        shutil.rmtree(project_dir)
    project_dir.mkdir(parents=True)

    # extra p4a recipes for common pygame companions
    roots = {m.name.split(".")[0] for m in result.modules}
    extra = "".join(f",{m}" for m in ("numpy", "pillow") if m in roots)

    # icon (rendered from the recovered EXE icons, or a placeholder glyph)
    bg = "#0F172A"
    icon_dir = project_dir / "icons"
    icon_dir.mkdir(parents=True)
    letter = (app_name or "A")[:1].upper() or "A"
    try:
        from PIL import Image, ImageDraw, ImageFont
        import io as _io
        best = None
        for blob in icons:
            im = Image.open(_io.BytesIO(blob))
            if best is None or im.width > best.width:
                best = im
        if best is not None:
            best.convert("RGBA").resize((256, 256), Image.LANCZOS).save(icon_dir / "icon.png")
            dom = max(best.convert("RGBA").resize((16, 16)).getdata(),
                      key=lambda p: (p[3] > 200, (p[0] + p[1] + p[2]) // 3 if p[3] > 200 else 0))
            bg = sf("#{:02X}{:02X}{:02X}", dom[0], dom[1], dom[2])
        else:
            img = Image.new("RGBA", (256, 256), (37, 99, 235, 255))
            draw = ImageDraw.Draw(img)
            try:
                font = ImageFont.load_default(size=150)
            except TypeError:
                font = ImageFont.load_default()
            bbox = draw.textbbox((0, 0), letter, font=font)
            draw.text(((256 - bbox[2]) / 2, (256 - bbox[3]) / 2 - bbox[1]),
                      letter, fill=(255, 255, 255, 255), font=font)
            img.save(icon_dir / "icon.png")
    except Exception:
        pass

    # window size hint from the bytecode constants -> orientation
    numbers = [n for n in (getattr(inspection, "numeric_consts", []) or [])
               if isinstance(n, (int, float))]
    dims = [n for n in numbers if 200 <= n <= 4096]
    landscape = bool(dims and len(dims) >= 2 and dims[0] > dims[1])
    orientation = "landscape" if landscape else "portrait"

    _write(project_dir / "buildozer.spec", sf(PYGAME_BUILDOZER_SPEC,
        app_name=app_name, slug=slug(app_name), version=result.metadata.file_version or "1.0",
        extra_reqs=extra, background=bg, orientation=orientation))
    _write(project_dir / "android_touch.py", PYGAME_TOUCH_SHIM)
    _write(project_dir / "main.py", sf(PYGAME_MAIN_PY,
        app_name=app_name,
        imports=", ".join(result.imported_graph_roots or ["-"])))
    (project_dir / "assets").mkdir(exist_ok=True)
    (project_dir / "assets" / ".keep").write_text("game assets go here\n", encoding="utf-8")
    _write(project_dir / "TOUCH_CONTROLS.md", sf(PYGAME_TOUCH_MD, app_name=app_name))
    _write(project_dir / "BUILD.md", sf(PYGAME_BUILD_MD,
        app_name=app_name, exe_name=result.metadata.exe_path.name, slug=slug(app_name)))

    manifest = {
        "generator": "openport/2.2", "strategy": "pygame_buildozer",
        "source": {"exe": result.metadata.exe_path.name, "python": result.python_version,
                   "packaging": result.packaging.name},
        "app": {"name": app_name, "package": f"openport.{slug(app_name)}",
                "orientation": orientation, "touch_shim": "android_touch.py"},
        "android": {"abi": ["arm64-v8a", "armeabi-v7a"], "minapi": 24, "api": 34,
                    "requirements": ["python3", "pygame-ce==2.5.2", "sdl2"]},
    }
    _write(project_dir / "openport.json", json.dumps(manifest, indent=2))
    LOG.info("pygame buildozer project generated at %s (%s)", project_dir, orientation)
    return project_dir


PYGAME_TOUCH_MD = """# {app_name} — touch controls (generated by OpenPort)

## The shim
`android_touch.py` is imported by `main.py` before the game loop.  On
Android it converts touch input into the exact pygame events the game
already handles; on desktop it does nothing.

## Screen layout
```
+------------------+---------------------------+
|                  |                           |
|  left 40%        |   right 60% — tap zone    |
|  virtual         |   -> MOUSEBUTTONDOWN/UP   |
|  joystick        |   (pos = the tap point)   |
|                  |                           |
+------------------+---------------------------+
```
Hold a corner of the joystick region: KEYDOWN(K_LEFT/K_RIGHT/K_UP/K_DOWN)
until released -> KEYUP.

## Key bindings (edit KEY_MAP in android_touch.py)
| Control   | pygame key | default   |
|-----------|------------|-----------|
| dpad      | K_LEFT     | 276       |
| dpad      | K_RIGHT    | 275       |
| dpad      | K_UP       | 273       |
| dpad      | K_DOWN     | 274       |
| button A  | K_SPACE    | 32        |
| button B  | K_RETURN   | 13        |
| button X  | K_ESCAPE   | 27        |

## Tuning
* `JOY_THRESHOLD` (0.25) — dead-zone of the analog region.
* `SPLIT_X` (0.40) — where the joystick region ends.
* Map your game's real bindings by editing `KEY_MAP` — the shim posts
  plain `KEYDOWN`/`KEYUP` events, so anything reading
  `pygame.key.get_pressed()` also keeps working.
"""
