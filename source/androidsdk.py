"""Locate and validate the bundled Android build toolchain.

The OpenPort ZIP ships with tools/ fully set up:
    tools/jdk/                 Temurin JDK 17 (java, javac, keytool)
    tools/android-sdk/build-tools/35.0.0/{aapt2,zipalign,lib/d8.jar,...}
    tools/android-sdk/platforms/android-35/android.jar
    tools/android-sdk/platform-tools/adb

Resolution order for the tools root:
  1. $OPENPORT_TOOLS
  2. <kit root>/tools   (../.. from this package when installed as the ZIP)
  3. ~/openport-tools

On Linux dev machines, system java/keytool are accepted as fallback.
"""
from __future__ import annotations

import os
import shutil

from . import util

BUILD_TOOLS_VER = "35.0.0"
PLATFORM_VER = "android-35"


class Toolchain(object):
    def __init__(self):
        self.root = ""            # tools root
        self.aapt2 = ""
        self.zipalign = ""
        self.d8_jar = ""
        self.apksigner_jar = ""
        self.android_jar = ""
        self.java = ""
        self.javac = ""
        self.keytool = ""
        self.adb = ""
        self.missing = []
        self.notes = []

    @property
    def ok(self):
        return not self.missing


def _kit_root():
    """Directory containing the openport package (ZIP layout)."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _candidate_roots():
    roots = []
    env = os.environ.get("OPENPORT_TOOLS")
    if env:
        roots.append(env)
    # kit layout: <kit>/openport/ (package) sits next to <kit>/tools/
    roots.append(os.path.join(_kit_root(), "tools"))
    roots.append(os.path.join(os.path.expanduser("~"), "openport-tools"))
    return roots


def _first_dir(path):
    return os.path.isdir(path)


def locate() -> Toolchain:
    """Find the toolchain; NEVER raises. Returns Toolchain with .ok flag."""
    t = Toolchain()
    try:
        for root in _candidate_roots():
            if not root or not _first_dir(root):
                continue
            sdk = os.path.join(root, "android-sdk")
            jdk = os.path.join(root, "jdk")
            bt = os.path.join(sdk, "build-tools", BUILD_TOOLS_VER)
            plat = os.path.join(sdk, "platforms", PLATFORM_VER)

            aapt2 = os.path.join(bt, "aapt2.exe" if util.IS_WINDOWS else "aapt2")
            zipalign = os.path.join(bt, "zipalign.exe" if util.IS_WINDOWS else "zipalign")
            d8 = os.path.join(bt, "lib", "d8.jar")
            apksigner = os.path.join(bt, "lib", "apksigner.jar")
            android_jar = os.path.join(plat, "android.jar")

            java = os.path.join(jdk, "bin",
                                "java.exe" if util.IS_WINDOWS else "java")
            javac = os.path.join(jdk, "bin",
                                 "javac.exe" if util.IS_WINDOWS else "javac")
            keytool = os.path.join(jdk, "bin",
                                   "keytool.exe" if util.IS_WINDOWS else "keytool")

            have_core = (os.path.isfile(aapt2) and os.path.isfile(zipalign) and
                         os.path.isfile(d8) and os.path.isfile(apksigner) and
                         os.path.isfile(android_jar))
            if not have_core:
                continue

            t.root = root
            t.aapt2, t.zipalign = aapt2, zipalign
            t.d8_jar, t.apksigner_jar = d8, apksigner
            t.android_jar = android_jar

            # JDK: bundled first, then system
            if os.path.isfile(java) and os.path.isfile(javac):
                t.java, t.javac, t.keytool = java, javac, keytool
                t.notes.append("JDK: bundled (tools/jdk)")
            else:
                t.java = shutil.which("java") or ""
                t.javac = shutil.which("javac") or ""
                t.keytool = shutil.which("keytool") or ""
                if not (t.java and t.javac and t.keytool):
                    t.missing.append(
                        "JDK not found: tools/jdk is missing/invalid and no "
                        "system java/javac/keytool on PATH")
                    return t
                t.notes.append("JDK: system (PATH)")
            # adb optional
            adb = os.path.join(sdk, "platform-tools",
                               "adb.exe" if util.IS_WINDOWS else "adb")
            if os.path.isfile(adb):
                t.adb = adb
            else:
                which = shutil.which("adb")
                if which:
                    t.adb = which
            util.debug(f"toolchain root={root} adb={'yes' if t.adb else 'no'}")
            return t

        t.missing.append(
            "Bundled build tools not found. Expected tools/android-sdk with "
            "build-tools 35.0.0, platforms/android-35 — re-download the "
            "OpenPort ZIP (it ships with everything).")
    except Exception as e:
        t.missing.append(f"toolchain locate failed: {e}")
    return t
