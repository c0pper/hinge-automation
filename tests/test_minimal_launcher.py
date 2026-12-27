from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
LAUNCHER_DIR = REPO_DIR / "docker" / "emulator" / "minimal-launcher"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


class MinimalLauncherSourceTests(unittest.TestCase):
    def test_manifest_declares_exported_home_activity(self):
        root = ET.parse(LAUNCHER_DIR / "AndroidManifest.xml").getroot()
        self.assertEqual(root.attrib["package"], "com.hingeauto.minimallauncher")
        app = root.find("application")
        self.assertIsNotNone(app)
        activity = app.find("activity")
        self.assertIsNotNone(activity)
        self.assertEqual(activity.attrib[f"{ANDROID_NS}name"], ".LauncherActivity")
        self.assertEqual(activity.attrib[f"{ANDROID_NS}exported"], "true")
        filters = activity.findall("intent-filter")
        self.assertEqual(len(filters), 1)
        actions = [node.attrib[f"{ANDROID_NS}name"] for node in filters[0].findall("action")]
        categories = [node.attrib[f"{ANDROID_NS}name"] for node in filters[0].findall("category")]
        self.assertEqual(actions, ["android.intent.action.MAIN"])
        self.assertIn("android.intent.category.HOME", categories)
        self.assertIn("android.intent.category.DEFAULT", categories)
        # No unexpected permissions or services/background components.
        self.assertEqual(root.findall("uses-permission"), [])
        self.assertEqual(app.findall("service"), [])
        self.assertEqual(app.findall("receiver"), [])

    def test_launcher_activity_has_no_background_work(self):
        source = (
            LAUNCHER_DIR
            / "src"
            / "com"
            / "hingeauto"
            / "minimallauncher"
            / "LauncherActivity.java"
        ).read_text(encoding="utf-8")
        self.assertIn("extends Activity", source)
        for forbidden in (
            "Service",
            "BroadcastReceiver",
            "startService",
            "startForegroundService",
            "WebView",
            "INTERNET",
        ):
            self.assertNotIn(forbidden, source)
        self.assertNotIn("setContentView", source)

    def test_dockerfile_builds_and_bundles_launcher_apk(self):
        dockerfile = (REPO_DIR / "docker" / "emulator" / "Dockerfile").read_text(
            encoding="utf-8"
        )
        self.assertIn("COPY minimal-launcher /tmp/minimal-launcher", dockerfile)
        self.assertIn(
            "/tmp/minimal-launcher/build.sh /usr/local/share/hinge-minimal-launcher.apk",
            dockerfile,
        )
        self.assertIn("build-tools;36.0.0", dockerfile)
        self.assertIn("platforms;android-36", dockerfile)
        build_script = (LAUNCHER_DIR / "build.sh").read_text(encoding="utf-8")
        self.assertIn("--manifest", build_script)
        self.assertIn("apksigner", build_script)


if __name__ == "__main__":
    unittest.main()
