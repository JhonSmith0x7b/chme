"""在独立的 Chrome for Testing 配置中检查快捷键绑定并模拟扩展命令。"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright


EXTENSION = Path(os.environ.get("CHME_EXTENSION", Path(__file__).resolve().parents[1] / "extension"))


class ToggleTest(unittest.TestCase):
    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        context = playwright.chromium.launch_persistent_context(
            profile.name, channel="chromium", headless=True,
            args=[f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}"],
        )
        self.addCleanup(context.close)
        workers = context.service_workers
        worker = workers[0] if workers else context.wait_for_event("serviceworker", timeout=5000)
        self.evaluate = worker.evaluate
        self.first = self.evaluate("async () => (await chrome.tabs.query({active: true}))[0]")

    def create(self, active=True):
        return self.evaluate('active => chrome.tabs.create({url: "about:blank", active})', active)

    def toggle(self, expected, count=1):
        active, switches = self.evaluate("""async ([windowId, count]) => {
            const [origin] = await chrome.tabs.query({windowId, active: true});
            const switches = [];
            const record = ({tabId}) => switches.push(tabId);
            chrome.tabs.onActivated.addListener(record);
            for (let i = 0; i < count; i++) {
                chrome.commands.onCommand.dispatch("toggle-last-tab", origin);
            }
            await pending;
            const [current] = await chrome.tabs.query({windowId, active: true});
            chrome.tabs.onActivated.removeListener(record);
            return [current.id, switches];
        }""", [self.first["windowId"], count])
        self.assertEqual(active, expected["id"])
        if count > 1:
            self.assertEqual(len(switches), count)
            self.assertEqual(len(set(switches)), 2)

    def test_toggle(self):
        command, = self.evaluate("() => chrome.commands.getAll()")
        self.assertEqual(command["name"], "toggle-last-tab")
        if sys.platform == "darwin":
            self.assertEqual(command["shortcut"], "⌃Q")

        self.toggle(self.first)
        unopened = self.create(active=False)
        self.toggle(self.first)
        self.evaluate("id => chrome.tabs.remove(id)", unopened["id"])
        second = self.create()
        third = self.create()
        background = self.create(active=False)
        self.toggle(second)
        self.toggle(third)
        self.toggle(second, count=21)
        self.toggle(second, count=20)

        self.evaluate("id => chrome.tabs.remove(id)", third["id"])
        self.toggle(self.first)
        self.evaluate("id => chrome.tabs.update(id, {active: true})", background["id"])
        self.toggle(self.first)
        self.toggle(background)

        other = self.evaluate('() => chrome.windows.create({url: "about:blank"})')
        self.toggle(self.first)
        tabs = self.evaluate("windowId => chrome.tabs.query({windowId, active: true})", other["id"])
        self.assertEqual(tabs[0]["id"], other["tabs"][0]["id"])


if __name__ == "__main__":
    unittest.main()
