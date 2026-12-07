/* "⟳ Update now" button: starts the Daily science digest workflow on GitHub.
 * Without setup it opens the workflow page on GitHub (you click "Run workflow").
 * With a fine-grained token (Actions: read & write on this repository only), stored in this
 * browser only, it starts the run itself, follows it and reloads the page when done. */
(() => {
'use strict';
const btn = document.getElementById('refresh'); if (!btn) return;
const KEY = 'ghRefreshToken';
const WORKFLOW = 'daily.yml';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

// Which repository? From config (data-repo) or from the GitHub Pages address.
function repo() {
  const set = document.body.dataset.repo;
  if (set && /^[\w.-]+\/[\w.-]+$/.test(set)) return set;
  const m = location.hostname.match(/^([\w-]+)\.github\.io$/i);
  const first = location.pathname.split('/').filter(Boolean)[0];
  if (m && first && !first.endsWith('.html')) return m[1] + '/' + first;
  if (m) return m[1] + '/' + m[1] + '.github.io';
  return '';
}
const R = repo();
const actionsUrl = R ? `https://github.com/${R}/actions/workflows/${WORKFLOW}` : 'https://github.com';
const token = () => { try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; } };

// ---------------------------------------------------------------- dialog
const dlg = document.createElement('dialog');
dlg.className = 'rf-dlg';
document.body.appendChild(dlg);
function show(html) { dlg.innerHTML = html + '<button class="rf-x" title="Close">×</button>';
  dlg.querySelector('.rf-x').onclick = () => dlg.close();
  if (!dlg.open) dlg.showModal(); }

function setupDialog(msg) {
  show(`<h3>⟳ Update the digest now</h3>${msg ? `<p class="rf-warn">${esc(msg)}</p>` : ''}
  <p><a class="rf-main" href="${esc(actionsUrl)}" target="_blank" rel="noopener">Open GitHub and click “Run workflow”</a></p>
  <p class="hint">No setup needed. The new digest appears 2–5 minutes after the run turns green.</p>
  <details${msg ? ' open' : ''}><summary><b>Or: one-click updates from this button</b> (one-time setup)</summary>
  <ol>
   <li>On GitHub: your photo → <b>Settings → Developer settings → Personal access tokens →
     Fine-grained tokens → Generate new token</b>.</li>
   <li>Name: <code>digest refresh</code>. Expiration: up to 1 year.</li>
   <li><b>Repository access → Only select repositories →</b> <code>${esc(R.split('/')[1] || 'science-aggregator')}</code>.</li>
   <li><b>Permissions → Repository permissions → Actions: Read and write.</b> Nothing else.</li>
   <li>Click <b>Generate token</b>, copy it, and paste it here:</li>
  </ol>
  <p><input id="rf-tok" type="password" placeholder="github_pat_…" autocomplete="off">
   <button id="rf-save" class="rf-main">Save</button></p>
  <p class="hint">The key is kept only in this browser, and can do nothing except start or
  view runs of this repository's workflows. Set it up on each device where you want the button.</p>
  </details>`);
  dlg.querySelector('#rf-save').onclick = async () => {
    const t = dlg.querySelector('#rf-tok').value.trim();
    if (!/^(github_pat_|ghp_)[A-Za-z0-9_]+$/.test(t)) { alert('That does not look like a GitHub token.'); return; }
    const ok = await api('GET', `/repos/${R}/actions/workflows/${WORKFLOW}`, null, t);
    if (!ok.ok) { alert(ok.status === 404 ? 'GitHub says the workflow or repository was not found for this key: ' +
        'check that the key has access to this repository.' : 'GitHub refused the key (' + ok.status + ').'); return; }
    try { localStorage.setItem(KEY, t); } catch (e) {}
    run();
  };
}

// ---------------------------------------------------------------- GitHub API
async function api(method, path, body, t) {
  try {
    const r = await fetch('https://api.github.com' + path, { method,
      headers: { Accept: 'application/vnd.github+json', Authorization: 'Bearer ' + (t || token()),
                 'X-GitHub-Api-Version': '2022-11-28',
                 ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined, cache: 'no-store' });
    let data = null; try { data = r.status === 204 ? null : await r.json(); } catch (e) {}
    return { ok: r.ok, status: r.status, data };
  } catch (e) { return { ok: false, status: 0, data: null }; }
}

const sleep = ms => new Promise(r => setTimeout(r, ms));
let busy = false;

function progress(text, sub) {
  show(`<h3>⟳ Updating the digest</h3><p class="rf-status">${esc(text)}</p>
    ${sub ? `<p class="hint">${sub}</p>` : ''}
    <p class="hint"><a href="${esc(actionsUrl)}" target="_blank" rel="noopener">Follow it on GitHub</a>
    · <a href="#" id="rf-forget">Remove the key from this browser</a></p>`);
  const f = dlg.querySelector('#rf-forget');
  if (f) f.onclick = e => { e.preventDefault(); try { localStorage.removeItem(KEY); } catch (_) {}
    dlg.close(); alert('Key removed. The button will open GitHub instead.'); };
}

async function run() {
  if (busy) { dlg.showModal(); return; }
  busy = true; btn.classList.add('spin');
  try {
    const started = Date.now();
    progress('Starting…');
    const kick = await api('POST', `/repos/${R}/actions/workflows/${WORKFLOW}/dispatches`, { ref: 'main' });
    if (!kick.ok) {
      if (kick.status === 401 || kick.status === 403) { try { localStorage.removeItem(KEY); } catch (e) {}
        setupDialog('GitHub refused the saved key (it may have expired). Create a new one, or use the GitHub page.'); return; }
      setupDialog(kick.status ? `GitHub answered with error ${kick.status}.` : 'Could not reach GitHub.'); return;
    }
    // Find the run we just started, then follow it.
    let runInfo = null;
    for (let i = 0; i < 20 && !runInfo; i++) {
      await sleep(3000);
      const r = await api('GET', `/repos/${R}/actions/workflows/${WORKFLOW}/runs?event=workflow_dispatch&per_page=5`);
      runInfo = ((r.data || {}).workflow_runs || []).find(x => Date.parse(x.created_at) >= started - 60000);
    }
    if (!runInfo) { progress('Started, but I cannot see the run yet.', 'Check GitHub in a minute; the page will update when the run finishes.'); return; }
    const runUrl = runInfo.html_url;
    for (;;) {
      const mins = Math.floor((Date.now() - started) / 60000);
      const label = { queued: 'Waiting for a GitHub machine…', in_progress: 'Collecting news, papers and posts…' }[runInfo.status] || runInfo.status;
      progress(label, `${mins ? mins + ' min · ' : ''}usually 2–5 minutes. You can keep reading; this window can be closed.`);
      if (runInfo.status === 'completed') break;
      await sleep(10000);
      const r = await api('GET', `/repos/${R}/actions/runs/${runInfo.id}`);
      if (r.ok) runInfo = r.data;
      if (Date.now() - started > 20 * 60000) { progress('Still running after 20 minutes.', `<a href="${esc(runUrl)}" target="_blank" rel="noopener">See what it is doing on GitHub</a>.`); return; }
    }
    if (runInfo.conclusion !== 'success') {
      show(`<h3>⚠ The update failed</h3><p>GitHub reports: <b>${esc(runInfo.conclusion)}</b>.</p>
        <p><a class="rf-main" href="${esc(runUrl)}" target="_blank" rel="noopener">Open the run on GitHub</a></p>
        <p class="hint">Copy the red error text from there if you need help.</p>`);
      return;
    }
    progress('Done ✓ Loading the new digest…', 'GitHub may need up to a minute to publish it.');
    await sleep(20000);
    const u = new URL(location.href); u.searchParams.set('v', Date.now()); location.replace(u.toString());
  } finally { busy = false; btn.classList.remove('spin'); }
}

btn.onclick = e => { e.preventDefault(); if (!R) { location.href = actionsUrl; return; }
  token() ? run() : setupDialog(''); };
})();
