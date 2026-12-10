"""Automatic APK build lane: aapt2 -> javac -> d8 -> zipalign -> apksigner.

No Gradle, no Maven, no network — every tool comes from the bundled
tools/ directory. Typical run time: seconds.

Each step returns a BuildStep result; on failure the pipeline stops and
reports the failing step with the captured tool output. Nothing here can
crash the process.
"""
from __future__ import annotations

import os
import zipfile

from . import util
from . import androidsdk


class BuildError(Exception):
    def __init__(self, step, result, hint=""):
        self.step = step
        self.result = result
        tail = result.tail(20) if result is not None else ""
        msg = f"step '{step}' failed"
        if tail:
            msg += f"\n{tail}"
        if hint:
            msg += f"\nhint: {hint}"
        super().__init__(msg)


def ensure_keystore(tc, kit_root):
    """Generate the signing keystore once per install. Returns path or None."""
    ks_dir = os.path.join(kit_root, "keystore")
    ks = os.path.join(ks_dir, "openport-release.keystore")
    try:
        os.makedirs(ks_dir, exist_ok=True)
        if os.path.isfile(ks) and os.path.getsize(ks) > 500:
            return ks
        r = util.run([tc.keytool, "-genkeypair",
                      "-keystore", ks,
                      "-alias", "openport",
                      "-keyalg", "RSA", "-keysize", "2048",
                      "-validity", "10950",
                      "-storepass", "openport", "-keypass", "openport",
                      "-dname", "CN=OpenPort, OU=PortedApps, O=OpenPort, C=US",
                      ], cwd=ks_dir, timeout=120)
        if r.ok and os.path.isfile(ks):
            return ks
        util.error("keytool failed: " + r.tail())
    except Exception:
        util.error_details("keystore generation failed")
    return None


