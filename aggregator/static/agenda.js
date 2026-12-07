/* Agenda: every dated to-do and story deadline from ongoing stories, grouped by when it is due. */
(() => {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (iso, opts) => new Date(iso + 'T00:00:00').toLocaleDateString(undefined, opts);
const short = iso => fmt(iso, { weekday: 'short', day: 'numeric', month: 'short' });

function when(n, iso) {
  if (n < 0) return `overdue by ${-n} day${n === -1 ? '' : 's'} (was ${short(iso)})`;
  if (n === 0) return 'due today';
  if (n === 1) return 'due tomorrow';
  return `due in ${n} days · ${short(iso)}`;
}

const GROUPS = [
  { key: 'overdue', title: '⚠ Overdue', test: n => n < 0 },
  { key: 'today', title: 'Today', test: n => n === 0 },
  { key: 'tomorrow', title: 'Tomorrow', test: n => n === 1 },
  { key: 'week', title: 'Next 7 days', test: n => n >= 2 && n <= 7 },
  { key: 'later', title: 'Later', test: n => n > 7 },
];

function collect() {
  const dated = [], undated = [], doneToday = [];
  const today = localDay();
  for (const s of Object.values(ST.get())) {
    if (s.status === 'done') continue;
    if (s.deadline) dated.push({ type: 'story', date: s.deadline, s });
    for (const t of s.todos || []) {
      if (t.done) { if (t.doneAt && localDay(new Date(t.doneAt)) === today) doneToday.push({ t, s }); continue; }
      (t.due ? dated : undated).push({ type: 'todo', date: t.due, t, s });
    }
  }
  dated.sort((a, b) => a.date.localeCompare(b.date) || (a.type === 'story' ? -1 : 1));
  return { dated, undated, doneToday };
}

function row(it) {
  const n = it.date ? daysUntil(it.date) : null;
  const cls = n === null ? '' : n < 0 ? 'late' : n === 0 ? 'today' : n <= 2 ? 'soon' : '';
  const link = `<a class="ag-story" href="stories.html#${encodeURIComponent(it.s.id)}">📁 ${esc(it.s.title || 'Untitled story')}</a>`;
  const note = n === null ? '' : `<span class="ag-when ${cls}">${esc(when(n, it.date))}</span>`;
  if (it.type === 'story') {
    return `<li class="ag-item ag-deadline ${cls}"><span class="ag-ic">⏰</span>
      <span class="ag-main"><b>Story deadline</b> ${link}</span>${note}</li>`;
  }
  return `<li class="ag-item ${cls}" data-s="${esc(it.s.id)}" data-t="${esc(it.t.id)}">
    <input type="checkbox" class="ag-chk" title="Mark as done">
    <span class="ag-main">${esc(it.t.text)} <small>${link}</small></span>${note}</li>`;
}

function render() {
  const { dated, undated, doneToday } = collect();
  const counts = Object.fromEntries(GROUPS.map(g => [g.key, dated.filter(i => g.test(daysUntil(i.date))).length]));
  const parts = [];
  if (counts.overdue) parts.push(`<b class="late">${counts.overdue} overdue</b>`);
  parts.push(`<b>${counts.today} due today</b>`);
  const coming = counts.tomorrow + counts.week;
  if (coming) parts.push(`${coming} in the next 7 days`);
  $('ag-summary').innerHTML = `${esc(fmt(localDay(), { weekday: 'long', day: 'numeric', month: 'long' }))}: ` + parts.join(' · ');

  let html = '';
  for (const g of GROUPS) {
    const items = dated.filter(i => g.test(daysUntil(i.date)));
    if (!items.length && g.key !== 'today') continue;
    html += `<section class="ag-group ag-${g.key}"><h3>${g.title} <small>${items.length || ''}</small></h3>
      <ul>${items.length ? items.map(row).join('') : '<li class="empty">Nothing due today.</li>'}</ul></section>`;
  }
  if (doneToday.length) {
    html += `<details class="ag-group"><summary>✓ Done today (${doneToday.length})</summary><ul>` +
      doneToday.map(({ t, s }) => `<li class="ag-item done" data-s="${esc(s.id)}" data-t="${esc(t.id)}">
        <input type="checkbox" class="ag-chk" checked title="Mark as not done">
        <span class="ag-main">${esc(t.text)} <small><a class="ag-story" href="stories.html#${encodeURIComponent(s.id)}">📁 ${esc(s.title)}</a></small></span></li>`).join('') +
      '</ul></details>';
  }
  if (undated.length) {
    html += `<details class="ag-group"><summary>Tasks without a deadline (${undated.length})</summary><ul>` +
      undated.map(row).join('') + '</ul></details>';
  }
  if (!dated.length && !undated.length && !doneToday.length) {
    html = '<p class="empty">No tasks yet. Add one above, or add to-dos with a deadline inside a story.</p>';
  }
  $('agenda').innerHTML = html;
  $('agenda').querySelectorAll('.ag-chk').forEach(cb => cb.onchange = () => {
    const li = cb.closest('li'); const all = ST.get(); const s = all[li.dataset.s];
    const t = s && (s.todos || []).find(x => x.id === li.dataset.t); if (!t) return;
    t.done = cb.checked; if (t.done) t.doneAt = new Date().toISOString(); else delete t.doneAt;
    s.updated = new Date().toISOString(); ST.set(all);
    li.classList.add('ag-fade'); setTimeout(() => { render(); agendaBadge(); }, 350);
  });
  fillStories();
}

function fillStories() {
  const sel = $('ag-story'); const keep = sel.value;
  const stories = Object.values(ST.get()).filter(s => s.status !== 'done')
    .sort((a, b) => (b.updated || '').localeCompare(a.updated || ''));
  sel.innerHTML = '<option value="__new">＋ New story…</option>' +
    stories.map(s => `<option value="${esc(s.id)}">${esc(s.title || 'Untitled story')}</option>`).join('');
  sel.value = stories.find(s => s.id === keep) ? keep : (stories[0] ? stories[0].id : '__new');
}

function addTask() {
  const text = $('ag-text').value.trim(); if (!text) { $('ag-text').focus(); return; }
  const all = ST.get(); const nowIso = new Date().toISOString(); let s;
  if ($('ag-story').value === '__new') {
    const title = prompt('Title of the new story:', ''); if (!title) return;
    s = { id: uid('s'), title: title.trim(), status: 'ongoing', created: nowIso, updated: nowIso,
          notes: '', todos: [], docs: [] };
  } else s = all[$('ag-story').value];
  const t = { id: uid('t'), text, done: false }; if ($('ag-due').value) t.due = $('ag-due').value;
  (s.todos = s.todos || []).push(t); s.updated = nowIso; all[s.id] = s;
  if (!ST.set(all)) return;
  $('ag-text').value = ''; $('ag-due').value = ''; render(); agendaBadge(); $('ag-story').value = s.id;
}

$('ag-due').value = localDay();
$('ag-addbtn').onclick = addTask;
$('ag-text').onkeydown = e => { if (e.key === 'Enter') addTask(); };
window.addEventListener('storage', e => { if (e.key === 'stories') render(); });
// Keep "today" right if the page stays open past midnight.
let shownDay = localDay();
setInterval(() => { if (localDay() !== shownDay) { shownDay = localDay(); render(); agendaBadge(); } }, 60000);
render();
})();
