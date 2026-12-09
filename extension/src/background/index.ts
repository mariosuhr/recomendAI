import { profileFromUrl } from '../collection/paths';
import { CollectionError } from '../collection/types';
import { onCollectionAlarm, onCollectorTabRemoved } from './collection';
import { DASHBOARD_URL, dispatch } from './dispatch';

chrome.runtime.onMessage.addListener((msg: unknown, sender, respond) => {
  void dispatch(msg, sender).then(
    (data) => respond({ ok: true, data }),
    (error: unknown) => respond({ ok: false, code: error instanceof CollectionError ? error.message : 'COLLECTION_FAILED' }),
  );
  return true;
});
chrome.action.onClicked.addListener((tab) => {
  const name = tab.url ? profileFromUrl(tab.url) : null;
  void chrome.tabs.create({ url: DASHBOARD_URL + (name ? `?profile=${encodeURIComponent(name)}` : '') });
});

chrome.tabs.onRemoved.addListener(onCollectorTabRemoved);
chrome.alarms.onAlarm.addListener(onCollectionAlarm);
