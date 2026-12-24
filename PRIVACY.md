# ChMe privacy policy

ChMe lets you switch between recently used tabs in the current Chrome window. All processing takes place in your browser.

## Data used on your device

When you use the shortcut, ChMe checks tab and window identifiers, which tab is active, and when tabs were last active. It uses this information to order your open tabs. ChMe does not query Chrome's browsing history or read the contents of web pages or forms.

To skip background tabs you have not visited yet, ChMe temporarily marks their numeric tab IDs in Chrome's in-memory session storage. It removes a mark when you activate or close that tab. Chrome clears this storage when you restart the browser or disable or remove ChMe.

## Recent tabs overlay in version 0.2.0 and later

Version 0.1.1 does not access tab titles or URLs. Starting with version 0.2.0, the tabs permission gives ChMe access to open tab titles, URLs and icon information. ChMe uses these to show titles, host names and icons in the switcher. It looks up icons through Chrome's internal favicon service. ChMe does not save this list to disk. It discards the selection when you finish, cancel or leave the tab, or when the switcher times out.

On supported HTTP and HTTPS pages and their frames, a content script listens for the shortcut's key events, Escape and focus changes. This lets ChMe distinguish a tap from a hold and switch when you release Control. It does not log keystrokes, capture typed text or send a record of your activity anywhere.

Starting with version 0.2.3, if the current page has no listener when you use the shortcut, ChMe uses the activeTab and scripting permissions to load the same bundled script in that tab. This can happen on pages that were already open when the extension was updated.

## Data sharing

ChMe does not transmit information to the developer, analytics services or any other third party. It does not sell data, serve ads or sync these marks across devices.

## Contact

For questions about ChMe, use the developer contact on its Chrome Web Store listing.
