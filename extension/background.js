// Chrome 也会给后台新开的标签填入 lastAccessed。首次激活前先跳过它。
const unseenKey = id => `unseen:${id}`;
const clearUnseen = id => chrome.storage.session.remove(unseenKey(id));

chrome.tabs.onCreated.addListener(tab => {
  if (!tab.active) chrome.storage.session.set({ [unseenKey(tab.id)]: true });
});
chrome.tabs.onActivated.addListener(({ tabId }) => clearUnseen(tabId));
chrome.tabs.onRemoved.addListener(clearUnseen);

async function toggleLastTab(windowId) {
  const scope = windowId == null ? { currentWindow: true } : { windowId };
  const tabs = await chrome.tabs.query({ ...scope, active: false });
  if (!tabs.length) return;

  const unseen = await chrome.storage.session.get(tabs.map(tab => unseenKey(tab.id)));
  let previous;
  for (const tab of tabs) {
    if (!unseen[unseenKey(tab.id)] && tab.lastAccessed > (previous?.lastAccessed ?? 0)) {
      previous = tab;
    }
  }
  if (previous) {
    await chrome.tabs.update(previous.id, { active: true });
  }
}

// 连按时等前一次切换完成，再读取当前窗口的激活状态。
let pending = Promise.resolve();
chrome.commands.onCommand.addListener((command, tab) => {
  if (command !== "toggle-last-tab") return;
  pending = pending
    .then(() => toggleLastTab(tab?.windowId))
    .catch(error => console.warn("ChMe could not switch tabs", error));
});
