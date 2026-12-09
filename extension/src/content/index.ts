import { CollectionError } from '../collection/types';
import { isChallenge, parsePage } from '../collection/parser';
import { mountProfilePanel } from './profile-panel';
import { updateLatestDiary } from './diary';

mountProfilePanel();
let panelTimer: ReturnType<typeof setTimeout> | undefined;
new MutationObserver(() => {
  clearTimeout(panelTimer);
  panelTimer = setTimeout(() => mountProfilePanel(), 200);
}).observe(document.body, { childList: true, subtree: true });

let reading = false;
async function read() {
  if (reading) return;
  reading = true;
  try {
    const response = await chrome.runtime.sendMessage({ type: 'CONTEXT' });
    if (!response?.ok || !response.data) return;
    const { jobId, username } = response.data as { jobId: string; username: string };
    let lastCode = 'SOURCE_LAYOUT_CHANGED';
    const deadline = Date.now() + 15_000;
    do {
      if (isChallenge(document)) {
        await chrome.runtime.sendMessage({ type: 'BLOCKED', jobId });
        return;
      }
      try {
        const page = parsePage(document, location.href, username);
        await chrome.runtime.sendMessage({ type: 'PAGE', jobId, page });
        return;
      } catch (error) {
        lastCode = error instanceof CollectionError ? error.message : 'SOURCE_LAYOUT_CHANGED';
        if (['SOURCE_PRIVATE_DATA', 'SOURCE_LIMIT_EXCEEDED', 'UNSAFE_PAGE'].includes(lastCode)) break;
      }
      await new Promise((resolve) => setTimeout(resolve, 400));
    } while (Date.now() < deadline);
    await chrome.runtime.sendMessage({ type: 'PAGE_ERROR', jobId, code: lastCode });
  } catch {
    // Extension reload or tab closure is handled by the coordinator. Do not log
    // page HTML, identifiers, or the member's history to the site's console.
  } finally { reading = false; }
}
chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (sender.id === chrome.runtime.id && message?.type === 'READ_PAGE') {
    respond({ received: true, url: location.href });
    if (message.path === location.pathname) void read();
  }
});
void read();

const diaryProfile = location.pathname.match(/^\/([a-z0-9_]{1,40})\/diary\/$/i)?.[1]?.toLowerCase();
if (diaryProfile && !isChallenge(document)) void updateLatestDiary(diaryProfile, document);
