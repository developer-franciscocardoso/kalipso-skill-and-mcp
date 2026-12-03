"""Build an isolated scanner test fixture, never the Kalipso application."""
from pathlib import Path
import zipfile

import runtime
from setup_emulator import acquire, extract


JDK_URL = (
    "https://github.com/adoptium/temurin21-binaries/releases/download/"
    "jdk-21.0.13.1%2B2/"
    "OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip"
)
JDK_HASH = "bbebea1469996b276683c9299c227b294f85c847039c82633218186a4ad4fbf2"
BUILD_URL = ("https://dl.google.com/android/repository/"
             "build-tools_r35_windows.zip")
BUILD_HASH = "af059bb67cf7786f45ee0db85e2d24985df1b4b6"


def main() -> None:
    jdk = runtime.LAB / "jdk"
    build = runtime.LAB / "build-tools"
    if not list(jdk.glob("*/bin/javac.exe")):
        extract(acquire(JDK_URL, JDK_HASH), jdk)
    if not list(build.glob("*/lib/d8.jar")):
        extract(acquire(BUILD_URL, BUILD_HASH), build)
    java = next(jdk.glob("*/bin/java.exe"))
    compiler = java.with_name("javac.exe")
    tools = next(build.glob("*/lib/d8.jar")).parent.parent
    platform = runtime.SDK / "platforms/android-33/android.jar"
    source = Path(__file__).parent / "fixtures/scanner-probe"
    output = runtime.LAB / "probe"
    classes = output / "classes"
    dex = output / "dex"
    classes.mkdir(parents=True, exist_ok=True)
    dex.mkdir(parents=True, exist_ok=True)
    runtime.run([str(compiler), "--release", "8", "-classpath", str(platform),
                 "-d", str(classes), str(source / "MainActivity.java")], 60)
    runtime.run([str(java), "-cp", str(tools / "lib/d8.jar"),
                 "com.android.tools.r8.D8", "--min-api", "26",
                 "--lib", str(platform), "--output", str(dex),
                 *map(str, classes.rglob("*.class"))], 60)
    unsigned = output / "unsigned.apk"
    runtime.run([str(tools / "aapt2.exe"), "link", "--manifest",
                 str(source / "AndroidManifest.xml"), "-I", str(platform),
                 "-o", str(unsigned)], 60)
    with zipfile.ZipFile(unsigned, "a") as archive:
        archive.write(dex / "classes.dex", "classes.dex")
    key = output / "test-only.keystore"
    if not key.exists():
        runtime.run([str(java.with_name("keytool.exe")), "-genkeypair",
                     "-keystore", str(key), "-storepass", "testonly",
                     "-keypass", "testonly", "-alias", "probe", "-keyalg",
                     "RSA", "-validity", "3650", "-dname", "CN=Test Only"], 60)
    apk = output / "scanner-probe.apk"
    runtime.run([str(java), "-jar", str(tools / "lib/apksigner.jar"), "sign",
                 "--ks", str(key), "--ks-pass", "pass:testonly",
                 "--out", str(apk), str(unsigned)], 60)
    runtime.run([str(java), "-jar", str(tools / "lib/apksigner.jar"),
                 "verify", str(apk)], 60)
    print(apk, flush=True)


if __name__ == "__main__":
    main()
