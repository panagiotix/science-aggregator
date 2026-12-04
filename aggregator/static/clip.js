/* "Add to story" capture window, opened by the bookmarklet.
 * The page data arrives in the URL fragment (#...), which browsers never send to a server. */
(() => {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const now = () => new Date().toISOString();

let page = null;
try { page = JSON.parse(decodeURIComponent(location.hash.slice(1))); } catch (e) {}
if (!page || !/^https?:\/\//.test(page.u || '')) {
  $('clip').innerHTML = '<p class="hint">Nothing to add. Open an article in another tab and click the ' +
    '“📁 Story” bookmark in your bookmarks bar.</p>';
  return;
}
// Clear the fragment so a reload or the browser history does not re-add it.
history.replaceState(null, '', location.pathname);

$('c-title').value = (page.t || page.u).trim().slice(0, 250);
$('c-url').textContent = page.u;
$('c-url').href = page.u;
$('c-site').textContent = page.s || '';
if (page.x) {
  $('c-sel-box').hidden = false;
  $('c-sel').textContent = page.x.length > 600 ? page.x.slice(0, 600) + '…' : page.x;
}

function fillStories() {
  const stories = Object.values(ST.get()).filter(s => s.status !== 'done')
    .sort((a, b) => (b.updated || '').localeCompare(a.updated || ''));
  let last = ''; try { last = localStorage.getItem('clipLastStory') || ''; } catch (e) {}
  $('c-story').innerHTML = '<option value="__new">＋ New story…</option>' + stories.map(s =>
    `<option value="${esc(s.id)}"${s.id === last ? ' selected' : ''}>${esc(s.title || 'Untitled story')}</option>`).join('');
  if (!stories.length || !stories.find(s => s.id === last)) $('c-story').value = stories.length ? stories[0].id : '__new';
  toggleNew();
}
function toggleNew() {
  const isNew = $('c-story').value === '__new';
  $('c-new-box').hidden = !isNew;
  if (isNew && !$('c-new').value) $('c-new').value = $('c-title').value;
}
$('c-story').onchange = toggleNew;
fillStories();

$('c-add').onclick = () => {
  const all = ST.get(); let s;
  if ($('c-story').value === '__new') {
    const title = ($('c-new').value || $('c-title').value || 'New story').trim();
    s = { id: uid('s'), title, status: 'ongoing', created: now(), updated: now(),
          notes: '', todos: [], docs: [] };
  } else {
    s = all[$('c-story').value];
    if (!s) { alert('That story no longer exists.'); fillStories(); return; }
  }
  const title = $('c-title').value.trim() || page.u;
  let added = [];
  if (!(s.docs || []).some(d => d.url === page.u)) {
    s.docs.push({ id: uid('d'), type: 'link', url: page.u, title, site: page.s || '',
                  excerpt: page.e || '', added: now() });
    added.push('link');
  }
  const quote = page.x ? page.x + '\n\nSource: ' + page.u : '';
  if (page.x && $('c-sel-on').checked && !(s.docs || []).some(d => d.type === 'text' && d.text === quote)) {
    s.docs.push({ id: uid('d'), type: 'text', title: 'Quote — ' + title.slice(0, 120),
                  text: quote, added: now() });
    added.push('selected text');
  }
  if ($('c-save').checked) {
    const bm = BM.get(); const id = 'clip-' + page.u;
    if (!Object.values(bm).some(r => r.url === page.u)) {
      bm[id] = { id, kind: 'news', url: page.u, title, source: page.s || '', published: '',
                 doi: '', venue: '', authors: [], summary: page.e || '', lang: '',
                 saved: now(), note: '' };
      BM.set(bm); added.push('★ Saved');
    }
  }
  s.updated = now(); all[s.id] = s;
  if (!ST.set(all)) return;
  try { localStorage.setItem('clipLastStory', s.id); } catch (e) {}
  const what = added.length ? 'Added ' + added.join(' + ') : 'Already in this story — nothing new to add';
  $('clip').innerHTML = `<div class="done-box"><p class="big">✓ ${esc(what)}</p>
    <p>to <b>${esc(s.title)}</b></p>
    <p><a class="btn" href="stories.html#${encodeURIComponent(s.id)}" target="_blank">Open the story</a>
    <button class="btn" id="c-close">Close</button></p>
    <p class="hint">This window closes by itself in a few seconds.</p></div>`;
  $('c-close').onclick = () => window.close();
  setTimeout(() => window.close(), 4000);
};
$('c-cancel').onclick = () => window.close();
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') window.close();
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) $('c-add').click();
});
})();
