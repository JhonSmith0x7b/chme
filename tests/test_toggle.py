"""在独立的 Chrome for Testing 配置中检查快捷键绑定并模拟扩展命令。"""

import os
import sys
import tempfile
import time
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
        self.context = context
        workers = context.service_workers
        worker = workers[0] if workers else context.wait_for_event("serviceworker", timeout=15000)
        self.evaluate = worker.evaluate
        self.first = self.evaluate("async () => (await chrome.tabs.query({active: true}))[0]")

    def create(self, active=True):
        return self.evaluate('active => chrome.tabs.create({url: "about:blank", active})', active)

    def toggle(self, expected, count=1):
        # One physical gesture on a page without Ctrl events. Model a 650 ms
        # initial repeat delay and then 20 Hz, with a quiet gap between gestures.
        active, switches = self.evaluate("""async ([windowId, count]) => {
            const [origin] = await chrome.tabs.query({windowId, active: true});
            const switches = [];
            const record = ({tabId}) => switches.push(tabId);
            chrome.tabs.onActivated.addListener(record);
            const now = Date.now;
            globalThis.gestureTime = (globalThis.gestureTime || now()) + 2000;
            Date.now = () => gestureTime;
            try {
                for (let i = 0; i < count; i++) {
                    if (i) gestureTime += i === 1 ? 650 : 50;
                    chrome.commands.onCommand.dispatch("toggle-last-tab", origin);
                }
                await pending;
            } finally {
                Date.now = now;
                chrome.tabs.onActivated.removeListener(record);
            }
            const [current] = await chrome.tabs.query({windowId, active: true});
            return [current.id, switches];
        }""", [self.first["windowId"], count])
        self.assertEqual(active, expected["id"])
        if count > 1:
            self.assertEqual(switches, [expected["id"]])

    def test_toggle(self):
        commands = {cmd["name"]: cmd["shortcut"] for cmd in self.evaluate("() => chrome.commands.getAll()")}
        self.assertEqual(set(commands), {"toggle-last-tab", "cycle-backward"})
        if sys.platform == "darwin":
            self.assertEqual(commands["toggle-last-tab"], "⌃Q")
            self.assertIn("⌃", commands["cycle-backward"])
            self.assertIn("⇧", commands["cycle-backward"])

        self.toggle(self.first)
        unopened = self.create(active=False)
        self.toggle(self.first)
        self.evaluate("id => chrome.tabs.remove(id)", unopened["id"])
        second = self.create()
        third = self.create()
        background = self.create(active=False)
        self.toggle(second)
        self.toggle(third)
        self.toggle(second, count=61)
        self.toggle(third, count=60)
        self.toggle(second)

        self.evaluate("id => chrome.tabs.remove(id)", third["id"])
        self.toggle(self.first)
        self.evaluate("id => chrome.tabs.update(id, {active: true})", background["id"])
        self.toggle(self.first)
        self.toggle(background)

        other = self.evaluate('() => chrome.windows.create({url: "about:blank"})')
        self.toggle(self.first)
        tabs = self.evaluate("windowId => chrome.tabs.query({windowId, active: true})", other["id"])
        self.assertEqual(tabs[0]["id"], other["tabs"][0]["id"])

    def pages(self):
        self.context.route("https://*.test/**", lambda route: route.fulfill(
            content_type="text/html",
            body="<title>" + route.request.url.split("/")[2] + "</title><input>",
        ))
        pages = [self.context.pages[0], self.context.new_page(), self.context.new_page()]
        for page, name in zip(pages, ["first", "second", "third"]):
            page.bring_to_front()
            page.goto(f"https://{name}.test/")
        return pages

    def command(self, reverse=False):
        # Chrome consumes Q keydown. Dispatch its extension command, while
        # Control, Q keyup and Escape are real events in the focused page.
        return self.evaluate("""async reverse => {
            const [origin] = await chrome.tabs.query({active: true, currentWindow: true});
            chrome.commands.onCommand.dispatch(reverse ? "cycle-backward" : "toggle-last-tab", origin);
            await pending;
            return picker?.tabs[picker.index]?.title;
        }""", reverse)

    def assert_active(self, title):
        end = time.monotonic() + 3
        while True:
            current = self.evaluate("async () => (await chrome.tabs.query({active:true}))[0].title")
            if current == title or time.monotonic() > end:
                self.assertEqual(current, title)
                return
            time.sleep(0.025)

    def test_held_without_modifier_and_new_shortcuts(self):
        _, second, third = self.pages()
        target = self.evaluate("async () => (await chrome.tabs.query({title:'third.test'}))[0]")
        # Starting outside the page must not arm a new picker on the page
        # that receives the remaining OS repeats.
        blank = self.create()
        self.toggle(target, count=61)
        self.assertIsNone(self.evaluate("picker?.index"))
        self.evaluate("id => chrome.tabs.remove(id)", blank["id"])
        # A real Ctrl press must bypass the fallback guard immediately.
        for origin, expected in [(third, "second.test"), (second, "third.test")] * 5:
            origin.keyboard.down("Control")
            self.assertEqual(self.command(), expected)
            origin.keyboard.up("q")
            origin.keyboard.up("Control")
            self.assert_active(expected)

    def test_foreground_hold_without_worker_timer(self):
        _, _, third = self.pages()
        # Eliminate the fallback so a throttled worker cannot mask a missing
        # page timer. Check the protocol, not a machine-dependent time bound.
        self.evaluate("""() => {
            const accept = acceptPress;
            acceptPress = (session, result) => {
                accept(session, result);
                clearTimeout(session.holdBackup);
            };
            globalThis.due = [];
            chrome.runtime.onMessage.addListener(message => {
                if (message.type === "hold-due") due.push(message.token);
            });
        }""")
        third.keyboard.down("Control")
        self.command()
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=2000)
        self.assertEqual(self.evaluate("due"), [self.evaluate("picker.token")])
        third.keyboard.press("Escape")
        third.keyboard.up("Control")
        panel.wait_for(state="detached", timeout=2000)
        self.assert_active("third.test")

        # Release before the deadline. No delayed notification should survive.
        third.keyboard.down("Control")
        self.command()
        third.keyboard.up("Control")
        self.assert_active("second.test")
        time.sleep(0.3)
        self.assertEqual(self.evaluate("due.length"), 1)
        self.assertEqual(panel.count(), 0)

    def test_hold_backup_and_late_foreground_notification(self):
        _, _, third = self.pages()
        self.evaluate("""() => {
            const send = chrome.tabs.sendMessage.bind(chrome.tabs);
            globalThis.shows = 0;
            chrome.tabs.sendMessage = (id, message, options) => {
                if (message.type === "show") shows++;
                if (message.type === "press") message.showAt += 1500;
                return send(id, message, options);
            };
        }""")
        third.keyboard.down("Control")
        self.command()
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=1400)
        self.assertEqual(self.evaluate("""async () => {
            chrome.runtime.onMessage.dispatch(
                {type:"hold-due", token:picker.token}, {tab:{id:picker.origin}});
            await pending;
            return shows;
        }"""), 1)
        third.keyboard.up("Control")
        self.assert_active("second.test")

    def test_control_down_before_focus(self):
        _, second, third = self.pages()
        # The focused document gets the command and release, but no Ctrl down.
        for origin, expected in [(third, "second.test"), (second, "third.test")] * 3:
            self.assertEqual(self.command(), expected)
            panel = origin.locator("[data-chme-switcher]")
            panel.wait_for(timeout=2000)
            self.assert_active(origin.evaluate("document.title"))
            origin.keyboard.up("Control")
            self.assert_active(expected)
            panel.wait_for(state="detached", timeout=2000)

    def test_tap_ends_before_command_dispatch(self):
        _, second, third = self.pages()
        for origin, expected, delay in [(third, "second.test", 0.01), (second, "third.test", 0.15)]:
            # The background worker can wake after both keys are already up.
            origin.keyboard.down("Control")
            origin.keyboard.up("q")
            origin.keyboard.up("Control")
            time.sleep(delay)
            self.command()
            time.sleep(0.25)
            self.assertEqual(origin.locator("[data-chme-switcher]").count(), 0)
            self.assertIsNone(self.evaluate("picker?.token"))
            self.assert_active(expected)

    def test_late_show_after_cancel_is_ignored(self):
        _, _, third = self.pages()
        third.keyboard.down("Control")
        self.command()
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=2000)
        gesture = self.evaluate("() => ({origin: picker.origin, token: picker.token})")
        third.keyboard.press("Escape")
        third.keyboard.up("Control")
        panel.wait_for(state="detached", timeout=2000)
        self.evaluate("""async ({origin, token}) => {
            await pending;
            await chrome.tabs.sendMessage(origin, {
                type: "show", token, index: 0, rows: [{id: origin, title: "late"}]
            }, {frameId: 0});
        }""", gesture)
        self.assertEqual(panel.count(), 0)
        self.assert_active("third.test")

    def test_missing_modifier_events_expire_without_another_key(self):
        _, _, third = self.pages()
        self.command()
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=2000)
        panel.wait_for(state="detached", timeout=2000)
        self.assert_active("third.test")
        self.assertIsNone(self.evaluate("picker?.token"))

    def test_missing_control_up_and_lost_dismiss(self):
        _, _, third = self.pages()
        third.keyboard.down("Control")
        self.command()
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=2000)
        # Drop the worker's dismiss message. The DOM must also expire locally.
        self.evaluate("""() => {
            const original = chrome.tabs.sendMessage;
            chrome.tabs.sendMessage = (...args) => args[1].type === "dismiss"
                ? Promise.resolve() : original.apply(chrome.tabs, args);
        }""")
        panel.wait_for(state="detached", timeout=6500)
        self.assertIsNone(self.evaluate("picker?.token"))
        third.keyboard.up("Control")
        self.assert_active("third.test")

    def test_q_up_confirms_release_when_ctrl_up_is_missing(self):
        _, _, third = self.pages()
        self.command()
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=2000)
        third.keyboard.up("q")
        self.assert_active("second.test")
        # The previous tab can stop producing animation frames once hidden.
        self.assertEqual(panel.count(), 0)
        self.assertIsNone(self.evaluate("picker?.token"))

    def test_fresh_hold_wins_over_a_recent_release(self):
        _, _, third = self.pages()
        third.keyboard.press("Control")
        third.keyboard.down("Control")
        self.command()
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=2000)
        third.keyboard.up("q")
        time.sleep(1.35)
        self.assertEqual(panel.count(), 1)
        self.assert_active("third.test")
        third.keyboard.up("Control")
        self.assert_active("second.test")

    def test_command_before_control_after_restricted_page(self):
        _, second, third = self.pages()
        for wait in (0.04, 0.24):
            third.bring_to_front()
            blank = self.create()
            self.command()
            self.assert_active("third.test")
            self.evaluate("id => chrome.tabs.remove(id)", blank["id"])
            time.sleep(wait)
            # Reproduce the opposite delivery order: the worker receives
            # the new Q command just before the destination sees Control.
            self.command()
            third.keyboard.down("Control")
            panel = third.locator("[data-chme-switcher]")
            panel.wait_for(timeout=2000)
            self.assert_active("third.test")
            third.keyboard.up("q")
            third.keyboard.up("Control")
            self.assert_active("second.test")
            panel.wait_for(state="detached", timeout=2000)

    def test_releasing_held_keys_after_fallback_never_switches_back(self):
        _, _, third = self.pages()
        self.create()
        self.command()
        self.assert_active("third.test")
        # Auto-repeats followed by the old gesture's keyup in the landing
        # document must not be mistaken for a fresh, independent tap.
        time.sleep(0.25)
        self.command()
        self.command()
        third.keyboard.up("Control")
        time.sleep(0.24)
        self.assert_active("third.test")
        self.assertIsNone(self.evaluate("picker?.index"))

    def test_tap_then_hold_on_the_other_page(self):
        _, second, third = self.pages()
        for start, landing in [(third, second), (second, third)]:
            start.bring_to_front()
            start.keyboard.down("Control")
            self.command()
            start.keyboard.up("q")
            start.keyboard.up("Control")
            self.assert_active(landing.evaluate("document.title"))
            # No manual tab selection or click in between the two gestures.
            landing.keyboard.down("Control")
            self.assertEqual(self.command(), start.evaluate("document.title"))
            panel = landing.locator("[data-chme-switcher]")
            panel.wait_for(timeout=2000)
            self.assert_active(landing.evaluate("document.title"))
            landing.keyboard.up("q")
            landing.keyboard.up("Control")
            self.assert_active(start.evaluate("document.title"))
            panel.wait_for(state="detached", timeout=2000)

    def test_focus_lags_behind_activation(self):
        _, second, third = self.pages()
        third.keyboard.down("Control")
        self.command()
        third.keyboard.up("q")
        third.keyboard.up("Control")
        self.assert_active("second.test")
        # The landing document is loaded but cannot claim the shortcut
        # until focus reaches it. All retries belong to the same press.
        self.evaluate("""() => {
            const original = chrome.tabs.sendMessage;
            globalThis.attempts = [];
            chrome.tabs.sendMessage = (...args) => {
                if (args[1].type === "press") {
                    attempts.push(args[1].token);
                    if (attempts.length <= 2) return Promise.resolve(undefined);
                }
                return original.apply(chrome.tabs, args);
            };
        }""")
        self.assertEqual(self.command(), "third.test")
        second.locator("[data-chme-switcher]").wait_for(timeout=2000)
        self.assert_active("second.test")
        self.assertEqual(self.evaluate("[attempts.length, new Set(attempts).size]"), [3, 1])
        second.keyboard.up("Control")
        self.assert_active("third.test")

    def test_independent_taps_outside_normal_pages(self):
        second = self.create()
        self.command()
        self.assertEqual(self.evaluate("async () => (await chrome.tabs.query({active:true}))[0].id"),
                         self.first["id"])
        time.sleep(0.25)
        self.command()
        self.evaluate("() => new Promise(resolve => setTimeout(resolve, 220))")
        self.assertEqual(self.evaluate("async () => (await chrome.tabs.query({active:true}))[0].id"),
                         second["id"])

    def test_cycling_does_not_wait_for_more_frame_replies(self):
        _, _, third = self.pages()
        third.keyboard.down("Control")
        self.assertEqual(self.command(), "second.test")
        third.locator("[data-chme-switcher]").wait_for(timeout=2000)
        self.evaluate("""() => {
            const original = chrome.tabs.sendMessage;
            globalThis.pressCount = 0;
            chrome.tabs.sendMessage = (...args) => {
                if (args[1].type === "press") pressCount++;
                return original.apply(chrome.tabs, args);
            };
        }""")
        for expected in ["first.test", "third.test", "second.test"]:
            third.keyboard.up("q")
            self.assertEqual(self.command(), expected)
        self.assertEqual(self.evaluate("pressCount"), 0)
        third.keyboard.up("Control")
        self.assert_active("second.test")

    def test_switcher(self):
        first, second, third = self.pages()
        keys = third.keyboard
        panel = third.locator("[data-chme-switcher]")
        keys.down("Control")
        self.assertEqual(self.command(), "second.test")
        self.assertEqual(panel.count(), 0)
        keys.up("q")
        keys.up("Control")
        self.assert_active("second.test")
        third.bring_to_front()

        keys.down("Control")
        self.assertEqual(self.command(), "second.test")
        panel.wait_for(timeout=3000)
        self.assert_active("third.test")
        self.assertTrue(panel.evaluate("el => el.shadowRoot === null"))
        # A burst of OS-generated repeats must not change the selection.
        self.evaluate("""async () => {
            const [tab] = await chrome.tabs.query({active: true});
            for (let i = 0; i < 5; i++)
                chrome.commands.onCommand.dispatch("toggle-last-tab", tab);
            await pending;
        }""")
        self.assertEqual(self.evaluate("picker.index"), 1)
        keys.up("q")
        self.assertEqual(self.command(), "first.test")
        keys.up("q")
        self.assertEqual(self.command(), "third.test")  # Wrap
        keys.up("q")
        self.assertEqual(self.command(reverse=True), "first.test")
        self.assert_active("third.test")
        keys.up("q")
        keys.up("Control")
        self.assert_active("first.test")
        panel.wait_for(state="detached", timeout=3000)

        third.bring_to_front()
        keys.down("Control")
        self.command()
        keys.up("q")
        self.command()  # A second press opens the list immediately.
        keys.up("q")
        panel.wait_for(timeout=3000)
        keys.press("Escape")
        keys.up("Control")
        panel.wait_for(state="detached", timeout=3000)
        self.assert_active("third.test")

    def test_chrome_consumes_q_release(self):
        _, _, third = self.pages()
        third.keyboard.down("Control")
        self.assertEqual(self.command(), "second.test")
        third.locator("[data-chme-switcher]").wait_for(timeout=3000)
        # Even without Q keyup the new index must be available as soon as
        # each command is processed, including the very last one before Ctrl up.
        self.assertEqual(self.command(), "first.test")
        time.sleep(0.1)
        self.assertEqual(self.command(), "third.test")
        self.assertEqual(self.command(reverse=True), "first.test")
        third.keyboard.up("Control")
        self.assert_active("first.test")

    def assert_picker_row(self, cdp, title, position, total):
        # Read the closed shadow tree without changing the extension's isolation.
        def walk(node):
            yield node
            for child in node.get("children", []) + node.get("shadowRoots", []):
                yield from walk(child)

        def attrs(node):
            values = node.get("attributes", [])
            return dict(zip(values[::2], values[1::2]))

        def vertical_bounds(node):
            box = cdp.send("DOM.getBoxModel", {"backendNodeId": node["backendNodeId"]})
            ys = box["model"]["border"][1::2]
            return min(ys), max(ys)

        # The worker returns before the content script has painted the new index.
        deadline = time.monotonic() + 2
        expected = [(str(position), str(total))]
        while True:
            doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
            nodes = list(walk(doc["root"]))
            rows = [node for node in nodes if attrs(node).get("role") == "option"]
            selected = [row for row in rows if attrs(row).get("aria-selected") == "true"]
            actual = [(attrs(row).get("aria-posinset"), attrs(row).get("aria-setsize"))
                      for row in selected]
            if actual == expected or time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        self.assertEqual(actual, expected)
        self.assertLessEqual(len(rows), 11)
        for row in rows:
            labels = [node["nodeValue"] for node in walk(row)]
            if row is selected[0]:
                self.assertIn(title, labels)
            self.assertEqual("Current" in labels, attrs(row).get("aria-posinset") == "1")
        viewport = next(node for node in nodes if attrs(node).get("role") == "listbox")
        top, bottom = vertical_bounds(viewport)
        start, end = vertical_bounds(selected[0])
        height = cdp.send("Page.getLayoutMetrics")["cssVisualViewport"]["clientHeight"]
        self.assertTrue(max(top, 0) <= start < end <= min(bottom, height), (top, start, end, bottom))

    def test_many_tabs_and_frozen_order(self):
        _, _, third = self.pages()
        extra = []
        for index in range(12):
            page = self.context.new_page()
            page.goto(f"https://long-{index}.test/")
            extra.append(page)
        total = len(extra) + 3
        third.bring_to_front()
        third.set_viewport_size({"width": 375, "height": 480})
        cdp = self.context.new_cdp_session(third)
        third.keyboard.down("Control")
        self.assertEqual(self.command(reverse=True), "first.test")
        third.keyboard.up("q")
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=3000)
        self.assert_picker_row(cdp, "first.test", total, total)
        # Moving a tab and opening one in the background must not reorder this gesture.
        self.create(active=False)
        self.evaluate("async () => chrome.tabs.move(picker.tabs[1].id, { index: 0 })")
        self.assertEqual(self.command(), "third.test")
        third.keyboard.up("q")
        self.assert_picker_row(cdp, "third.test", 1, total)
        self.assertEqual(self.command(reverse=True), "first.test")
        third.keyboard.up("q")
        self.assert_picker_row(cdp, "first.test", total, total)
        self.assertEqual(self.command(reverse=True), "second.test")
        self.assertEqual(self.evaluate("picker.tabs.length"), total)
        self.assert_active("third.test")
        third.keyboard.up("q")
        self.assert_picker_row(cdp, "second.test", total - 1, total)
        # Removing the row immediately before the selection must keep its identity.
        extra[0].close()
        total -= 1
        self.assert_picker_row(cdp, "second.test", total - 1, total)
        # Walk through the middle of the list and back across recycled rows.
        for index in range(1, 7):
            self.assertEqual(self.command(reverse=True), f"long-{index}.test")
            third.keyboard.up("q")
        self.assert_picker_row(cdp, "long-6.test", total - 7, total)
        for index in range(5, 0, -1):
            self.assertEqual(self.command(), f"long-{index}.test")
            third.keyboard.up("q")
        self.assertEqual(self.command(), "second.test")
        third.keyboard.up("q")
        self.assert_picker_row(cdp, "second.test", total - 1, total)
        third.keyboard.up("Control")
        self.assert_active("second.test")

    def test_closed_selection_cancels(self):
        _, second, third = self.pages()
        third.keyboard.down("Control")
        self.command()
        third.keyboard.up("q")
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=3000)
        second.close()
        panel.wait_for(state="detached", timeout=3000)
        third.keyboard.up("Control")
        self.assert_active("third.test")

    def test_frame_and_cancel_on_tab_change(self):
        first, second, third = self.pages()
        third.evaluate("""() => {
            const frame = document.createElement('iframe');
            frame.src = 'https://frame.test/';
            document.body.append(frame);
        }""")
        third.frame_locator("iframe").locator("input").focus(timeout=3000)
        third.keyboard.down("Control")
        self.assertEqual(self.command(), "second.test")
        third.keyboard.up("q")
        panel = third.locator("[data-chme-switcher]")
        panel.wait_for(timeout=3000)
        first.bring_to_front()
        first.keyboard.up("Control")
        panel.wait_for(state="detached", timeout=3000)
        self.assert_active("first.test")


if __name__ == "__main__":
    unittest.main()
