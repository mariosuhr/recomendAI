import { beforeEach, expect, it, vi } from 'vitest';
import { mountProfilePanel } from '../src/content/profile-panel';
import { profileFromUrl } from '../src/collection/paths';
beforeEach(() => {
 history.replaceState(null,'','/');
 document.body.innerHTML = '<main id="content"><div class="content-wrap"><section class="profile-header" data-person="fixture"><ul class="navlist"><li class="navitem -active" id="profile-native"><a class="navlink" href="#">Profile</a></li><li class="navitem" id="network"><a class="navlink" href="/fixture/following/">Network</a></li><li id="profile-search">Search</li></ul></section><div id="original" style="display:grid">Filmes favoritos</div></div></main>';
 vi.stubGlobal('chrome', { runtime: { getURL: (path:string)=>'chrome-extension://fixture/'+path, sendMessage:vi.fn() } });
});
it('usa o mesmo link e classes de Network e abre a seção no documento, sem nova aba', () => {
 mountProfilePanel(document,'https://letterboxd.com/fixture/');
 mountProfilePanel(document,'https://letterboxd.com/fixture/');
 expect(document.querySelectorAll('#recomendai-tab')).toHaveLength(1);
 const link=document.getElementById('recomendai-tab')!;
 expect(link.tagName).toBe('A');
 expect(link.className).toBe(document.querySelector('#network a')!.className);
 expect(link.getAttribute('style')).toBeNull();
 expect(document.getElementById('network')!.nextElementSibling!.querySelector('#recomendai-tab')).toBe(link);
 link.click();
 expect(document.getElementById('original')!.style.display).toBe('none');
 expect(document.getElementById('recomendai-view')!.hidden).toBe(false);
 expect(document.querySelector('#recomendai-view iframe')!.getAttribute('src')).toContain('embedded=1');
 expect(link.getAttribute('aria-current')).toBe('page');
 expect(chrome.runtime.sendMessage).toHaveBeenCalledExactlyOnceWith({ type: 'DIARY_CONTEXT', profile: 'fixture' });
});
it('restaura conteúdo e navegação quando sai da seção', () => {
 mountProfilePanel(document,'https://letterboxd.com/fixture/');
 document.getElementById('recomendai-tab')!.click();
 history.replaceState(null,'','/'); window.dispatchEvent(new PopStateEvent('popstate'));
 expect(document.getElementById('original')!.style.display).toBe('grid');
 expect(document.getElementById('profile-native')!.classList.contains('-active')).toBe(true);
 expect(document.getElementById('recomendai-view')!.hidden).toBe(true);
});
it('remove a seção e restaura a página ao sair do perfil',()=>{
 mountProfilePanel(document,'https://letterboxd.com/fixture/');
 document.getElementById('recomendai-tab')!.click();
 mountProfilePanel(document,'https://letterboxd.com/other/');
 expect(document.getElementById('recomendai-tab')).toBeNull();
 expect(document.getElementById('original')!.style.display).toBe('grid');
});
it('também identifica o perfil na Watchlist e no diário, mantendo o coletor separado',()=>{
 expect(profileFromUrl('https://letterboxd.com/fixture/watchlist/')).toBe('fixture');
 expect(profileFromUrl('https://letterboxd.com/fixture/diary/page/2/')).toBe('fixture');
 expect(profileFromUrl('https://letterboxd.com/film/fixture/')).toBeNull();
 mountProfilePanel(document,'https://letterboxd.com/fixture/watchlist/');
 expect(document.getElementById('recomendai-tab')).not.toBeNull();
});
it('ajusta a altura com remetente opaco apenas se origem e token corresponderem',()=>{
 mountProfilePanel(document,'https://letterboxd.com/fixture/');
 document.getElementById('recomendai-tab')!.click();
 const frame=document.querySelector<HTMLIFrameElement>('#recomendai-view iframe')!;
 const token=new URL(frame.src).searchParams.get('embedToken');
 window.dispatchEvent(new MessageEvent('message',{origin:'https://evil.test',data:{type:'RECOMENDAI_HEIGHT',token,height:1400}}));
 expect(frame.style.height).toBe('600px');
 window.dispatchEvent(new MessageEvent('message',{origin:'chrome-extension://fixture',data:{type:'RECOMENDAI_HEIGHT',token,height:1400}}));
 expect(frame.style.height).toBe('1400px');
});
it('fecha detalhes pelo canal do iframe atual, inclusive ao reabrir na Watchlist', () => {
 history.replaceState(null, '', '/fixture/watchlist/');
 mountProfilePanel(document, 'https://letterboxd.com/fixture/watchlist/');
 const frame = document.querySelector<HTMLIFrameElement>('#recomendai-view iframe')!;
 const open = () => document.getElementById('recomendai-tab')!.click();
 const token = () => new URL(frame.src).searchParams.get('embedToken');
 const height = (token: string | null, port: MessagePort, origin = 'chrome-extension://fixture') => {
   window.dispatchEvent(new MessageEvent('message', { origin, ports: [port], data: { type: 'RECOMENDAI_HEIGHT', token, height: 900 } }));
 };
 const firstPort = { postMessage: vi.fn(), close: vi.fn() };
 const secondPort = { postMessage: vi.fn(), close: vi.fn() };

 open();
 const firstToken = token();
 const firstPost = vi.spyOn(frame.contentWindow!, 'postMessage');
 document.body.click();
 height(firstToken, firstPort as unknown as MessagePort, 'https://letterboxd.com');
 document.body.click();
 expect(firstPort.postMessage).not.toHaveBeenCalled();

 height(firstToken, firstPort as unknown as MessagePort);
 document.body.click();
 expect(firstPort.postMessage).toHaveBeenCalledExactlyOnceWith({ type: 'RECOMENDAI_DISMISS_DETAILS' });
 expect(firstPost).not.toHaveBeenCalled();

 history.replaceState(null, '', '/fixture/watchlist/');
 window.dispatchEvent(new PopStateEvent('popstate'));
 expect(firstPort.close).toHaveBeenCalledOnce();
 open();
 const secondToken = token();
 const secondPost = vi.spyOn(frame.contentWindow!, 'postMessage');
 expect(secondToken).not.toBe(firstToken);
 height(firstToken, firstPort as unknown as MessagePort);
 document.body.click();
 expect(firstPort.postMessage).toHaveBeenCalledOnce();
 height(secondToken, secondPort as unknown as MessagePort);
 document.body.click();
 expect(secondPort.postMessage).toHaveBeenCalledExactlyOnceWith({ type: 'RECOMENDAI_DISMISS_DETAILS' });
 expect(secondPost).not.toHaveBeenCalled();
});
