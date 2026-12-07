/* Story manager: general notes, stories with documentation (links, articles, files with
 * preview), notes, to-do list and Ongoing/Done status.
 * Text lives in localStorage ("stories", "storyGeneralNotes"); uploaded files live in
 * IndexedDB (much larger quota). Backup/Restore moves everything, files included. */
(() => {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const now = () => new Date().toISOString();
const day = iso => (iso || '').slice(0, 10);
const NOTES_KEY = 'storyGeneralNotes';
const PREVIEW_TYPES = /^(application\/pdf|image\/(png|jpe?g|gif|webp|svg\+xml)|text\/(plain|markdown|csv)|application\/json)$/;
const MAX_FILE = 50 * 1024 * 1024;

// ---------------------------------------------------------------- file storage
const DB = {
  db: null,
  open() {
    if (this.db) return Promise.resolve(this.db);
    return new Promise((res, rej) => {
      const r = indexedDB.open('science-digest', 1);
      r.onupgradeneeded = () => r.result.createObjectStore('files');
      r.onsuccess = () => { this.db = r.result; res(this.db); };
      r.onerror = () => rej(r.error);
    });
  },
  async tx(mode, fn) {
    const db = await this.open();
    return new Promise((res, rej) => {
      const t = db.transaction('files', mode); const st = t.objectStore('files');
      const req = fn(st);
      t.oncomplete = () => res(req && req.result);
      t.onerror = () => rej(t.error);
    });
  },
  put(id, blob) { return this.tx('readwrite', st => st.put(blob, id)); },
  get(id) { return this.tx('readonly', st => st.get(id)); },
  del(id) { return this.tx('readwrite', st => st.delete(id)); },
};

// ---------------------------------------------------------------- state
let current = null;      // selected story id
let currentDoc = null;   // selected doc id
let filter = 'ongoing';
let objectUrl = null;

const all = () => ST.get();
function save(story) {
  const a = all(); story.updated = now(); a[story.id] = story;
  if (ST.set(a)) { $('saved-at').textContent = 'Saved ' + new Date().toLocaleTimeString(); }
}
const story = () => all()[current];

// ---------------------------------------------------------------- general notes
function initGeneralNotes() {
  try { $('gnotes').value = localStorage.getItem(NOTES_KEY) || ''; } catch (e) {}
  $('gnotes').addEventListener('input', e => {
    try { localStorage.setItem(NOTES_KEY, e.target.value); } catch (err) {}
  });
}

// ---------------------------------------------------------------- story list
function renderList() {
  const q = ($('sq').value || '').toLowerCase();
  const items = Object.values(all())
    .filter(s => filter === 'all' || s.status === filter)
    .filter(s => !q || (s.title + ' ' + s.notes).toLowerCase().includes(q))
    .sort((a, b) => {
      if (a.status === 'ongoing' && b.status === 'ongoing' && (a.deadline || b.deadline))
        return (a.deadline || '9999') .localeCompare(b.deadline || '9999');
      return (b.updated || '').localeCompare(a.updated || '');
    });
  const counts = Object.values(all()).reduce((c, s) => (c[s.status] = (c[s.status] || 0) + 1, c), {});
  $('cnt-ongoing').textContent = counts.ongoing || 0;
  $('cnt-done').textContent = counts.done || 0;
  $('cnt-all').textContent = Object.keys(all()).length;
  $('slist').innerHTML = items.length ? items.map(s => {
    const open = (s.todos || []).filter(t => !t.done).length;
    return `<li class="${s.id === current ? 'sel' : ''}" data-id="${esc(s.id)}">
      <b>${esc(s.title || 'Untitled story')}</b>
      <span class="pill ${esc(s.status)}">${s.status === 'done' ? 'Done' : 'Ongoing'}</span>${dueBadge(s)}
      <small>${(s.docs || []).length} doc${(s.docs || []).length === 1 ? '' : 's'}${open ? ' · ' + open + ' to do' : ''} · ${esc(day(s.updated))}</small></li>`;
  }).join('') : `<li class="empty">${filter === 'done' ? 'No finished stories yet.' :
      'No stories yet. Click “New story”, or 📁 on any article.'}</li>`;
  $('slist').querySelectorAll('li[data-id]').forEach(li =>
    li.onclick = () => select(li.dataset.id));
}

// Deadline helpers: "due in 3 days", red when overdue or due within 2 days.
function daysLeft(d) {
  if (!d) return null;
  const t = new Date(); t.setHours(0, 0, 0, 0);
  return Math.round((new Date(d + 'T00:00:00') - t) / 86400000);
}
function dueText(s) {
  const n = daysLeft(s.deadline); if (n === null) return '';
  const when = new Date(s.deadline + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
  if (s.status === 'done') return 'deadline ' + when;
  return n < 0 ? `overdue (${when})` : n === 0 ? 'due today' : n === 1 ? 'due tomorrow' : `due ${when} (${n} days)`;
}
function dueBadge(s) {
  const n = daysLeft(s.deadline); if (n === null) return '';
  const cls = s.status === 'done' ? '' : n < 0 ? 'late' : n <= 2 ? 'soon' : '';
  return `<span class="due ${cls}">⏰ ${esc(dueText(s))}</span>`;
}

function select(id) {
  current = id; currentDoc = null;
  if (location.hash.slice(1) !== id) history.replaceState(null, '', '#' + id);
  renderList(); renderStory();
}

function newStory() {
  const s = { id: uid('s'), title: 'New story', status: 'ongoing', created: now(),
              updated: now(), notes: '', todos: [], docs: [] };
  save(s); filter = 'ongoing'; setFilterButtons(); select(s.id);
  $('stitle').focus(); $('stitle').select();
}

function setFilterButtons() {
  document.querySelectorAll('.sfilter button').forEach(b =>
    b.classList.toggle('on', b.dataset.f === filter));
}

// ---------------------------------------------------------------- story editor
function renderStory() {
  const s = story();
  $('editor').hidden = !s; $('placeholder').hidden = !!s;
  if (!s) return;
  $('stitle').value = s.title;
  $('snotes').value = s.notes || '';
  const done = s.status === 'done';
  $('sstatus').textContent = done ? '✓ Done' : '● Ongoing';
  $('sstatus').className = 'status ' + (done ? 'done' : 'ongoing');
  $('sstatus').title = done ? 'Click to mark as ongoing' : 'Click to mark as done';
  $('screated').textContent = 'Created ' + day(s.created);
  $('sdeadline').value = s.deadline || '';
  $('sdue').innerHTML = dueBadge(s);
  renderTodos(); renderDocs(); fillSavedPicker();
}

function todoOrder(a, b) {   // open tasks first, nearest deadline first; done tasks last
  if (!!a.done !== !!b.done) return a.done ? 1 : -1;
  return (a.due || '9999').localeCompare(b.due || '9999');
}
function renderTodos() {
  const s = story(); const todos = (s.todos || []).slice().sort(todoOrder);
  $('todos').innerHTML = todos.map(t => `<li data-id="${esc(t.id)}" class="${t.done ? 'done' : ''}">
    <label><input type="checkbox" class="td-chk" ${t.done ? 'checked' : ''}> <span>${esc(t.text)}</span></label>
    <button class="x" title="Delete">×</button>
    <span class="td-right">${t.due && !t.done ? dueBadge({ deadline: t.due, status: 'ongoing' }) : ''}
    <input type="date" class="td-due" value="${esc(t.due || '')}" title="Deadline (optional)"></span></li>`).join('') ||
    '<li class="empty">Nothing to do yet.</li>';
  const left = todos.filter(t => !t.done).length;
  $('todo-count').textContent = todos.length ? `${left} of ${todos.length} left` : '';
  $('todos').querySelectorAll('li[data-id]').forEach(li => {
    const id = li.dataset.id;
    const upd = fn => { const s = story(); const t = s.todos.find(x => x.id === id); fn(t, s);
      save(s); renderTodos(); renderList(); agendaBadge(); };
    li.querySelector('.td-chk').onchange = e => upd(t => { t.done = e.target.checked;
      if (t.done) t.doneAt = now(); else delete t.doneAt; });
    li.querySelector('.td-due').onchange = e => upd(t => { if (e.target.value) t.due = e.target.value; else delete t.due; });
    li.querySelector('.x').onclick = () => {
      const s = story(); s.todos = s.todos.filter(x => x.id !== id); save(s); renderTodos(); renderList(); agendaBadge();
    };
  });
}

function addTodo() {
  const text = $('todo-in').value.trim(); if (!text) return;
  const t = { id: uid('t'), text, done: false };
  if ($('todo-due').value) t.due = $('todo-due').value;
  const s = story(); (s.todos = s.todos || []).push(t);
  save(s); $('todo-in').value = ''; $('todo-due').value = ''; renderTodos(); renderList(); agendaBadge();
}

// ---------------------------------------------------------------- documentation
const ICON = { article: '📰', link: '🔗', file: '📄', text: '📝' };
const domainOf = u => (u || '').replace(/^https?:\/\/(www\.)?/, '').split(/[/?#]/)[0];
function fmtSize(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; }

function renderDocs() {
  const s = story(); const docs = s.docs || [];
  if (currentDoc && !docs.find(d => d.id === currentDoc)) currentDoc = null;
  if (!currentDoc && docs.length) currentDoc = docs[0].id;
  $('docs').innerHTML = docs.map(d => `<li data-id="${esc(d.id)}" class="${d.id === currentDoc ? 'sel' : ''}">
    <span class="ic">${ICON[d.type] || '🔗'}</span>
    <span class="dt"><b>${esc(d.title || d.url || d.name)}</b>
    <small>${d.type === 'file' ? esc(d.name) + ' · ' + fmtSize(d.size || 0) :
      d.type === 'text' ? esc(((d.text || '').trim().split('\n')[0] || 'empty').slice(0, 60)) :
      esc(domainOf(d.url))}${d.looking ? ' · looking up title…' : ''}</small></span>
    <button class="x" title="Remove from this story">×</button></li>`).join('') ||
    '<li class="empty">No documents yet. Add a link, a file, or an item you saved.</li>';
  $('docs').querySelectorAll('li[data-id]').forEach(li => {
    li.onclick = e => { if (e.target.closest('.x')) return; currentDoc = li.dataset.id; renderDocs(); };
    li.querySelector('.x').onclick = async () => {
      const d = story().docs.find(x => x.id === li.dataset.id);
      if (!confirm(`Remove “${d.title || d.name}” from this story?`)) return;
      const s = story(); s.docs = s.docs.filter(x => x.id !== d.id); save(s);
      if (d.type === 'file') { try { await DB.del(d.id); } catch (e) {} }
      renderDocs(); renderList();
    };
  });
  renderPreview();
}

async function renderPreview() {
  const box = $('preview');
  if (objectUrl) { URL.revokeObjectURL(objectUrl); objectUrl = null; }
  const d = (story().docs || []).find(x => x.id === currentDoc);
  if (!d) { box.innerHTML = '<p class="hint">Select a document to preview it here.</p>'; return; }
  const rename = `<button class="btn" id="pv-rename" title="Rename">✎ Rename</button>`;
  const openBtn = url => `<a class="btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Open in new tab ↗</a>`;
  const frameNote = '<p class="hint">If the page stays blank or shows an error, the site does not allow previews — use “Open in new tab”.</p>';

  if (d.type === 'article') {
    const r = d.ref || {};
    box.innerHTML = `<div class="pv-head"><h4>${esc(d.title)}</h4><span>${rename} ${openBtn(d.url)}</span></div>
      <p class="meta"><b>${esc(r.source)}</b>${r.venue ? ' · ' + esc(r.venue) : ''} · ${esc(day(r.published))}
      ${r.doi ? ` · <a href="https://doi.org/${esc(r.doi)}">doi:${esc(r.doi)}</a>` : ''}</p>
      ${r.authors && r.authors.length ? `<p class="small">${esc(r.authors.join(', '))}</p>` : ''}
      ${r.summary ? `<p class="summary">${esc(r.summary)}</p>` : ''}
      ${frameNote}<iframe src="${esc(d.url)}" referrerpolicy="no-referrer"
        sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"></iframe>`;
    wireRename(d); return;
  }
  if (d.type === 'text') {
    box.innerHTML = `<div class="pv-head"><input id="tx-title" class="tx-title" value="${esc(d.title)}"
      placeholder="Title"></div><textarea id="tx-body" class="tx-body"
      placeholder="Write or paste text: quotes, a press release, interview notes…">${esc(d.text)}</textarea>
      <p class="hint">Saved automatically.</p>`;
    $('tx-title').oninput = e => updateDoc(d.id, { title: e.target.value }, true);
    $('tx-body').oninput = e => updateDoc(d.id, { text: e.target.value }, true);
    return;
  }
  if (d.type === 'link') {
    box.innerHTML = `<div class="pv-head"><h4>${esc(d.title || d.url)}</h4><span>${rename} ${openBtn(d.url)}</span></div>
      <p class="meta">${d.site ? '<b>' + esc(d.site) + '</b> · ' : ''}${esc(d.url)}</p>
      ${d.excerpt ? `<p class="summary">${esc(d.excerpt)}</p>` : ''}${frameNote}
      <iframe src="${esc(d.url)}" referrerpolicy="no-referrer"
        sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"></iframe>`;
    wireRename(d); return;
  }
  // uploaded file
  let blob;
  try { blob = await DB.get(d.id); } catch (e) { blob = null; }
  if (!blob) { box.innerHTML = '<p class="hint">This file is not in this browser (it may have been added on another device; use Backup/Restore).</p>'; return; }
  objectUrl = URL.createObjectURL(blob);
  const head = `<div class="pv-head"><h4>${esc(d.title || d.name)}</h4>
    <span>${rename} <a class="btn" href="${objectUrl}" download="${esc(d.name)}">Download</a></span></div>`;
  const mime = d.mime || blob.type || '';
  if (!PREVIEW_TYPES.test(mime)) {
    box.innerHTML = head + `<p class="hint">No preview for this kind of file (${esc(mime || 'unknown')}). Download it to open it.</p>`;
  } else if (mime.startsWith('image/')) {
    box.innerHTML = head + `<img src="${objectUrl}" alt="">`;
  } else if (mime === 'application/pdf') {
    box.innerHTML = head + `<iframe src="${objectUrl}"></iframe>`;
  } else {
    const text = await blob.text();
    box.innerHTML = head + '<pre></pre>';
    box.querySelector('pre').textContent = text.slice(0, 200000);
  }
  wireRename(d);
}

function updateDoc(id, patch, quiet) {
  const s = story(); const d = (s.docs || []).find(x => x.id === id); if (!d) return;
  Object.assign(d, patch); save(s);
  if (quiet) {   // update only the list entry, keep focus in the editor
    const li = $('docs').querySelector(`li[data-id="${CSS.escape(id)}"]`);
    if (li) { li.querySelector('.dt b').textContent = d.title || 'Untitled text';
      if (d.type === 'text') li.querySelector('.dt small').textContent =
        ((d.text || '').trim().split('\n')[0] || 'empty').slice(0, 60); }
  } else renderDocs();
}
function wireRename(d) {
  const b = $('pv-rename'); if (!b) return;
  b.onclick = () => { const t = prompt('Title for this document:', d.title || '');
    if (t !== null && t.trim()) updateDoc(d.id, { title: t.trim() }); };
}

// 1) Find a readable title for a pasted link.
//    DOIs: Crossref (free, no key). Other pages: Microlink's free preview API.
async function lookupTitle(url) {
  const doi = (url.match(/10\.\d{4,9}\/[^\s?#]+/) || [])[0];
  try {
    if (doi) {
      const r = await fetch('https://api.crossref.org/works/' + encodeURIComponent(doi));
      if (r.ok) { const m = (await r.json()).message || {};
        const t = (m.title || [])[0]; const j = (m['container-title'] || [])[0];
        if (t) return t + (j ? ' — ' + j : ''); }
    }
    const r = await fetch('https://api.microlink.io/?url=' + encodeURIComponent(url));
    if (r.ok) { const j = await r.json(); const d = j.data || {};
      if (d.title) return d.title + (d.publisher ? ' — ' + d.publisher : ''); }
  } catch (e) {}
  return null;
}

async function addLink() {
  let url = $('link-url').value.trim(); if (!url) return;
  if (!/^https?:\/\//i.test(url)) url = 'https://' + url;
  try { new URL(url); } catch (e) { alert('That does not look like a web address.'); return; }
  const typed = $('link-title').value.trim();
  const s = story(); const storyId = s.id;
  const d = { id: uid('d'), type: 'link', url, title: typed || domainOf(url), added: now(),
              looking: !typed };
  s.docs.push(d); save(s); currentDoc = d.id;
  $('link-url').value = ''; $('link-title').value = ''; renderDocs(); renderList();
  if (typed) return;
  const title = await lookupTitle(url);
  const s2 = all()[storyId]; const d2 = s2 && s2.docs.find(x => x.id === d.id); if (!d2) return;
  delete d2.looking; if (title) d2.title = title.slice(0, 200);
  const a = all(); a[storyId] = s2; ST.set(a);
  if (current === storyId) renderDocs();
}

function addText() {
  const s = story(); const d = { id: uid('d'), type: 'text', title: 'Untitled text', text: '', added: now() };
  s.docs.push(d); save(s); currentDoc = d.id; renderDocs(); renderList();
  const t = $('tx-title'); if (t) { t.focus(); t.select(); }
}

async function addFiles(files) {
  const s = story();
  for (const f of files) {
    if (f.size > MAX_FILE) { alert(`“${f.name}” is larger than 50 MB and was not added.`); continue; }
    const d = { id: uid('d'), type: 'file', name: f.name, title: f.name.replace(/\.[^.]+$/, ''),
                mime: f.type, size: f.size, added: now() };
    try { await DB.put(d.id, f); } catch (e) { alert('Could not store the file: ' + e); continue; }
    s.docs.push(d); currentDoc = d.id;
  }
  save(s); renderDocs(); renderList(); showStorage();
}

function fillSavedPicker() {
  const saved = BM.get(); const sel = $('from-saved');
  const have = new Set((story().docs || []).map(d => d.url));
  const opts = Object.entries(saved).filter(([, r]) => !have.has(r.url))
    .sort((a, b) => (b[1].saved || '').localeCompare(a[1].saved || ''));
  sel.innerHTML = '<option value="">＋ Add an item from ★ Saved…</option>' +
    opts.map(([id, r]) => `<option value="${esc(id)}">${esc((r.title || '').slice(0, 90))} — ${esc(r.source)}</option>`).join('');
  sel.disabled = !opts.length;
}

function addFromSaved(id) {
  const r = BM.get()[id]; if (!r) return;
  const s = story(); const d = { id: uid('d'), type: 'article', title: r.title, url: r.url,
    ref: { id, ...r }, added: now() };
  s.docs.push(d); save(s); currentDoc = d.id; renderDocs(); renderList(); fillSavedPicker();
}

// ---------------------------------------------------------------- backup / restore
function b64(blob) {
  return new Promise(res => { const r = new FileReader();
    r.onload = () => res(String(r.result).split(',')[1] || ''); r.readAsDataURL(blob); });
}
async function backup() {
  const stories = all(); const files = {};
  for (const s of Object.values(stories)) for (const d of s.docs || []) {
    if (d.type !== 'file') continue;
    try { const b = await DB.get(d.id); if (b) files[d.id] = { mime: d.mime, data: await b64(b) }; } catch (e) {}
  }
  let general = ''; try { general = localStorage.getItem(NOTES_KEY) || ''; } catch (e) {}
  const out = { app: 'science-digest-stories', version: 1, exported: now(), generalNotes: general,
                stories, files, bookmarks: BM.get() };
  const blob = new Blob([JSON.stringify(out)], { type: 'application/json' });
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
  a.download = 'stories-backup-' + day(now()) + '.json'; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
async function restore(file) {
  let data; try { data = JSON.parse(await file.text()); } catch (e) { data = null; }
  if (!data || data.app !== 'science-digest-stories') { alert('This is not a Story manager backup file.'); return; }
  const mine = all(); let n = 0, f = 0;
  for (const [id, s] of Object.entries(data.stories || {})) {
    if (mine[id] || !s || typeof s !== 'object') continue;
    mine[id] = s; n++;
    for (const d of s.docs || []) {
      const fd = (data.files || {})[d.id];
      if (d.type === 'file' && fd) {
        const bin = Uint8Array.from(atob(fd.data), c => c.charCodeAt(0));
        try { await DB.put(d.id, new Blob([bin], { type: fd.mime || '' })); f++; } catch (e) {}
      }
    }
  }
  ST.set(mine);
  const bm = BM.get(); let b = 0;
  for (const [id, r] of Object.entries(data.bookmarks || {})) if (!bm[id] && r && r.url) { bm[id] = r; b++; }
  BM.set(bm); bmBadge();
  try { if (data.generalNotes && !localStorage.getItem(NOTES_KEY)) {
    localStorage.setItem(NOTES_KEY, data.generalNotes); $('gnotes').value = data.generalNotes; } } catch (e) {}
  renderList(); if (current) renderStory();
  alert(`Restored ${n} stories, ${f} files and ${b} saved items (existing ones were kept).`);
}

// ---------------------------------------------------------------- storage meter
async function showStorage() {
  const box = $('storage'); if (!box || !navigator.storage || !navigator.storage.estimate) return;
  try {
    const { usage = 0, quota = 0 } = await navigator.storage.estimate();
    const kept = navigator.storage.persisted ? await navigator.storage.persisted() : false;
    const mb = n => n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB'
      : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(1) + ' GB';
    box.innerHTML = `💾 Using <b>${mb(usage)}</b>${quota ? ' of ' + mb(quota) + ' available' : ''}<br>` +
      (kept ? '<span class="kept">✓ Protected: the browser will not delete it to free space.</span>'
            : '⚠ Not protected yet: the browser could delete it if the disk fills up. ' +
              '<button id="protect" class="linkbtn">Protect</button>');
    const b = $('protect');
    if (b) b.onclick = async () => {
      const ok = await navigator.storage.persist();
      if (!ok) alert('The browser did not allow it yet. Chrome decides based on how often you use the site; ' +
                     'in Firefox, accept the permission request. Keep making backups meanwhile.');
      showStorage();
    };
  } catch (e) {}
}

// ---------------------------------------------------------------- bookmarklet
function setupBookmarklet() {
  const link = $('bm-link'); if (!link) return;
  const base = location.href.replace(/[#?].*$/, '').replace(/[^/]*$/, '');
  const code = "(()=>{const q=s=>{const m=document.querySelector(s);return m?m.content:''};" +
    "const d={u:location.href,t:q('meta[property=\"og:title\"]')||document.title," +
    "s:q('meta[property=\"og:site_name\"]')||location.hostname.replace(/^www\\./,'')," +
    "x:String(getSelection()).trim().slice(0,5000)," +
    "e:(q('meta[name=\"description\"]')||q('meta[property=\"og:description\"]')).slice(0,400)};" +
    "const w=window.open(" + JSON.stringify(base + 'clip.html#') + "+encodeURIComponent(JSON.stringify(d))," +
    "'sdclip','width=560,height=700');if(!w)alert('Please allow pop-ups for this site to add it to a story.');})()";
  link.href = 'javascript:' + code;
  link.onclick = e => { e.preventDefault();
    alert('Drag this button to your bookmarks bar, then click it while reading any article.'); };
  if (!Object.keys(all()).length) $('bm-help').open = true;   // show it to new users
}

// ---------------------------------------------------------------- wiring
function init() {
  initGeneralNotes();
  $('new-story').onclick = newStory;
  $('sq').oninput = renderList;
  document.querySelectorAll('.sfilter button').forEach(b => b.onclick = () => {
    filter = b.dataset.f; setFilterButtons(); renderList(); });
  $('stitle').oninput = e => { const s = story(); s.title = e.target.value; save(s); renderList(); };
  $('snotes').oninput = e => { const s = story(); s.notes = e.target.value; save(s); };
  $('sstatus').onclick = () => { const s = story(); s.status = s.status === 'done' ? 'ongoing' : 'done';
    save(s); renderStory(); renderList(); agendaBadge(); };
  $('sdelete').onclick = async () => {
    const s = story(); if (!confirm(`Delete the story “${s.title}”, its notes, to-dos and uploaded files? This cannot be undone.`)) return;
    for (const d of s.docs || []) if (d.type === 'file') { try { await DB.del(d.id); } catch (e) {} }
    const a = all(); delete a[s.id]; ST.set(a); current = null; history.replaceState(null, '', location.pathname);
    renderList(); renderStory();
  };
  $('todo-add').onclick = addTodo;
  $('todo-in').onkeydown = e => { if (e.key === 'Enter') addTodo(); };
  $('link-add').onclick = addLink;
  $('text-add').onclick = addText;
  $('sdeadline').onchange = e => { const s = story(); s.deadline = e.target.value || '';
    if (!s.deadline) delete s.deadline; save(s); $('sdue').innerHTML = dueBadge(s); renderList(); agendaBadge(); };
  $('link-url').onkeydown = e => { if (e.key === 'Enter') addLink(); };
  $('file-in').onchange = e => { addFiles([...e.target.files]); e.target.value = ''; };
  $('from-saved').onchange = e => { if (e.target.value) addFromSaved(e.target.value); };
  $('backup').onclick = backup;
  $('restore').onchange = e => { const f = e.target.files[0]; if (f) restore(f); e.target.value = ''; };
  const drop = $('docs-panel');
  drop.addEventListener('dragover', e => { if (story()) { e.preventDefault(); drop.classList.add('drag'); } });
  drop.addEventListener('dragleave', () => drop.classList.remove('drag'));
  drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('drag');
    if (story() && e.dataTransfer.files.length) addFiles([...e.dataTransfer.files]); });

  const fromHash = decodeURIComponent(location.hash.slice(1));
  if (fromHash && all()[fromHash]) { filter = all()[fromHash].status === 'done' ? 'done' : 'ongoing'; setFilterButtons(); select(fromHash); }
  else { setFilterButtons(); renderList(); renderStory(); }
  showStorage(); setupBookmarklet();
  window.addEventListener('hashchange', () => { const id = location.hash.slice(1); if (all()[id] && id !== current) select(id); });
  // Another tab (e.g. 📁 on the main page) may add stories: refresh the list.
  window.addEventListener('storage', e => { if (e.key === 'stories') { renderList(); } });
}
init();
})();
