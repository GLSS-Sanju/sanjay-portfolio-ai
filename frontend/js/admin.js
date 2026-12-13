(function () {
  const loginView = document.getElementById('login-view');
  const dashView = document.getElementById('dash-view');
  const loginErr = document.getElementById('login-err');
  const loginBtn = document.getElementById('login-btn');
  const statusMsg = document.getElementById('status-msg');
  const pwInput = document.getElementById('password');
  const togglePw = document.getElementById('toggle-pw');

  let csrfToken = '';
  let currentPage = 1;

  function cell(text) {
    const td = document.createElement('td');
    td.textContent = text == null ? '' : String(text);
    return td;
  }

  function emptyRow(tbody, cols, msg) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = cols;
    td.textContent = msg || 'No data yet.';
    td.style.color = '#94a3b8';
    tr.appendChild(td);
    tbody.appendChild(tr);
  }

  function fmtTime(iso) {
    return iso ? String(iso).replace('T', ' ').slice(0, 19) + ' UTC' : '';
  }

  function setStatus(text, isErr) {
    statusMsg.textContent = text || '';
    statusMsg.style.color = isErr ? '#fca5a5' : '#16c098';
  }

  if (togglePw && pwInput) {
    togglePw.addEventListener('click', () => {
      const hidden = pwInput.type === 'password';
      pwInput.type = hidden ? 'text' : 'password';
      togglePw.textContent = hidden ? 'Hide' : 'Show';
      togglePw.setAttribute('aria-pressed', String(hidden));
    });
  }

  async function deleteRecord(table, id) {
    const res = await fetch(`/api/admin/records/${encodeURIComponent(table)}/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      headers: { 'X-CSRF-Token': csrfToken },
      credentials: 'same-origin',
    });
    const d = await res.json().catch(() => ({}));
    if (res.ok) {
      setStatus(`Deleted #${id} from ${table}.`, false);
      loadDashboard();
    } else {
      setStatus(d.message || 'Delete failed.', true);
    }
  }

  function makeDeleteBtn(table, id) {
    const td = document.createElement('td');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'ghost btn-sm';
    btn.textContent = 'Delete';
    btn.addEventListener('click', () => deleteRecord(table, id));
    td.appendChild(btn);
    return td;
  }

  async function loadDashboard() {
    const q = encodeURIComponent((document.getElementById('filter-q').value || '').trim());
    const from = encodeURIComponent(document.getElementById('filter-from').value || '');
    const to = encodeURIComponent(document.getElementById('filter-to').value || '');
    const url = `/api/admin/dashboard?page=${currentPage}&per_page=50&q=${q}&from=${from}&to=${to}`;

    let res;
    try {
      res = await fetch(url, { credentials: 'same-origin' });
    } catch (e) {
      setStatus('Network error loading dashboard. Check connection and retry.', true);
      return;
    }
    if (res.status === 401) {
      dashView.classList.add('hidden');
      loginView.classList.remove('hidden');
      return;
    }
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      setStatus(errData.message || 'Failed to load dashboard.', true);
      return;
    }

    const data = await res.json();
    document.getElementById('s-chats').textContent = data.stats.total_chats;
    document.getElementById('s-sessions').textContent = data.stats.unique_sessions;
    document.getElementById('s-qs').textContent = data.stats.tracked_questions;
    document.getElementById('s-consents').textContent = data.stats.accepted_consents;
    document.getElementById('s-learned').textContent = data.stats.learned_count || 0;
    const nn = data.stats.neural_network || {};
    document.getElementById('s-nn').textContent = nn.trained
      ? `${nn.architecture} · loss ${nn.last_loss}`
      : 'Not trained';

    const pg = data.pagination || { page: 1, per_page: 50, total_chats: 0 };
    const totalPages = Math.max(1, Math.ceil((pg.total_chats || 0) / (pg.per_page || 50)));
    document.getElementById('page-info').textContent = `Page ${pg.page} of ${totalPages}`;
    document.getElementById('btn-prev').disabled = pg.page <= 1;
    document.getElementById('btn-next').disabled = pg.page >= totalPages;

    const tbLearned = document.getElementById('tb-learned');
    tbLearned.innerHTML = '';
    if (!data.learned || data.learned.length === 0) {
      emptyRow(tbLearned, 4, 'No data yet.');
    } else {
      data.learned.forEach(l => {
        const tr = document.createElement('tr');
        tr.append(cell(fmtTime(l.created_at)), cell(l.question), cell(l.answer), makeDeleteBtn('learned', l.id));
        tbLearned.appendChild(tr);
      });
    }

    const tbQs = document.getElementById('tb-qs');
    tbQs.innerHTML = '';
    if (!data.top_questions || data.top_questions.length === 0) {
      emptyRow(tbQs, 3, 'No data yet.');
    } else {
      data.top_questions.forEach(q => {
        const tr = document.createElement('tr');
        tr.append(cell(q.question), cell(q.hit_count), cell(fmtTime(q.last_asked)));
        tbQs.appendChild(tr);
      });
    }

    const tbChats = document.getElementById('tb-chats');
    tbChats.innerHTML = '';
    if (!data.chats || data.chats.length === 0) {
      emptyRow(tbChats, 5, 'No data yet.');
    } else {
      data.chats.forEach(c => {
        const tr = document.createElement('tr');
        tr.append(cell(fmtTime(c.timestamp)), cell(c.session_id), cell(c.user_message), cell(c.agent_response), makeDeleteBtn('chats', c.id));
        tbChats.appendChild(tr);
      });
    }

    const tbConsents = document.getElementById('tb-consents');
    tbConsents.innerHTML = '';
    if (!data.consents || data.consents.length === 0) {
      emptyRow(tbConsents, 6, 'No data yet.');
    } else {
      data.consents.forEach(k => {
        const tr = document.createElement('tr');
        tr.append(cell(fmtTime(k.timestamp)), cell(k.ip_address), cell(k.page), cell(k.cookies_info), cell(k.user_agent), makeDeleteBtn('consents', k.id));
        tbConsents.appendChild(tr);
      });
    }

    const tbAudits = document.getElementById('tb-audits');
    tbAudits.innerHTML = '';
    if (!data.audits || data.audits.length === 0) {
      emptyRow(tbAudits, 5, 'No audit events yet.');
    } else {
      data.audits.forEach(a => {
        const tr = document.createElement('tr');
        tr.append(cell(fmtTime(a.timestamp)), cell(a.actor), cell(a.action), cell(a.result), cell(a.ip_masked));
        tbAudits.appendChild(tr);
      });
    }

    loginView.classList.add('hidden');
    dashView.classList.remove('hidden');
  }

  document.getElementById('login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    loginErr.textContent = '';
    loginBtn.disabled = true;
    loginBtn.textContent = 'Signing in...';
    const username = document.getElementById('username').value.trim();
    const password = pwInput.value;
    try {
      const res = await fetch('/api/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        loginErr.textContent = data.message || 'Sign in failed.';
        return;
      }
      csrfToken = data.csrf_token || '';
      document.getElementById('admin-user').textContent = data.user || username;
      pwInput.value = '';
      currentPage = 1;
      loadDashboard();
    } catch (err) {
      loginErr.textContent = 'Network error. Please retry.';
    } finally {
      loginBtn.disabled = false;
      loginBtn.textContent = 'Sign In';
    }
  });

  document.getElementById('learn-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const qEl = document.getElementById('learn-q');
    const aEl = document.getElementById('learn-a');
    const q = qEl.value.trim();
    const a = aEl.value.trim();
    if (!q || !a) return;
    setStatus('Training neural network...', false);
    const res = await fetch('/api/admin/learn', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
      credentials: 'same-origin',
      body: JSON.stringify({ question: q, answer: a }),
    });
    const d = await res.json().catch(() => ({}));
    if (res.ok) {
      qEl.value = '';
      aEl.value = '';
      setStatus(`Learned & retrained (${d.neural_network?.architecture || 'MLP'})`, false);
      loadDashboard();
    } else {
      setStatus(d.message || 'Failed to save.', true);
    }
  });

  document.getElementById('btn-filter').addEventListener('click', () => {
    currentPage = 1;
    loadDashboard();
  });
  document.getElementById('btn-prev').addEventListener('click', () => {
    if (currentPage > 1) { currentPage -= 1; loadDashboard(); }
  });
  document.getElementById('btn-next').addEventListener('click', () => {
    currentPage += 1;
    loadDashboard();
  });

  document.getElementById('btn-refresh').addEventListener('click', () => {
    setStatus('', false);
    loadDashboard();
  });

  document.getElementById('btn-logout').addEventListener('click', async () => {
    await fetch('/api/admin/logout', {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      credentials: 'same-origin',
    });
    csrfToken = '';
    dashView.classList.add('hidden');
    loginView.classList.remove('hidden');
  });

  document.getElementById('btn-rebuild').addEventListener('click', async () => {
    setStatus('Rebuilding...', false);
    const res = await fetch('/api/admin/rebuild-dataset', {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      credentials: 'same-origin',
    });
    const data = await res.json().catch(() => ({}));
    setStatus(
      res.ok
        ? `Rebuilt (${data.manifest.counts.qna_pairs} Q&A, ${data.manifest.compressed_bytes} bytes)`
        : (data.message || 'Rebuild failed'),
      !res.ok
    );
    if (res.ok) loadDashboard();
  });

  document.getElementById('btn-retention').addEventListener('click', async () => {
    setStatus('Running 90-day retention purge...', false);
    const res = await fetch('/api/admin/retention', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
      credentials: 'same-origin',
      body: JSON.stringify({ days: 90 }),
    });
    const d = await res.json().catch(() => ({}));
    setStatus(res.ok ? `Retention complete: ${d.removed} old rows removed.` : (d.message || 'Purge failed'), !res.ok);
    if (res.ok) loadDashboard();
  });

  document.querySelectorAll('[data-export]').forEach(btn => {
    btn.addEventListener('click', () => {
      window.location.href = `/api/admin/export.csv?type=${encodeURIComponent(btn.dataset.export)}`;
    });
  });

  fetch('/api/admin/me', { credentials: 'same-origin' })
    .then(r => r.ok ? r.json() : null)
    .then(info => {
      if (info && info.authenticated) {
        csrfToken = info.csrf_token || '';
        document.getElementById('admin-user').textContent = info.user || 'admin';
        loadDashboard();
      }
    })
    .catch(() => {});
})();
