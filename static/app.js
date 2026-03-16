/* ─── State ──────────────────────────────────────────────────── */
const state = {
  currentView: 'setup',
  repos: [],
  filteredRepos: [],
  currentRepo: null,   // { owner, repo, full_name }
  currentIssueState: 'open',
  currentIssue: null,  // full issue object
  editState: 'open',
};

/* ─── API helpers ────────────────────────────────────────────── */
async function api(method, path, body = null) {
  const opts = {
    method,
    headers: { 'Content-Type': 'application/json' },
  };
  if (body !== null) opts.body = JSON.stringify(body);
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

const get  = (path)        => api('GET',    path);
const post = (path, body)  => api('POST',   path, body);
const patch= (path, body)  => api('PATCH',  path, body);
const del  = (path)        => api('DELETE', path);

/* ─── View Management ─────────────────────────────────────────── */
function showView(name) {
  document.querySelectorAll('.view').forEach(v => {
    v.style.display = 'none';
  });
  const el = document.getElementById(`view-${name}`);
  if (el) {
    el.style.display = name === 'setup' ? 'flex' : 'block';
    el.classList.remove('view');
    void el.offsetWidth; // reflow to re-trigger animation
    el.classList.add('view');
  }
  state.currentView = name;
}

/* ─── Toasts ─────────────────────────────────────────────────── */
function toast(message, type = 'info', duration = 3500) {
  const container = document.getElementById('toast-container');
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  const icons = { success: '✅', error: '❌', info: 'ℹ️' };
  // SECURITY FIX: Avoid innerHTML with untrusted messages to prevent DOM XSS.
  const icon = document.createElement('span');
  icon.textContent = icons[type] || '';
  const text = document.createElement('span');
  text.textContent = String(message || '');
  el.append(icon, text);
  container.appendChild(el);
  setTimeout(() => {
    el.style.animation = 'toast-out 0.3s ease forwards';
    setTimeout(() => el.remove(), 300);
  }, duration);
}

/* ─── Setup / API Key ────────────────────────────────────────── */
async function checkAuthStatus() {
  try {
    const data = await get('/api/config/status');
    if (data.configured) {
      setUserHeader(data.username, data.avatar_url);
      showView('repos');
      loadRepos();
    } else {
      showView('setup');
    }
  } catch {
    showView('setup');
  }
}

function setUserHeader(username, avatarUrl) {
  const userEl = document.getElementById('header-user');
  userEl.style.display = 'flex';
  document.getElementById('header-username').textContent = `@${username}`;
  // SECURITY FIX: Restrict avatar URLs to safe schemes before assigning to src.
  document.getElementById('header-avatar').src = safeUrl(avatarUrl);
}

function togglePassword() {
  const input = document.getElementById('api-key-input');
  const icon  = document.getElementById('eye-icon');
  if (input.type === 'password') {
    input.type = 'text';
    icon.innerHTML = `<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/>`;
  } else {
    input.type = 'password';
    icon.innerHTML = `<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>`;
  }
}

async function saveApiKey(e) {
  e.preventDefault();
  const key = document.getElementById('api-key-input').value.trim();
  const btn = document.getElementById('connect-btn');
  const errEl = document.getElementById('setup-error');

  if (!key) {
    showEl(errEl, 'Please enter your GitHub API key');
    return;
  }

  setBtnLoading(btn, true);
  hideEl(errEl);

  try {
    const data = await post('/api/config/api-key', { api_key: key });
    setUserHeader(data.username, data.avatar_url);
    toast(`Connected as @${data.username}!`, 'success');
    showView('repos');
    loadRepos();
  } catch (err) {
    showEl(errEl, err.message);
    toast('Connection failed', 'error');
  } finally {
    setBtnLoading(btn, false);
  }
}

async function disconnect() {
  try {
    await del('/api/config/api-key');
    document.getElementById('header-user').style.display = 'none';
    document.getElementById('api-key-input').value = '';
    toast('Disconnected', 'info');
    showView('setup');
  } catch (err) {
    toast(err.message, 'error');
  }
}

/* ─── Repositories ───────────────────────────────────────────── */
async function loadRepos() {
  showEl(document.getElementById('repos-loading'));
  hideEl(document.getElementById('repos-empty'));
  document.getElementById('repos-grid').innerHTML = '';
  document.getElementById('repos-search').value = '';

  try {
    const repos = await get('/api/github/repos?per_page=50');
    state.repos = repos;
    state.filteredRepos = repos;
    renderRepos(repos);
    document.getElementById('repos-count').textContent =
      `${repos.length} repositories`;
  } catch (err) {
    toast(err.message, 'error');
    document.getElementById('repos-loading').style.display = 'none';
  }
}

function filterRepos() {
  const q = document.getElementById('repos-search').value.toLowerCase();
  state.filteredRepos = state.repos.filter(
    r => r.full_name.toLowerCase().includes(q) ||
         (r.description || '').toLowerCase().includes(q)
  );
  renderRepos(state.filteredRepos);
}

function renderRepos(repos) {
  const loading = document.getElementById('repos-loading');
  const grid    = document.getElementById('repos-grid');
  const empty   = document.getElementById('repos-empty');

  loading.style.display = 'none';

  if (!repos.length) {
    grid.innerHTML = '';
    empty.style.display = 'flex';
    return;
  }
  empty.style.display = 'none';

  grid.innerHTML = repos.map(r => `
    <div class="repo-card" data-owner="${escAttr(r.owner)}" data-repo="${escAttr(r.name)}" data-full-name="${escAttr(r.full_name)}">
      <div class="repo-header">
        <span class="repo-name">${escHtml(r.full_name)}</span>
        <span class="repo-badge ${r.private ? 'repo-badge-private' : 'repo-badge-public'}">
          ${r.private ? 'Private' : 'Public'}
        </span>
      </div>
      ${r.description ? `<p class="repo-desc">${escHtml(r.description)}</p>` : ''}
      <div class="repo-meta">
        ${r.language ? `<span class="repo-lang"><span class="lang-dot" style="background:${langColor(r.language)}"></span>${escHtml(r.language)}</span>` : ''}
        <span class="repo-meta-item">
          <svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z"/></svg>
          ${r.stargazers_count}
        </span>
        ${r.open_issues_count > 0 ? `<span class="repo-meta-item" style="color:var(--open-color)">⬤ ${r.open_issues_count} open</span>` : ''}
      </div>
    </div>
  `).join('');
  // SECURITY FIX: Replace inline JS handlers with addEventListener to avoid injection through HTML event attributes.
  grid.querySelectorAll('.repo-card').forEach(card => {
    card.addEventListener('click', () => {
      openRepo(card.dataset.owner || '', card.dataset.repo || '', card.dataset.fullName || '');
    });
  });
}

function openRepo(owner, repo, fullName) {
  state.currentRepo = { owner, repo, full_name: fullName };
  state.currentIssueState = 'open';
  document.getElementById('issues-repo-name').textContent = fullName;
  document.getElementById('back-to-issues-btn').textContent = fullName;
  showView('issues');
  loadIssues();
}

/* ─── Issues ─────────────────────────────────────────────────── */
function switchIssueState(s) {
  state.currentIssueState = s;
  document.querySelectorAll('.state-tab').forEach(tab => {
    tab.classList.toggle('active', tab.dataset.state === s);
  });
  loadIssues();
}

async function loadIssues() {
  const { owner, repo } = state.currentRepo;
  const loading = document.getElementById('issues-loading');
  const list    = document.getElementById('issues-list');
  const empty   = document.getElementById('issues-empty');

  showEl(loading);
  list.innerHTML = '';
  hideEl(empty);

  try {
    const issues = await get(
      `/api/github/repos/${owner}/${repo}/issues?state=${state.currentIssueState}&per_page=50`
    );
    loading.style.display = 'none';

    if (!issues.length) {
      empty.style.display = 'flex';
      return;
    }

    list.innerHTML = issues.map(i => `
      <div class="issue-row" data-number="${Number(i.number)}">
        <div class="issue-row-icon">
          ${i.state === 'open'
            ? `<svg class="issue-open-icon" viewBox="0 0 16 16" fill="currentColor"><path d="M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z"/><path d="M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Z"/></svg>`
            : `<svg class="issue-closed-icon" viewBox="0 0 16 16" fill="currentColor"><path d="M11.28 6.78a.75.75 0 0 0-1.06-1.06L7.25 8.69 5.78 7.22a.75.75 0 0 0-1.06 1.06l2 2a.75.75 0 0 0 1.06 0l3.5-3.5Z"/><path d="M16 8A8 8 0 1 1 0 8a8 8 0 0 1 16 0Zm-1.5 0a6.5 6.5 0 1 0-13 0 6.5 6.5 0 0 0 13 0Z"/></svg>`
          }
        </div>
        <div class="issue-row-content">
          <div class="issue-row-title">${escHtml(i.title)}</div>
          <div class="issue-row-meta">
            <span>#${i.number}</span>
            <span>by ${escHtml(i.user)}</span>
            <span>${timeAgo(i.created_at)}</span>
            ${i.labels.map(l => labelChip(l)).join('')}
          </div>
        </div>
        <div class="issue-row-right">
          ${i.comments > 0 ? `<span style="font-size:12px;color:var(--text-muted)">💬 ${i.comments}</span>` : ''}
        </div>
      </div>
    `).join('');
    // SECURITY FIX: Avoid inline onclick handlers for dynamic issue rows to remove script injection sinks.
    list.querySelectorAll('.issue-row').forEach(row => {
      row.addEventListener('click', () => {
        openIssue(Number(row.dataset.number));
      });
    });
  } catch (err) {
    loading.style.display = 'none';
    toast(err.message, 'error');
  }
}

/* ─── Issue Detail ───────────────────────────────────────────── */
async function openIssue(number) {
  const { owner, repo } = state.currentRepo;
  showView('issue');
  document.getElementById('issue-breadcrumb-num').textContent = `#${number}`;
  document.getElementById('issue-display').style.opacity = '0.4';
  document.getElementById('edit-toggle-btn').style.display = '';
  document.getElementById('issue-edit').style.display = 'none';

  try {
    const issue = await get(`/api/github/repos/${owner}/${repo}/issues/${number}`);
    state.currentIssue = issue;
    renderIssue(issue);
  } catch (err) {
    toast(err.message, 'error');
    showView('issues');
  }
}

function renderIssue(issue) {
  // State badge
  const badge = document.getElementById('issue-state-badge');
  badge.textContent = issue.state.charAt(0).toUpperCase() + issue.state.slice(1);
  badge.className = `state-badge state-badge-${issue.state}`;

  document.getElementById('issue-title-display').textContent = issue.title;
  document.getElementById('issue-num-display').textContent = `#${issue.number}`;
  // SECURITY FIX: Restrict avatar URLs to safe schemes before assigning to src.
  document.getElementById('issue-avatar').src = safeUrl(issue.user_avatar);
  document.getElementById('issue-author').textContent = issue.user;
  document.getElementById('issue-date').textContent = timeAgo(issue.created_at);
  document.getElementById('issue-comments-count').textContent =
    `${issue.comments_count} comment${issue.comments_count !== 1 ? 's' : ''}`;

  // Labels
  const labelsEl = document.getElementById('issue-labels');
  labelsEl.innerHTML = issue.labels.map(l => labelChip(l)).join('');

  // Body — basic markdown render
  document.getElementById('issue-body-display').innerHTML =
    issue.body ? renderMarkdown(issue.body) : '<em style="color:var(--text-muted)">No description provided.</em>';

  document.getElementById('issue-display').style.opacity = '1';

  // Comments heading
  document.getElementById('comments-heading').textContent =
    `${issue.comments_count} Comment${issue.comments_count !== 1 ? 's' : ''}`;

  // Render comments
  const commentsList = document.getElementById('comments-list');
  commentsList.innerHTML = issue.comments.map(c => `
    <div class="comment-card">
      <div class="comment-header">
        <img class="avatar-md" src="${escAttr(safeUrl(c.user_avatar))}" alt="${escAttr(c.user)}" />
        <strong>${escHtml(c.user)}</strong>
        <span style="color:var(--text-muted);font-size:12px">${timeAgo(c.created_at)}</span>
      </div>
      <div class="comment-body markdown-body">${renderMarkdown(c.body)}</div>
    </div>
  `).join('');
}

function backToIssues() {
  showView('issues');
}

function openOnGitHub() {
  if (state.currentIssue) {
    const issueUrl = safeUrl(state.currentIssue.html_url);
    if (!issueUrl) {
      toast('Invalid issue URL', 'error');
      return;
    }
    // SECURITY FIX: Use noopener/noreferrer to prevent reverse-tabnabbing.
    window.open(issueUrl, '_blank', 'noopener,noreferrer');
  }
}

/* ─── Issue Editing ──────────────────────────────────────────── */
function toggleEdit() {
  const displayEl = document.getElementById('issue-display');
  const editEl    = document.getElementById('issue-edit');
  const btn       = document.getElementById('edit-toggle-btn');

  if (editEl.style.display === 'none') {
    // Switch to edit
    const issue = state.currentIssue;
    document.getElementById('edit-title').value = issue.title;
    document.getElementById('edit-body').value  = issue.body || '';
    state.editState = issue.state;
    selectState(issue.state);
    displayEl.style.display = 'none';
    editEl.style.display = 'block';
    btn.textContent = 'View Issue';
    btn.className = 'btn btn-secondary btn-sm';
    hideEl(document.getElementById('edit-error'));
    hideEl(document.getElementById('edit-success'));
  } else {
    cancelEdit();
  }
}

function cancelEdit() {
  document.getElementById('issue-display').style.display = 'block';
  document.getElementById('issue-edit').style.display = 'none';
  document.getElementById('edit-toggle-btn').textContent = 'Edit Issue';
  document.getElementById('edit-toggle-btn').className = 'btn btn-primary btn-sm';
}

function selectState(s) {
  state.editState = s;
  document.getElementById('state-open-btn').classList.toggle('active', s === 'open');
  document.getElementById('state-closed-btn').classList.toggle('active', s === 'closed');
}

async function saveIssueEdit() {
  const { owner, repo } = state.currentRepo;
  const number  = state.currentIssue.number;
  const title   = document.getElementById('edit-title').value.trim();
  const body    = document.getElementById('edit-body').value;
  const issState = state.editState;

  const errEl  = document.getElementById('edit-error');
  const succEl = document.getElementById('edit-success');
  const saveBtn = document.getElementById('save-btn');
  const saveTxt = document.getElementById('save-btn-text');

  hideEl(errEl); hideEl(succEl);

  if (!title) {
    showEl(errEl, 'Title cannot be empty');
    return;
  }

  saveTxt.textContent = 'Saving…';
  saveBtn.disabled = true;

  try {
    const updated = await patch(
      `/api/github/repos/${owner}/${repo}/issues/${number}`,
      { title, body, state: issState }
    );
    // Merge into state
    state.currentIssue = {
      ...state.currentIssue,
      title: updated.title,
      body: updated.body,
      state: updated.state,
    };
    showEl(succEl, 'Issue updated successfully!');
    toast('Issue updated!', 'success');
    setTimeout(() => {
      cancelEdit();
      renderIssue(state.currentIssue);
    }, 800);
  } catch (err) {
    showEl(errEl, err.message);
    toast('Update failed', 'error');
  } finally {
    saveTxt.textContent = 'Save Changes';
    saveBtn.disabled = false;
  }
}

/* ─── Comments ───────────────────────────────────────────────── */
async function submitComment() {
  const { owner, repo } = state.currentRepo;
  const number = state.currentIssue.number;
  const body = document.getElementById('new-comment-body').value.trim();
  const btn  = document.getElementById('comment-btn');
  const txt  = document.getElementById('comment-btn-text');
  const errEl = document.getElementById('comment-error');
  const succEl = document.getElementById('comment-success');

  hideEl(errEl); hideEl(succEl);

  if (!body) {
    showEl(errEl, 'Comment cannot be empty');
    return;
  }

  txt.textContent = 'Posting…';
  btn.disabled = true;

  try {
    const comment = await post(
      `/api/github/repos/${owner}/${repo}/issues/${number}/comments`,
      { body }
    );
    // Append comment to display
    const commentsList = document.getElementById('comments-list');
    const el = document.createElement('div');
    el.className = 'comment-card';
    // SECURITY FIX: Build comment header with DOM APIs to avoid attribute injection via untrusted avatar URLs.
    const header = document.createElement('div');
    header.className = 'comment-header';
    const avatar = document.createElement('img');
    avatar.className = 'avatar-md';
    avatar.src = safeUrl(comment.user_avatar);
    avatar.alt = comment.user || 'avatar';
    const author = document.createElement('strong');
    author.textContent = comment.user || '';
    const when = document.createElement('span');
    when.style.color = 'var(--text-muted)';
    when.style.fontSize = '12px';
    when.textContent = 'just now';
    header.append(avatar, author, when);
    const bodyEl = document.createElement('div');
    bodyEl.className = 'comment-body markdown-body';
    bodyEl.innerHTML = renderMarkdown(comment.body);
    el.append(header, bodyEl);
    commentsList.appendChild(el);
    document.getElementById('new-comment-body').value = '';
    // Update counter
    state.currentIssue.comments_count += 1;
    state.currentIssue.comments.push(comment);
    document.getElementById('issue-comments-count').textContent =
      `${state.currentIssue.comments_count} comment${state.currentIssue.comments_count !== 1 ? 's' : ''}`;
    document.getElementById('comments-heading').textContent =
      `${state.currentIssue.comments_count} Comment${state.currentIssue.comments_count !== 1 ? 's' : ''}`;
    toast('Comment posted!', 'success');
  } catch (err) {
    showEl(errEl, err.message);
    toast('Failed to post comment', 'error');
  } finally {
    txt.textContent = 'Post Comment';
    btn.disabled = false;
  }
}

/* ─── Helpers ─────────────────────────────────────────────────── */
function escHtml(str) {
  if (!str) return '';
  return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
            .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

function escAttr(str) {
  return escHtml(String(str || ''));
}

function safeUrl(url) {
  try {
    if (!url || !String(url).trim()) return '';
    const u = new URL(String(url), window.location.origin);
    // SECURITY FIX: Restrict dynamic URLs to http/https to prevent scriptable URL schemes.
    return (u.protocol === 'http:' || u.protocol === 'https:') ? u.href : '';
  } catch {
    return '';
  }
}

function safeHexColor(hex, fallback = '8b949e') {
  // SECURITY FIX: Enforce strict hex color format before interpolating into inline style attributes.
  return /^[0-9a-fA-F]{6}$/.test(String(hex || '')) ? hex : fallback;
}

function timeAgo(iso) {
  const diff = (Date.now() - new Date(iso)) / 1000;
  if (diff < 60)    return 'just now';
  if (diff < 3600)  return `${Math.floor(diff/60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff/3600)}h ago`;
  if (diff < 2592000) return `${Math.floor(diff/86400)}d ago`;
  return new Date(iso).toLocaleDateString();
}

function labelChip(label) {
  const color = safeHexColor(label.color);
  const bg = `#${color}`;
  // compute luminance for text color
  const hex = color;
  const r = parseInt(hex.slice(0,2),16)/255;
  const g = parseInt(hex.slice(2,4),16)/255;
  const b = parseInt(hex.slice(4,6),16)/255;
  const lum = 0.299*r + 0.587*g + 0.114*b;
  const fg = lum > 0.5 ? '#000' : '#fff';
  return `<span class="label-chip" style="background:${bg}22;color:${bg};border-color:${bg}55">${escHtml(label.name)}</span>`;
}

function showEl(el, text) {
  if (el) {
    el.style.display = 'block';
    if (text !== undefined) el.textContent = text;
  }
}
function hideEl(el) { if (el) el.style.display = 'none'; }

function setBtnLoading(btn, loading) {
  const textEl    = btn.querySelector('.btn-text');
  const spinnerEl = btn.querySelector('.btn-spinner');
  btn.disabled = loading;
  if (textEl)    textEl.style.display    = loading ? 'none' : '';
  if (spinnerEl) spinnerEl.style.display = loading ? '' : 'none';
}

/* ─── Basic Markdown renderer ────────────────────────────────── */
function renderMarkdown(text) {
  if (!text) return '';
  let html = escHtml(text);

  // Code blocks (```...```)
  html = html.replace(/```[\w]*\n?([\s\S]*?)```/g, (_, code) =>
    `<pre><code>${code.trim()}</code></pre>`);

  // Inline code
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

  // Headers
  html = html.replace(/^######\s+(.+)$/gm, '<h6>$1</h6>');
  html = html.replace(/^#####\s+(.+)$/gm,  '<h5>$1</h5>');
  html = html.replace(/^####\s+(.+)$/gm,   '<h4>$1</h4>');
  html = html.replace(/^###\s+(.+)$/gm,    '<h3>$1</h3>');
  html = html.replace(/^##\s+(.+)$/gm,     '<h2>$1</h2>');
  html = html.replace(/^#\s+(.+)$/gm,      '<h1>$1</h1>');

  // Bold & italic
  html = html.replace(/\*\*\*(.+?)\*\*\*/g, '<strong><em>$1</em></strong>');
  html = html.replace(/\*\*(.+?)\*\*/g,     '<strong>$1</strong>');
  html = html.replace(/\*(.+?)\*/g,         '<em>$1</em>');
  html = html.replace(/__(.+?)__/g,         '<strong>$1</strong>');
  html = html.replace(/_(.+?)_/g,           '<em>$1</em>');

  // Blockquote
  html = html.replace(/^&gt;\s+(.+)$/gm, '<blockquote>$1</blockquote>');

  // HR
  html = html.replace(/^---+$/gm, '<hr>');

  // Links
  html = html.replace(/\[([^\]]+)\]\((https?:\/\/[^\)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');

  // Lists
  html = html.replace(/^[-*]\s+(.+)$/gm, '<li>$1</li>');
  html = html.replace(/(<li>[\s\S]*?<\/li>)/g, '<ul>$1</ul>');

  // Newlines → breaks (but not inside HTML tags/blocks)
  html = html.replace(/\n\n+/g, '</p><p>');
  html = html.replace(/\n/g, '<br>');

  return `<p>${html}</p>`;
}

/* ─── Language colors (subset) ──────────────────────────────── */
const LANG_COLORS = {
  JavaScript: '#f1e05a', TypeScript: '#3178c6', Python: '#3572A5',
  Java: '#b07219', Go: '#00ADD8', Rust: '#dea584', Ruby: '#701516',
  'C++': '#f34b7d', C: '#555555', 'C#': '#178600', PHP: '#4F5D95',
  Shell: '#89e051', HTML: '#e34c26', CSS: '#563d7c', Vue: '#41b883',
  Kotlin: '#A97BFF', Swift: '#F05138', Dart: '#00B4AB', Scala: '#c22d40',
};

function langColor(lang) {
  return LANG_COLORS[lang] || '#8b949e';
}

/* ─── Version footer ─────────────────────────────────────────── */
async function loadVersion() {
  const versionText = document.getElementById('version-text');
  try {
    const v = await get('/api/version');
    const stamp = v.date
      ? `${escHtml(v.commit)} • ${escHtml(v.date)}`
      : escHtml(v.commit);
    const dot = document.createElement('span');
    dot.className = 'version-dot';
    const text = document.createElement('span');
    text.textContent = `Build ${stamp}`;
    versionText.replaceChildren(dot, text);
  } catch (e) {
    versionText.textContent = 'Build unknown';
  }
}

/* ─── Boot ───────────────────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', () => {
  checkAuthStatus();
  loadVersion();
});
