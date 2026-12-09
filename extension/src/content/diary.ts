import { parseLatestDiary } from '../collection/parser';
import { BASE } from '../collection/paths';

export async function updateLatestDiary(profile: string, currentDiary?: Document): Promise<void> {
  try {
    const context = await chrome.runtime.sendMessage({ type: 'DIARY_CONTEXT', profile });
    if (!context?.ok || !context.data?.jobId) return;

    let diary = currentDiary;
    if (!diary) {
      const response = await fetch(`${BASE}/${profile}/diary/`, {
        credentials: 'omit', redirect: 'error', signal: AbortSignal.timeout(8000),
      });
      if (!response.ok) return;
      diary = new DOMParser().parseFromString(await response.text(), 'text/html');
    }
    const entry = parseLatestDiary(diary, profile);
    if (entry) await chrome.runtime.sendMessage({ type: 'LATEST_DIARY', profile, jobId: context.data.jobId, entry });
  } catch {
    // Diary information is optional. Keep the saved ranking if the page is unavailable.
  }
}