def build_apk(project_dir, tc=None, progress=None):
    """Build <project_dir>/app-release.apk. Returns result dict.

    progress: optional callable(step_name) for UI updates.
    """
    def step(name):
        if progress:
            try:
                progress(name)
            except Exception:
                pass

    tc = tc or androidsdk.locate()
    if not tc.ok:
        raise BuildError("toolchain", None,
                         "; ".join(tc.missing) or "toolchain missing")

    kit_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    main = os.path.join(project_dir, "app", "src", "main")
    res = os.path.join(main, "res")
    assets = os.path.join(main, "assets")
    manifest = os.path.join(main, "AndroidManifest.xml")
    java_src = os.path.join(main, "java")
    build = os.path.join(project_dir, "app", "build", "openport")
    gen = os.path.join(build, "gen")
    classes = os.path.join(build, "classes")
    dex = os.path.join(build, "dex")
    for d in (build, gen, classes, dex):
        os.makedirs(d, exist_ok=True)

    if not os.path.isfile(manifest):
        raise BuildError("input", None,
                         f"missing {manifest} — generate the project first")

    # 1. compile resources
    step("compile resources (aapt2)")
    compiled = os.path.join(build, "compiled.zip")
    r = util.run([tc.aapt2, "compile", "--dir", res, "-o", compiled],
                 cwd=project_dir, timeout=300)
    if not r.ok or not os.path.isfile(compiled):
        raise BuildError("aapt2 compile", r)
    if r.err and "error" in r.err.lower():
        raise BuildError("aapt2 compile", r)

    # 2. link resources + manifest -> base apk + R.java
    step("link resources and manifest (aapt2)")
    base_apk = os.path.join(build, "app-base.apk")
    link = [tc.aapt2, "link",
            "-o", base_apk,
            "-I", tc.android_jar,
            "--manifest", manifest,
            "-A", assets,
            "--java", gen,
            "--min-sdk-version", "24",
            "--target-sdk-version", "34",
            "--version-code", "1",
            "--version-name", "1.0",
            "--auto-add-overlay",
            compiled]
    r = util.run(link, cwd=project_dir, timeout=300)
    if not r.ok or not os.path.isfile(base_apk):
        raise BuildError("aapt2 link", r)
    if r.err and "error" in r.err.lower():
        raise BuildError("aapt2 link", r)

    # 3. compile java
    step("compile Java (javac)")
    java_files = []
    for root_dir, _dirs, files in os.walk(gen):
        for f in files:
            if f.endswith(".java"):
                java_files.append(os.path.join(root_dir, f))
    for root_dir, _dirs, files in os.walk(java_src):
        for f in files:
            if f.endswith(".java"):
                java_files.append(os.path.join(root_dir, f))
    if not java_files:
        raise BuildError("javac", None, "no .java sources found")
    javac_cmd = [tc.javac,
                 "-source", "1.8", "-target", "1.8",
                 "-bootclasspath", tc.android_jar,
                 "-classpath", tc.android_jar,
                 "-d", classes,
                 "-encoding", "UTF-8",
                 "-nowarn"] + java_files
    r = util.run(javac_cmd, cwd=project_dir, timeout=300)
    if not r.ok:
        raise BuildError("javac", r)

    # 4. dex (d8)
    step("dex bytecode (d8)")
    class_files = []
    for root_dir, _dirs, files in os.walk(classes):
        for f in files:
            if f.endswith(".class"):
                class_files.append(os.path.join(root_dir, f))
    if not class_files:
        raise BuildError("d8", None, "no .class files produced by javac")
    d8_out = os.path.join(build, "dexout")
    os.makedirs(d8_out, exist_ok=True)
    r = util.run([tc.java, "-cp", tc.d8_jar, "com.android.tools.r8.D8",
                  "--release", "--lib", tc.android_jar,
                  "--min-api", "24",
                  "--output", d8_out] + class_files,
                 cwd=project_dir, timeout=600)
    classes_dex = os.path.join(d8_out, "classes.dex")
    if not r.ok or not os.path.isfile(classes_dex):
        raise BuildError("d8", r)

    # 5. pack classes.dex into the apk (preserving entry compression)
    step("pack APK")
    packed = os.path.join(build, "app-packed.apk")
    try:
        with zipfile.ZipFile(base_apk, "r") as zin, \
                zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                zi = zipfile.ZipInfo(item.filename, date_time=item.date_time)
                zi.compress_type = item.compress_type
                zi.external_attr = item.external_attr
                zout.writestr(zi, data)
            zi = zipfile.ZipInfo("classes.dex")
            zi.compress_type = zipfile.ZIP_DEFLATED
            with open(classes_dex, "rb") as f:
                zout.writestr(zi, f.read())
    except Exception as e:
        raise BuildError("pack", None, f"zip repack failed: {e}")

    # 6. zipalign
    step("align APK (zipalign)")
    aligned = os.path.join(build, "app-aligned.apk")
    r = util.run([tc.zipalign, "-f", "-p", "4", packed, aligned],
                 cwd=project_dir, timeout=120)
    if not r.ok or not os.path.isfile(aligned):
        raise BuildError("zipalign", r)

    # 7. sign
    step("sign APK (apksigner)")
    ks = ensure_keystore(tc, kit_root)
    if not ks:
        raise BuildError("keystore", None,
                         "could not generate signing keystore — see log")
    final_apk = os.path.join(project_dir, "app-release.apk")
    r = util.run([tc.java, "-jar", tc.apksigner_jar, "sign",
                  "--ks", ks,
                  "--ks-pass", "pass:openport",
                  "--key-pass", "pass:openport",
                  "--ks-key-alias", "openport",
                  "--out", final_apk,
                  aligned],
                 cwd=project_dir, timeout=300)
    if not r.ok or not os.path.isfile(final_apk):
        raise BuildError("apksigner sign", r)

    # 8. verify
    step("verify signature (apksigner)")
    r = util.run([tc.java, "-jar", tc.apksigner_jar, "verify",
                  "--print-certs", final_apk],
                 cwd=project_dir, timeout=120)
    if not r.ok:
        raise BuildError("apksigner verify", r)

    info = {}
    try:
        r = util.run([tc.aapt2, "dump", "badging", final_apk],
                     cwd=project_dir, timeout=60)
        for line in (r.out or "").splitlines():
            if line.startswith("package:") or line.startswith("application-label:"):
                info[line.split(":")[0]] = line.split(":", 1)[1].strip()
            if line.startswith("launchable-activity:"):
                info["launchable-activity"] = line.split("name='")[1].split("'")[0]
    except Exception:
        pass

    size = os.path.getsize(final_apk)
    util.info(f"built {final_apk} ({util.human_size(size)})")
    return {"apk": final_apk, "size": size, "info": info,
            "keystore": ks, "steps": 8}
