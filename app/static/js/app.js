/* FinVault Web SPA Controller — Exact parity with PySide6 desktop FinVault */
(() => {
  'use strict';

  const NAV_ITEMS = [
    { key: 'dashboard', label: 'Dashboard', icon: 'layout_dashboard' },
    { key: 'transactions', label: 'Transactions', icon: 'arrow_left_right' },
    { key: 'accounts', label: 'Accounts', icon: 'wallet' },
    { key: 'budgets', label: 'Budgets', icon: 'pie_chart' },
    { key: 'goals', label: 'Savings Goals', icon: 'target' },
    { key: 'bills', label: 'Recurring Bills', icon: 'calendar_clock' },
    { key: 'analytics', label: 'Analytics', icon: 'bar_chart' },
    { key: 'reports', label: 'Reports', icon: 'file_text' },
    { key: 'settings', label: 'Settings', icon: 'settings' },
  ];

  const MONTH_NAMES = [
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December',
  ];
  const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  const state = {
    meta: null,
    user: null,
    theme: localStorage.getItem('fv_theme') || 'dark',
    page: 'dashboard',
    month: currentMonthISO(),
    cfMonths: 6,
    anMonths: 12,
    accounts: [],
    categories: [],
    showArchivedAccounts: false,
    settingsTab: 'categories',
    catFilter: 'expense',
    lastTxCat: { expense: null, income: null },
    txFilters: {
      search: '',
      tx_type: '',
      category_id: '',
      account_id: '',
      range: 'month',
      date_from: '',
      date_to: '',
      sort_by: 'tx_date',
      sort_dir: 'DESC',
      page: 0,
      page_size: 25,
    },
    unreadAlerts: 0,
    lastChartData: null,
    toastTimer: null,
    lookupsAt: 0,
    pendingReqs: 0,
  };

  // ==================== HELPERS & FORMATTERS ====================
  function escapeHtml(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function currentMonthISO() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  }

  function todayISO() {
    if (state.meta?.today) return state.meta.today;
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  function monthLabel(ym, short = false) {
    const [y, m] = (ym || currentMonthISO()).split('-').map(Number);
    return `${(short ? MONTH_SHORT : MONTH_NAMES)[(m || 1) - 1]} ${y}`;
  }

  function shiftMonth(ym, delta) {
    const [y, m] = ym.split('-').map(Number);
    const d = new Date(y, m - 1 + delta, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  }

  function monthBounds(ym) {
    const [y, m] = ym.split('-').map(Number);
    const last = new Date(y, m, 0).getDate();
    return {
      from: `${y}-${String(m).padStart(2, '0')}-01`,
      to: `${y}-${String(m).padStart(2, '0')}-${String(last).padStart(2, '0')}`,
    };
  }

  function _indianGroup(intStr) {
    if (intStr.length <= 3) return intStr;
    const last3 = intStr.slice(-3);
    const rest = intStr.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',');
    return `${rest},${last3}`;
  }

  function formatINR(paise, showPaise = false, showSign = false) {
    const n = Math.round(Number(paise || 0));
    const neg = n < 0;
    const abs = Math.abs(n);
    const rupees = Math.floor(abs / 100);
    const rem = abs % 100;
    const formatted = showPaise
      ? `${_indianGroup(String(rupees))}.${String(rem).padStart(2, '0')}`
      : _indianGroup(String(Math.round(abs / 100)));
    const sign = neg ? '-' : (showSign && n > 0 ? '+' : '');
    return `${sign}₹${formatted}`;
  }

  function formatINRCompact(paise) {
    const n = Number(paise || 0) / 100;
    const neg = n < 0;
    const abs = Math.abs(n);
    let out = '';
    if (abs >= 1e7) out = `₹${(abs / 1e7).toFixed(abs >= 1e8 ? 1 : 2)}Cr`;
    else if (abs >= 1e5) out = `₹${(abs / 1e5).toFixed(abs >= 1e6 ? 1 : 2)}L`;
    else if (abs >= 1e3) out = `₹${(abs / 1e3).toFixed(abs >= 1e4 ? 1 : 1)}K`;
    else out = `₹${Math.round(abs)}`;
    return neg ? `-${out}` : out;
  }

  function paiseToInput(paise) {
    const n = Number(paise || 0);
    if (n === 0) return '';
    return (n / 100).toFixed(n % 100 === 0 ? 0 : 2);
  }

  function parseRupeePreview(raw) {
    const cleaned = String(raw ?? '').replace(/[₹,\s]/g, '');
    if (!cleaned || isNaN(Number(cleaned))) return null;
    return Math.round(Number(cleaned) * 100);
  }

  function initials(name) {
    const parts = String(name || 'FV').trim().split(/\s+/);
    return (parts[0]?.[0] || 'F').toUpperCase() + (parts[1]?.[0] || parts[0]?.[1] || '').toUpperCase();
  }

  function accTypeLabel(key) {
    const found = (state.meta?.account_types || []).find((p) => p[0] === key);
    return found ? found[1] : key;
  }

  function freqLabel(key) {
    const found = (state.meta?.frequencies || []).find((p) => p[0] === key);
    return found ? found[1] : key;
  }

  function deltaBadge(pct, inverse = false) {
    if (pct === null || pct === undefined) {
      return `<span class="badge" style="background:var(--primary-soft);color:var(--primary-text)">New</span>`;
    }
    const v = Number(pct);
    const up = v >= 0;
    const good = inverse ? !up : up;
    const bg = v === 0 ? 'var(--surface-hover)' : (good ? 'var(--success-soft)' : 'var(--danger-soft)');
    const col = v === 0 ? 'var(--text-secondary)' : (good ? 'var(--success)' : 'var(--danger)');
    const arrow = v === 0 ? '' : (up ? '▲ ' : '▼ ');
    return `<span class="badge tabular" style="background:${bg};color:${col}">${arrow}${Math.abs(v).toFixed(1)}% MoM</span>`;
  }

  function badge(text, color, softBg) {
    return `<span class="badge" style="background:${softBg || `${color}22`};color:${color}">${escapeHtml(text)}</span>`;
  }

  function evalPasswordLocal(pw) {
    if (!pw) return { score: 0, label: '', color: '#64748B' };
    if (pw.length < 6) return { score: 1, label: 'Too short', color: '#F43F5E' };
    let score = 0;
    if (pw.length >= 8) score++;
    if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score++;
    if (/\d/.test(pw)) score++;
    if (/[^A-Za-z0-9]/.test(pw) || pw.length >= 12) score++;
    if (score <= 1) return { score: 1, label: 'Weak', color: '#F43F5E' };
    if (score === 2) return { score: 2, label: 'Fair', color: '#F59E0B' };
    if (score === 3) return { score: 3, label: 'Good', color: '#10B981' };
    return { score: 4, label: 'Strong', color: '#06B6D4' };
  }

  window.FV_ESC = escapeHtml;
  window.FV_INR = formatINR;
  window.FV_INR_COMPACT = formatINRCompact;

  function _setLoading(delta) {
    state.pendingReqs = Math.max(0, (state.pendingReqs || 0) + delta);
    let bar = document.getElementById('fv-top-loader');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'fv-top-loader';
      document.body.appendChild(bar);
    }
    bar.classList.toggle('active', state.pendingReqs > 0);
  }

  // ==================== API & THEME ====================
  async function api(path, opts = {}) {
    const fetchOpts = {
      method: opts.method || 'GET',
      credentials: 'same-origin',
      headers: { ...(opts.headers || {}) },
    };
    if (opts.body !== undefined) {
      if (opts.body instanceof FormData) {
        fetchOpts.body = opts.body;
      } else {
        fetchOpts.headers['Content-Type'] = 'application/json';
        fetchOpts.body = JSON.stringify(opts.body);
      }
    }
    _setLoading(1);
    let res;
    try {
      res = await fetch(path, fetchOpts);
    } finally {
      _setLoading(-1);
    }
    let data = null;
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      data = await res.json();
    } else {
      data = await res.text();
    }
    if (!res.ok) {
      if (res.status === 401 && !opts.allow401 && state.user) {
        state.user = null;
        showAuthView();
      }
      const msg = (data && data.detail) || (typeof data === 'string' && data) || `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  }

  function applyTheme(theme, saveRemote = false) {
    state.theme = theme === 'light' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', state.theme);
    localStorage.setItem('fv_theme', state.theme);
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute('content', state.theme === 'light' ? '#FFFFFF' : '#090D16');
    const tb = document.getElementById('theme-btn');
    if (tb) tb.innerHTML = icon(state.theme === 'dark' ? 'sun' : 'moon', 17);
    const authTheme = document.getElementById('auth-theme-btn');
    if (authTheme) authTheme.innerHTML = icon(state.theme === 'dark' ? 'sun' : 'moon', 17);
    if (saveRemote && state.user) {
      api('/api/auth/theme', { method: 'PUT', body: { theme: state.theme } }).catch(() => {});
    }
    if (state.user && !document.getElementById('app-shell').classList.contains('hidden')) {
      rerenderChartsOnly();
    }
  }

  function showToast(msg, level = 'info', actionText = '', actionCb = null) {
    const root = document.getElementById('toast-root');
    if (state.toastTimer) clearTimeout(state.toastTimer);
    root.innerHTML = `<div class="toast ${escapeHtml(level)}">
      <span>${escapeHtml(msg)}</span>
      ${actionText ? `<button id="toast-action">${escapeHtml(actionText)}</button>` : ''}
    </div>`;
    if (actionText && actionCb) {
      document.getElementById('toast-action').onclick = () => {
        root.innerHTML = '';
        actionCb();
      };
    }
    state.toastTimer = setTimeout(() => { root.innerHTML = ''; }, actionText ? 6500 : 3400);
  }

  function openModal({ title, bodyHtml, footHtml = '', wide = false, onOpen = null }) {
    window.FVCharts?.hideChartTooltip();
    const root = document.getElementById('modal-root');
    root.innerHTML = `<div class="modal-backdrop" id="active-modal-bd">
      <div class="modal-card ${wide ? 'wide' : ''}" role="dialog" aria-modal="true">
        <div class="modal-head">
          <h3>${escapeHtml(title)}</h3>
          <button class="btn btn-icon" id="modal-close-x" aria-label="Close">${icon('x', 17)}</button>
        </div>
        <div class="modal-body">${bodyHtml}</div>
        ${footHtml ? `<div class="modal-foot">${footHtml}</div>` : ''}
      </div>
    </div>`;
    const bd = document.getElementById('active-modal-bd');
    document.getElementById('modal-close-x').onclick = closeModal;
    bd.addEventListener('click', (e) => {
      if (e.target === bd) {
        if (window.FVDatePicker?.hasOpenPopover()) { window.FVDatePicker.closePopovers(); return; }
        closeModal();
      }
    });
    window.FVDatePicker?.enhanceDateInputs(bd);
    if (onOpen) onOpen(bd);
  }

  function closeModal() {
    window.FVDatePicker?.closePopovers();
    document.getElementById('modal-root').innerHTML = '';
  }

  function confirmModal(title, message, confirmText = 'Confirm', danger = true) {
    return new Promise((resolve) => {
      openModal({
        title,
        bodyHtml: `<p class="muted" style="line-height:1.55">${escapeHtml(message)}</p>`,
        footHtml: `<button class="btn btn-secondary" id="cfm-no">Cancel</button>
          <button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" id="cfm-yes">${escapeHtml(confirmText)}</button>`,
        onOpen: () => {
          document.getElementById('cfm-no').onclick = () => { closeModal(); resolve(false); };
          document.getElementById('cfm-yes').onclick = () => { closeModal(); resolve(true); };
        },
      });
    });
  }

  function closeDrawer() {
    document.getElementById('sidebar').classList.remove('open');
    document.getElementById('drawer-backdrop').classList.remove('open');
  }

  function openDrawer() {
    document.getElementById('sidebar').classList.add('open');
    document.getElementById('drawer-backdrop').classList.add('open');
  }

  // ==================== SPLASH BOOT ====================
  async function runSplash() {
    const splash = document.getElementById('splash');
    const fill = document.getElementById('splash-fill');
    const status = document.getElementById('splash-status');
    let skipped = false;
    splash.onclick = () => { skipped = true; };

    const steps = [
      [25, 'Initializing secure INR ledger…'],
      [55, 'Loading FinVault analytics & ML engine…'],
      [82, 'Verifying session & vault integrity…'],
      [100, 'Ready!'],
    ];

    const bootPromise = (async () => {
      try { state.meta = await api('/api/meta', { allow401: true }); } catch {}
      if (state.meta?.current_month) state.month = state.meta.current_month;
      try {
        const me = await api('/api/auth/me', { allow401: true });
        state.user = me.user;
      } catch {
        state.user = null;
      }
    })();

    for (const [pct, txt] of steps) {
      if (skipped) break;
      fill.style.width = `${pct}%`;
      status.textContent = txt;
      await new Promise((r) => setTimeout(r, 420));
    }
    await bootPromise;
    fill.style.width = '100%';
    splash.classList.add('fade-out');
    setTimeout(() => splash.classList.add('hidden'), 360);

    if (state.user) {
      applyTheme(state.user.theme || state.theme);
      await enterApp();
    } else {
      applyTheme(state.theme);
      showAuthView();
    }
  }

  // ==================== AUTH VIEW ====================
  function showAuthView(mode = 'login') {
    document.getElementById('app-shell').classList.add('hidden');
    document.getElementById('alerts-pop').classList.add('hidden');
    const view = document.getElementById('auth-view');
    view.classList.remove('hidden');

    const demoName = state.meta?.demo_name || 'Bhargav Patel';
    const demoEmail = state.meta?.demo_email || 'demo@finvault.in';
    const remembered = localStorage.getItem('fv_remember_email') || '';

    view.innerHTML = `
      <div class="auth-hero">
        <div class="brand-row">
          <img src="/static/finvault_logo.svg" alt="FinVault Logo" />
          <div>
            <div class="brand-name">FinVault</div>
            <div class="brand-sub">PERSONAL FINANCE SUITE</div>
          </div>
        </div>
        <div>
          <h1 class="hero-h1">Master every rupee<br/>with crystal clarity.</h1>
          <p class="hero-p">Track accounts, control budgets, automate bills, forecast spending with ML, and export audit-ready INR reports — on laptop &amp; mobile.</p>
          <div class="hero-preview">
            <div class="hero-preview-top"><span>NET WORTH OVERVIEW</span><span class="up">▲ 14.8% YoY</span></div>
            <div class="hero-preview-val tabular">₹15,48,274</div>
            <div id="hero-spark"></div>
            <div class="hero-preview-bot"><span>Savings Rate: 38.4%</span><span class="score">Health Score: 92 / 100</span></div>
          </div>
          <div class="hero-features">
            <div class="hero-feat">${icon('shield', 18, '#818CF8')} Exact Paise Ledger &amp; Scrypt Security</div>
            <div class="hero-feat">${icon('sparkles', 18, '#818CF8')} ML Spending Forecast &amp; Smart Insights</div>
            <div class="hero-feat">${icon('file_text', 18, '#818CF8')} Vector PDF &amp; Formula-Driven Excel Reports</div>
          </div>
        </div>
        <div class="hero-foot">Smart Personal Finance &amp; Wealth Manager • INR (₹) • ${escapeHtml(state.meta?.db_backend === 'postgres' ? 'PostgreSQL Cloud Vault' : 'SQLite Local Vault')}</div>
      </div>

      <div class="auth-panel">
        <div class="auth-top">
          <div class="mobile-auth-brand">
            <img src="/static/finvault_logo.svg" alt="FinVault" />
            <div>
              <div class="bn">FinVault</div>
              <div class="bt">INR FINANCE SUITE</div>
            </div>
          </div>
          <button id="auth-theme-btn" class="btn btn-icon" title="Toggle theme">${icon(state.theme === 'dark' ? 'sun' : 'moon', 17)}</button>
        </div>
        <div class="auth-box">
          <h2 id="auth-h2">${mode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
          <div class="sub" id="auth-sub">${mode === 'login' ? 'Sign in to access your INR financial dashboard.' : 'Start tracking every rupee privately in seconds.'}</div>
          <div class="seg-control">
            <button class="seg-btn ${mode === 'login' ? 'active' : ''}" data-auth-tab="login">Sign In</button>
            <button class="seg-btn ${mode === 'register' ? 'active' : ''}" data-auth-tab="register">Create Account</button>
          </div>
          <div id="auth-err" class="banner-error hidden"></div>
          <form id="auth-form">
            <div class="field ${mode === 'login' ? 'hidden' : ''}" id="f-name">
              <label>Full Name</label>
              <input id="au-name" type="text" placeholder="e.g. Bhargav Patel" />
            </div>
            <div class="field">
              <label>Email Address</label>
              <input id="au-email" type="email" placeholder="you@example.com" value="${escapeHtml(mode === 'login' ? remembered : '')}" required />
            </div>
            <div class="field">
              <label>Password</label>
              <div class="pw-wrap">
                <input id="au-pass" type="password" placeholder="${mode === 'login' ? 'Enter your password' : 'Min 8 chars, letters & numbers'}" required />
                <button type="button" id="pw-eye" class="btn btn-icon" title="Show/Hide">${icon('eye', 16)}</button>
              </div>
              <div class="strength-row ${mode === 'login' ? 'hidden' : ''}" id="pw-str-row">
                <div class="strength-bars" id="pw-bars"><span></span><span></span><span></span><span></span></div>
                <span class="strength-lbl" id="pw-str-lbl"></span>
              </div>
            </div>
            <div class="field ${mode === 'login' ? 'hidden' : ''}" id="f-inc">
              <label>Monthly Income Target (₹, optional)</label>
              <input id="au-inc" type="text" inputmode="decimal" placeholder="e.g. 85000" />
            </div>
            <div class="field ${mode === 'login' ? '' : 'hidden'}" id="f-rem">
              <label class="chk-label"><input type="checkbox" id="au-rem" ${remembered ? 'checked' : ''} /> Remember my email address</label>
            </div>
            <button type="submit" id="auth-submit" class="btn btn-primary btn-block" style="margin-top:6px;padding:11px">
              ${mode === 'login' ? 'Sign In to Dashboard' : 'Create Free Account'}
            </button>
          </form>
          <div class="or-divider">OR</div>
          <button type="button" id="demo-btn" class="btn btn-secondary btn-block" style="padding:10px">
            ${icon('sparkles', 16, 'var(--primary-text)')} Try Demo Account (${escapeHtml(demoName)})
          </button>
          <div class="demo-hint">Demo login: ${escapeHtml(demoEmail)} • 12 months of realistic ₹ INR data</div>
        </div>
      </div>
    `;

    document.getElementById('hero-spark').innerHTML = FVCharts.sparklineSVG(
      [1120000, 1180000, 1210000, 1190000, 1265000, 1340000, 1410000, 1485000, 1548274],
      '#10B981', 390, 46
    );
    document.getElementById('hero-spark').querySelector('svg').style.width = '100%';
    document.getElementById('auth-theme-btn').onclick = () => applyTheme(state.theme === 'dark' ? 'light' : 'dark');
    view.querySelectorAll('[data-auth-tab]').forEach((b) => {
      b.onclick = () => showAuthView(b.dataset.authTab);
    });
    const pw = document.getElementById('au-pass');
    document.getElementById('pw-eye').onclick = () => {
      const isPw = pw.type === 'password';
      pw.type = isPw ? 'text' : 'password';
      document.getElementById('pw-eye').innerHTML = icon(isPw ? 'eye_off' : 'eye', 16);
    };
    pw.addEventListener('input', () => {
      const st = evalPasswordLocal(pw.value);
      document.querySelectorAll('#pw-bars span').forEach((s, i) => {
        s.style.background = i < st.score ? st.color : 'var(--border)';
      });
      const lbl = document.getElementById('pw-str-lbl');
      lbl.textContent = st.label;
      lbl.style.color = st.color;
    });

    const errBox = document.getElementById('auth-err');
    document.getElementById('auth-form').onsubmit = async (e) => {
      e.preventDefault();
      errBox.classList.add('hidden');
      const btn = document.getElementById('auth-submit');
      btn.disabled = true;
      try {
        const email = document.getElementById('au-email').value.trim();
        const password = pw.value;
        if (mode === 'login') {
          const res = await api('/api/auth/login', { method: 'POST', body: { email, password }, allow401: true });
          if (document.getElementById('au-rem').checked) localStorage.setItem('fv_remember_email', email);
          else localStorage.removeItem('fv_remember_email');
          state.user = res.user;
        } else {
          const full_name = document.getElementById('au-name').value.trim();
          const monthly_income_target = document.getElementById('au-inc').value.trim() || '0';
          const res = await api('/api/auth/register', { method: 'POST', body: { full_name, email, password, monthly_income_target }, allow401: true });
          state.user = res.user;
        }
        applyTheme(state.user.theme || state.theme);
        await enterApp();
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove('hidden');
      } finally {
        btn.disabled = false;
      }
    };

    document.getElementById('demo-btn').onclick = async () => {
      const b = document.getElementById('demo-btn');
      b.disabled = true;
      errBox.classList.add('hidden');
      try {
        const res = await api('/api/auth/demo', { method: 'POST', allow401: true });
        state.user = res.user;
        applyTheme(state.user.theme || state.theme);
        await enterApp();
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove('hidden');
      } finally {
        b.disabled = false;
      }
    };
  }

  // ==================== APP SHELL ====================
  function buildShellChrome() {
    document.getElementById('nav-list').innerHTML = NAV_ITEMS.map((it) => `
      <button class="nav-item ${state.page === it.key ? 'active' : ''}" data-nav="${it.key}">
        ${icon(it.icon, 18)}<span>${escapeHtml(it.label)}</span>
      </button>`).join('');
    document.querySelectorAll('[data-nav]').forEach((b) => {
      b.onclick = () => { navigate(b.dataset.nav); closeDrawer(); };
    });

    document.getElementById('mobile-nav').innerHTML = `
      <button class="mnav-btn ${state.page === 'dashboard' ? 'active' : ''}" data-mnav="dashboard">${icon('layout_dashboard', 20)}<span>Home</span></button>
      <button class="mnav-btn ${state.page === 'transactions' ? 'active' : ''}" data-mnav="transactions">${icon('arrow_left_right', 20)}<span>Txns</span></button>
      <button class="mnav-fab" id="mnav-add" aria-label="Add Transaction">${icon('plus', 22, '#FFFFFF')}</button>
      <button class="mnav-btn ${state.page === 'budgets' ? 'active' : ''}" data-mnav="budgets">${icon('pie_chart', 20)}<span>Budgets</span></button>
      <button class="mnav-btn ${state.page === 'analytics' ? 'active' : ''}" data-mnav="analytics">${icon('bar_chart', 20)}<span>Stats</span></button>
    `;
    document.querySelectorAll('[data-mnav]').forEach((b) => {
      b.onclick = () => navigate(b.dataset.mnav);
    });
    document.getElementById('mnav-add').onclick = () => openTxModal();

    document.getElementById('user-avatar').textContent = initials(state.user?.full_name);
    document.getElementById('user-name').textContent = state.user?.full_name || '';
    document.getElementById('user-email').textContent = state.user?.email || '';
    document.getElementById('logout-btn').innerHTML = icon('logout', 16);
    document.getElementById('menu-btn').innerHTML = icon('menu', 18);
    document.getElementById('month-prev').innerHTML = icon('chevron_left', 16);
    document.getElementById('month-next').innerHTML = icon('chevron_right', 16);
    document.getElementById('search-btn').innerHTML = icon('search', 16);
    document.getElementById('theme-btn').innerHTML = icon(state.theme === 'dark' ? 'sun' : 'moon', 17);
    document.getElementById('quick-add-btn').innerHTML = `${icon('plus', 16, '#FFFFFF')} Add Transaction`;
    document.getElementById('month-label').innerHTML = `${icon('calendar_clock', 13, 'var(--primary-text)')}<span>${escapeHtml(monthLabel(state.month))}</span>`;
    const activeItem = NAV_ITEMS.find((x) => x.key === state.page);
    document.getElementById('topbar-title').textContent = activeItem ? activeItem.label : 'Dashboard';
    updateBellBadge(state.unreadAlerts);
  }

  function updateBellBadge(cnt) {
    state.unreadAlerts = Number(cnt || 0);
    const bell = document.getElementById('bell-btn');
    if (!bell) return;
    if (state.unreadAlerts > 0) {
      bell.classList.add('has-badge');
      bell.innerHTML = `${icon('bell', 16, 'var(--warning)')}<span style="font-size:11px;font-weight:800;margin-left:3px">${state.unreadAlerts}</span>`;
    } else {
      bell.classList.remove('has-badge');
      bell.innerHTML = icon('bell', 16);
    }
  }

  async function refreshLookups(force = true) {
    if (!force && state.accounts.length && state.categories.length && Date.now() - state.lookupsAt < 30000) {
      return;
    }
    const [accRes, catRes] = await Promise.all([
      api('/api/accounts?include_archived=true'),
      api('/api/categories'),
    ]);
    state.accounts = accRes.accounts || [];
    state.categories = catRes.categories || [];
    state.lookupsAt = Date.now();
  }

  async function enterApp() {
    document.getElementById('auth-view').classList.add('hidden');
    document.getElementById('app-shell').classList.remove('hidden');
    bindShellEvents();
    await refreshLookups();
    buildShellChrome();
    await navigate(state.page);
  }

  let _shellBound = false;
  function bindShellEvents() {
    if (_shellBound) return;
    _shellBound = true;
    document.getElementById('menu-btn').onclick = openDrawer;
    document.getElementById('drawer-backdrop').onclick = closeDrawer;
    document.getElementById('month-prev').onclick = () => changeMonth(-1);
    document.getElementById('month-next').onclick = () => changeMonth(1);
    document.getElementById('month-label').onclick = (e) => {
      e.stopPropagation();
      window.FVDatePicker?.openMonthPickerPopover(e.currentTarget, state.month, async (ym) => {
        if (ym === state.month) return;
        state.month = ym;
        document.getElementById('month-label').innerHTML = `${icon('calendar_clock', 13, 'var(--primary-text)')}<span>${escapeHtml(monthLabel(state.month))}</span>`;
        if (state.page === 'transactions' && state.txFilters.range === 'month') state.txFilters.page = 0;
        await renderCurrentPage();
      });
    };
    document.getElementById('theme-btn').onclick = () => applyTheme(state.theme === 'dark' ? 'light' : 'dark', true);
    document.getElementById('quick-add-btn').onclick = () => openTxModal();
    document.getElementById('search-btn').onclick = async () => {
      await navigate('transactions');
      setTimeout(() => document.getElementById('tx-search')?.focus(), 80);
    };
    document.getElementById('bell-btn').onclick = toggleAlertsPopover;
    document.getElementById('logout-btn').onclick = async () => {
      const ok = await confirmModal('Sign Out', 'Are you sure you want to sign out of FinVault?', 'Sign Out', false);
      if (!ok) return;
      await api('/api/auth/logout', { method: 'POST' }).catch(() => {});
      state.user = null;
      state.accounts = [];
      state.categories = [];
      state.lookupsAt = 0;
      showAuthView();
    };
    document.addEventListener('click', (e) => {
      const pop = document.getElementById('alerts-pop');
      const bell = document.getElementById('bell-btn');
      if (!pop.classList.contains('hidden') && !pop.contains(e.target) && !bell.contains(e.target)) {
        pop.classList.add('hidden');
      }
    });
    document.addEventListener('keydown', (e) => {
      if (!state.user) return;
      if (e.key === 'Escape') {
        if (window.FVDatePicker?.hasOpenPopover()) { window.FVDatePicker.closePopovers(); return; }
        closeModal();
        closeDrawer();
        document.getElementById('alerts-pop').classList.add('hidden');
        return;
      }
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey) {
        const k = e.key.toLowerCase();
        if (k === 'n') { e.preventDefault(); openTxModal(); }
        else if (k === 'f') { e.preventDefault(); navigate('transactions').then(() => setTimeout(() => document.getElementById('tx-search')?.focus(), 80)); }
        else if (k === 't') { e.preventDefault(); applyTheme(state.theme === 'dark' ? 'light' : 'dark', true); }
        else if (/^[1-9]$/.test(k)) {
          const item = NAV_ITEMS[Number(k) - 1];
          if (item) { e.preventDefault(); navigate(item.key); }
        }
      }
    });
    let rTimer;
    window.addEventListener('resize', () => {
      clearTimeout(rTimer);
      rTimer = setTimeout(rerenderChartsOnly, 150);
    });
  }

  function rerenderChartsOnly() {
    if (!state.lastChartData) return;
    const d = state.lastChartData;
    if (state.page === 'dashboard') {
      FVCharts.renderCashFlowAreaChart(document.getElementById('dash-cf-chart'), d.cashflow);
      FVCharts.renderDonutChart(document.getElementById('dash-exp-donut'), d.expense_breakdown, 'EXPENSE', (cid) => jumpToCategoryTx(cid));
      const g = document.getElementById('dash-health-gauge');
      if (g && d.health) g.innerHTML = FVCharts.radialGaugeSVG(d.health.score, d.health.color, 118, 10, String(d.health.score), d.health.label.toUpperCase());
    } else if (state.page === 'analytics') {
      FVCharts.renderGroupedCashFlowChart(document.getElementById('an-grouped'), d.cashflow);
      FVCharts.renderNetWorthChart(document.getElementById('an-nw'), d.cashflow);
      FVCharts.renderDonutChart(document.getElementById('an-inc-donut'), d.income_breakdown, 'INCOME');
    }
  }

  async function changeMonth(delta) {
    state.month = shiftMonth(state.month, delta);
    document.getElementById('month-label').innerHTML = `${icon('calendar_clock', 13, 'var(--primary-text)')}<span>${escapeHtml(monthLabel(state.month))}</span>`;
    if (state.page === 'transactions' && state.txFilters.range === 'month') {
      state.txFilters.page = 0;
    }
    await renderCurrentPage();
  }

  async function navigate(page) {
    state.page = page;
    FVCharts.hideChartTooltip();
    buildShellChrome();
    await renderCurrentPage();
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  function jumpToCategoryTx(categoryId) {
    state.txFilters = { ...state.txFilters, tx_type: 'expense', category_id: String(categoryId), range: 'month', page: 0 };
    navigate('transactions');
  }

  async function renderCurrentPage() {
    const content = document.getElementById('page-content');
    try {
      if (state.page === 'dashboard') await renderDashboard(content);
      else if (state.page === 'transactions') await renderTransactions(content);
      else if (state.page === 'accounts') await renderAccounts(content);
      else if (state.page === 'budgets') await renderBudgets(content);
      else if (state.page === 'goals') await renderGoals(content);
      else if (state.page === 'bills') await renderBills(content);
      else if (state.page === 'analytics') await renderAnalytics(content);
      else if (state.page === 'reports') await renderReports(content);
      else if (state.page === 'settings') await renderSettings(content);
    } catch (err) {
      content.innerHTML = `<div class="card empty-state">${icon('alert_triangle', 32, 'var(--danger)')}<h4>Could not load page</h4><p>${escapeHtml(err.message)}</p><button class="btn btn-secondary btn-sm" id="retry-pg">Retry</button></div>`;
      const rb = document.getElementById('retry-pg');
      if (rb) rb.onclick = () => renderCurrentPage();
    }
  }

  // ==================== ALERTS POPOVER ====================
  async function toggleAlertsPopover() {
    const pop = document.getElementById('alerts-pop');
    if (!pop.classList.contains('hidden')) {
      pop.classList.add('hidden');
      return;
    }
    pop.classList.remove('hidden');
    pop.innerHTML = `<div class="muted" style="padding:14px;text-align:center">Loading alerts…</div>`;
    try {
      const res = await api(`/api/alerts?month=${encodeURIComponent(state.month)}`);
      updateBellBadge(res.unread_count);
      const alerts = res.alerts || [];
      if (!alerts.length) {
        pop.innerHTML = `<div class="empty-state" style="padding:20px">${icon('check_circle', 28, 'var(--success)')}<h4>All caught up!</h4><p>No active budget or bill alerts.</p></div>`;
        return;
      }
      pop.innerHTML = `<div class="card-head" style="padding:4px 6px 8px;margin-bottom:4px">
        <span class="section-title">Alerts (${res.unread_count} unread)</span>
        <button class="btn btn-ghost btn-sm" id="alerts-read-all">Mark all read</button>
      </div>
      ${alerts.map((a) => {
        const col = a.level === 'danger' ? 'var(--danger)' : a.level === 'warning' ? 'var(--warning)' : a.level === 'success' ? 'var(--success)' : 'var(--info)';
        return `<div class="alert-item ${a.is_read ? '' : 'unread'}" data-al="${a.id}">
          <div class="alert-title" style="color:${col}">${escapeHtml(a.title)}</div>
          <div class="alert-msg">${escapeHtml(a.message)}</div>
        </div>`;
      }).join('')}`;
      document.getElementById('alerts-read-all').onclick = async () => {
        await api('/api/alerts/read-all', { method: 'POST' });
        updateBellBadge(0);
        pop.classList.add('hidden');
      };
      pop.querySelectorAll('[data-al]').forEach((el) => {
        el.onclick = async () => {
          const r = await api(`/api/alerts/${el.dataset.al}/read`, { method: 'POST' });
          el.classList.remove('unread');
          updateBellBadge(r.unread_count);
        };
      });
    } catch (err) {
      pop.innerHTML = `<div class="banner-error">${escapeHtml(err.message)}</div>`;
    }
  }

  // ==================== PAGE 1: DASHBOARD ====================
  async function renderDashboard(el) {
    const d = await api(`/api/dashboard?month=${encodeURIComponent(state.month)}&cf_months=${state.cfMonths}`);
    state.lastChartData = d;
    updateBellBadge(d.unread_alerts);
    const k = d.kpis;
    const nwSpark = d.cashflow.map((c) => c.net_worth_paise);

    el.innerHTML = `<div class="stack">
      <div class="grid-4">
        <div class="card kpi-card" title="Exact: ${formatINR(k.net_worth_paise, true)}">
          <div class="kpi-top"><span class="kpi-label">Net Worth</span><div class="icon-badge" style="background:var(--primary-soft);color:var(--primary-text)">${icon('wallet', 18)}</div></div>
          <div class="kpi-val tabular">${formatINR(k.net_worth_paise)}</div>
          <div class="kpi-bot">
            <div class="kpi-meta">${badge(`${k.account_count} Active Accounts`, 'var(--primary-text)', 'var(--primary-soft)')}<span class="kpi-sub tabular">Liquid ${formatINR(k.liquid_paise)}</span></div>
            <div class="kpi-spark">${FVCharts.sparklineSVG(nwSpark, '#6366F1')}</div>
          </div>
        </div>
        <div class="card kpi-card" title="Exact: ${formatINR(k.income_paise, true)}">
          <div class="kpi-top"><span class="kpi-label">Monthly Income</span><div class="icon-badge" style="background:var(--success-soft);color:var(--success)">${icon('trending_up', 18)}</div></div>
          <div class="kpi-val tabular">${formatINR(k.income_paise)}</div>
          <div class="kpi-bot">
            <div class="kpi-meta">${deltaBadge(k.income_delta_pct)}<span class="kpi-sub">${escapeHtml(d.month_label)}</span></div>
            <div class="kpi-spark">${FVCharts.sparklineSVG(k.spark_income, '#10B981')}</div>
          </div>
        </div>
        <div class="card kpi-card" title="Exact: ${formatINR(k.expense_paise, true)}">
          <div class="kpi-top"><span class="kpi-label">Monthly Expense</span><div class="icon-badge" style="background:var(--danger-soft);color:var(--danger)">${icon('trending_down', 18)}</div></div>
          <div class="kpi-val tabular">${formatINR(k.expense_paise)}</div>
          <div class="kpi-bot">
            <div class="kpi-meta">${deltaBadge(k.expense_delta_pct, true)}<span class="kpi-sub">${escapeHtml(d.month_label)}</span></div>
            <div class="kpi-spark">${FVCharts.sparklineSVG(k.spark_expense, '#F43F5E')}</div>
          </div>
        </div>
        <div class="card kpi-card" title="Exact Net: ${formatINR(k.net_savings_paise, true, true)}">
          <div class="kpi-top"><span class="kpi-label">Savings Rate</span><div class="icon-badge" style="background:var(--info-soft);color:var(--info)">${icon('target', 18)}</div></div>
          <div class="kpi-val tabular">${Number(k.savings_rate_pct).toFixed(1)}%</div>
          <div class="kpi-bot">
            <div class="kpi-meta">${badge(k.savings_rate_pct >= 20 ? 'On Target' : (k.savings_rate_pct >= 0 ? 'Growing' : 'Deficit'), k.savings_rate_pct >= 20 ? 'var(--success)' : (k.savings_rate_pct >= 0 ? 'var(--warning)' : 'var(--danger)'), k.savings_rate_pct >= 20 ? 'var(--success-soft)' : (k.savings_rate_pct >= 0 ? 'var(--warning-soft)' : 'var(--danger-soft)'))}<span class="kpi-sub tabular">Net: ${formatINR(k.net_savings_paise, false, true)}</span></div>
            <div class="kpi-spark">${FVCharts.sparklineSVG(k.spark_net, '#06B6D4')}</div>
          </div>
        </div>
      </div>

      <div class="bento-2">
        <div class="card">
          <div class="card-head">
            <div><div class="section-title">Cash Flow Trend</div><div class="page-sub">Last ${state.cfMonths} months ending ${escapeHtml(monthLabel(state.month, true))}</div></div>
            <div class="seg-control" style="margin:0;width:110px">
              <button class="seg-btn ${state.cfMonths === 6 ? 'active' : ''}" data-cf="6" style="padding:5px 8px">6M</button>
              <button class="seg-btn ${state.cfMonths === 12 ? 'active' : ''}" data-cf="12" style="padding:5px 8px">12M</button>
            </div>
          </div>
          <div id="dash-cf-chart"></div>
        </div>
        <div class="card">
          <div class="card-head">
            <span class="section-title">Expense Breakdown</span>
            <button class="btn btn-ghost btn-sm" data-goto="analytics">Analytics →</button>
          </div>
          <div id="dash-exp-donut"></div>
        </div>
      </div>

      <div class="bento-3">
        <div class="card">
          <div class="card-head">
            <span class="section-title">Financial Health</span>
            ${badge(`Grade ${d.health.grade}`, d.health.color)}
          </div>
          <div style="display:flex;align-items:center;gap:14px;flex-wrap:wrap">
            <div id="dash-health-gauge" style="flex-shrink:0"></div>
            <div style="flex:1;min-width:160px;display:flex;flex-direction:column;gap:8px">
              ${d.health.pillars.slice(0, 4).map((p) => `
                <div>
                  <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:3px">
                    <span class="muted">${escapeHtml(p.name)}</span>
                    <span class="tabular" style="font-weight:700">${p.score}/${p.max}</span>
                  </div>
                  <div class="pbar-track" style="height:5px"><div class="pbar-fill" style="width:${(p.score / p.max) * 100}%;background:${p.score / p.max >= 0.75 ? 'var(--success)' : (p.score / p.max >= 0.45 ? 'var(--warning)' : 'var(--danger)')}"></div></div>
                </div>`).join('')}
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <span class="section-title">Budget Watch</span>
            <button class="btn btn-ghost btn-sm" data-goto="budgets">Manage →</button>
          </div>
          ${!d.budgets.length ? `<div class="empty-state" style="padding:18px 8px">${icon('pie_chart', 28, 'var(--text-muted)')}<h4>No budgets yet</h4><p>Set monthly limits to prevent overspending.</p></div>`
            : `<div class="list-stack">${d.budgets.map((b) => {
              const col = b.status === 'exceeded' ? 'var(--danger)' : b.status === 'warning' ? 'var(--warning)' : 'var(--success)';
              return `<div class="card-alt" style="padding:10px 12px">
                <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:5px;gap:8px">
                  <span style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escapeHtml(b.label)}</span>
                  <span class="tabular" style="color:${col};font-weight:700;white-space:nowrap">${formatINR(b.spent_paise)} / ${formatINR(b.limit_paise)}</span>
                </div>
                <div class="pbar-track"><div class="pbar-fill" style="width:${Math.min(100, b.pct)}%;background:${col}"></div></div>
              </div>`;
            }).join('')}</div>`}
        </div>

        <div class="card">
          <div class="card-head">
            <span class="section-title">Upcoming Bills</span>
            <button class="btn btn-ghost btn-sm" data-goto="bills">View All →</button>
          </div>
          ${!d.bills.length ? `<div class="empty-state" style="padding:18px 8px">${icon('calendar_clock', 28, 'var(--text-muted)')}<h4>No recurring bills</h4><p>Track rent, EMIs, and subscriptions here.</p></div>`
            : `<div class="list-stack">${d.bills.map((b) => {
              const col = b.status === 'overdue' ? 'var(--danger)' : b.status === 'due_soon' ? 'var(--warning)' : 'var(--info)';
              return `<div class="tx-row" style="padding:9px 11px">
                <div class="mid">
                  <div class="t-title">${escapeHtml(b.title)}</div>
                  <div class="t-sub" style="color:${col}">${escapeHtml(b.next_due_date)} • ${escapeHtml(b.status.replace('_', ' '))}</div>
                </div>
                <span class="t-amt tabular">${formatINR(b.amount_paise)}</span>
                <button class="btn btn-success btn-sm" data-pay-bill="${b.id}">Pay</button>
              </div>`;
            }).join('')}</div>`}
        </div>
      </div>

      <div class="bento-recent">
        <div class="card">
          <div class="card-head">
            <span class="section-title">Recent Transactions</span>
            <button class="btn btn-ghost btn-sm" data-goto="transactions">View All →</button>
          </div>
          ${!d.recent.length ? `<div class="empty-state">${icon('arrow_left_right', 28, 'var(--text-muted)')}<h4>No transactions yet</h4><p>Tap Add Transaction to record your first entry.</p><button class="btn btn-primary btn-sm" id="dash-add-first">Add Transaction</button></div>`
            : `<div class="list-stack">${d.recent.map((tx) => txRowHtml(tx)).join('')}</div>`}
        </div>

        <div class="card">
          <div class="card-head">
            <span class="section-title">Savings Goals</span>
            <button class="btn btn-ghost btn-sm" data-goto="goals">Manage →</button>
          </div>
          ${!d.goals.length ? `<div class="empty-state">${icon('target', 28, 'var(--text-muted)')}<h4>No goals yet</h4><p>Create goals for travel, gadgets, or emergency fund.</p></div>`
            : `<div class="list-stack">${d.goals.map((g) => `
              <div class="card-alt" style="display:flex;align-items:center;gap:12px;padding:10px 12px">
                <div style="flex-shrink:0">${FVCharts.radialGaugeSVG(g.pct, g.color || '#10B981', 56, 5, `${Math.round(g.pct)}%`)}</div>
                <div style="flex:1;min-width:0">
                  <div style="font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escapeHtml(g.title)}</div>
                  <div class="page-sub tabular">${formatINR(g.current_paise)} of ${formatINR(g.target_paise)}</div>
                  ${g.deadline ? `<div class="subtle" style="font-size:11px">Target: ${escapeHtml(g.deadline)}</div>` : ''}
                </div>
              </div>`).join('')}</div>`}
        </div>
      </div>
    </div>`;

    FVCharts.renderCashFlowAreaChart(document.getElementById('dash-cf-chart'), d.cashflow);
    FVCharts.renderDonutChart(document.getElementById('dash-exp-donut'), d.expense_breakdown, 'EXPENSE', (cid) => jumpToCategoryTx(cid));
    document.getElementById('dash-health-gauge').innerHTML = FVCharts.radialGaugeSVG(d.health.score, d.health.color, 118, 10, String(d.health.score), d.health.label.toUpperCase());

    el.querySelectorAll('[data-cf]').forEach((b) => {
      b.onclick = () => { state.cfMonths = Number(b.dataset.cf); renderDashboard(el); };
    });
    el.querySelectorAll('[data-goto]').forEach((b) => { b.onclick = () => navigate(b.dataset.goto); });
    const first = document.getElementById('dash-add-first');
    if (first) first.onclick = () => openTxModal();
    el.querySelectorAll('[data-pay-bill]').forEach((b) => {
      b.onclick = async () => {
        try {
          const r = await api(`/api/bills/${b.dataset.payBill}/pay`, { method: 'POST' });
          showToast(`Bill paid! Next due: ${r.next_due_date}`, 'success');
          await refreshLookups();
          renderDashboard(el);
        } catch (err) { showToast(err.message, 'error'); }
      };
    });
    el.querySelectorAll('[data-edit-tx]').forEach((row) => {
      row.onclick = () => openTxModal(Number(row.dataset.editTx));
    });
  }

  function txRowHtml(tx) {
    const isInc = tx.tx_type === 'income';
    const isTrf = tx.tx_type === 'transfer';
    const col = isInc ? 'var(--success)' : (isTrf ? 'var(--primary-text)' : 'var(--danger)');
    const soft = isInc ? 'var(--success-soft)' : (isTrf ? 'var(--primary-soft)' : 'var(--danger-soft)');
    const ico = isTrf ? 'arrow_left_right' : (tx.category_icon || 'tag');
    const sub = isTrf
      ? `${tx.account_name} → ${tx.to_account_name || ''} • ${tx.tx_date}`
      : `${tx.category_name || 'Uncategorized'} • ${tx.account_name} • ${tx.tx_date}`;
    const amtStr = isTrf ? `↔ ${formatINR(tx.amount_paise, true)}` : `${isInc ? '+' : '-'}${formatINR(tx.amount_paise, true)}`;
    return `<div class="tx-row" data-edit-tx="${tx.id}" style="cursor:pointer">
      <div class="icon-badge" style="background:${soft};color:${col}">${icon(ico, 17)}</div>
      <div class="mid">
        <div class="t-title">${escapeHtml(tx.title)}</div>
        <div class="t-sub">${escapeHtml(sub)}</div>
      </div>
      <span class="t-amt tabular" style="color:${col}">${amtStr}</span>
    </div>`;
  }

  // ==================== PAGE 2: TRANSACTIONS ====================
  function computeTxDates() {
    const f = state.txFilters;
    if (f.range === 'month') return monthBounds(state.month);
    if (f.range === 'prev_month') return monthBounds(shiftMonth(state.month, -1));
    if (f.range === 'last_3m') {
      return { from: monthBounds(shiftMonth(state.month, -2)).from, to: monthBounds(state.month).to };
    }
    if (f.range === 'year') {
      const y = state.month.slice(0, 4);
      return { from: `${y}-01-01`, to: `${y}-12-31` };
    }
    if (f.range === 'custom') return { from: f.date_from, to: f.date_to };
    return { from: '', to: '' };
  }

  async function renderTransactions(el) {
    const f = state.txFilters;
    const { from, to } = computeTxDates();
    const qs = new URLSearchParams();
    Object.entries({
      search: f.search,
      tx_type: f.tx_type,
      category_id: f.category_id,
      account_id: f.account_id,
      date_from: from || '',
      date_to: to || '',
      sort_by: f.sort_by,
      sort_dir: f.sort_dir,
      page: String(f.page),
      page_size: String(f.page_size),
    }).forEach(([k, v]) => { if (v !== '' && v !== null && v !== undefined) qs.set(k, v); });
    const res = await api(`/api/transactions?${qs.toString()}`);
    const t = res.totals;
    const totalPages = Math.max(1, Math.ceil(res.total / res.page_size));
    const sortArrow = (col) => f.sort_by === col ? (f.sort_dir === 'ASC' ? ' ▲' : ' ▼') : '';
    const csvQs = new URLSearchParams();
    Object.entries({
      date_from: from || '', date_to: to || '', tx_type: f.tx_type,
      category_id: f.category_id, account_id: f.account_id, search: f.search,
    }).forEach(([k, v]) => { if (v !== '' && v !== null && v !== undefined) csvQs.set(k, v); });

    el.innerHTML = `<div class="stack">
      <div class="page-header">
        <div><h1 class="page-h1">Transactions Ledger</h1><div class="page-sub">Search, filter, import bank CSV statements, and edit entries with exact double-entry math.</div></div>
        <div class="header-actions">
          <button class="btn btn-secondary btn-sm" id="tx-import-btn">${icon('upload', 15)} Import CSV</button>
          <a class="btn btn-secondary btn-sm" href="/api/reports/csv?${csvQs.toString()}">${icon('download', 15)} Export CSV</a>
          <button class="btn btn-primary btn-sm" id="tx-add-btn">${icon('plus', 15, '#FFFFFF')} Add Entry</button>
        </div>
      </div>

      <div class="card">
        <div class="summary-strip">
          <div class="stat-block"><div class="kpi-label">Filtered Income</div><div class="val tabular" style="color:var(--success)">${formatINR(t.income_paise, true)}</div></div>
          <div class="stat-block"><div class="kpi-label">Filtered Expense</div><div class="val tabular" style="color:var(--danger)">${formatINR(t.expense_paise, true)}</div></div>
          <div class="stat-block"><div class="kpi-label">Transfers</div><div class="val tabular" style="color:var(--primary-text)">${formatINR(t.transfer_paise, true)}</div></div>
          <div class="stat-block"><div class="kpi-label">Net Cash Flow</div><div class="val tabular">${formatINR(t.net_paise, true, true)}</div></div>
          <div class="stat-block"><div class="kpi-label">Entries</div><div class="val tabular">${res.total}</div></div>
        </div>
      </div>

      <div class="card">
        <div class="filter-bar">
          <input id="tx-search" type="search" placeholder="Search title, notes, tag, account…" value="${escapeHtml(f.search)}" />
          <select id="tx-type">
            <option value="">All Types</option>
            <option value="expense" ${f.tx_type === 'expense' ? 'selected' : ''}>Expense</option>
            <option value="income" ${f.tx_type === 'income' ? 'selected' : ''}>Income</option>
            <option value="transfer" ${f.tx_type === 'transfer' ? 'selected' : ''}>Transfer</option>
          </select>
          <select id="tx-cat">
            <option value="">All Categories</option>
            ${state.categories.map((c) => `<option value="${c.id}" ${String(c.id) === String(f.category_id) ? 'selected' : ''}>${escapeHtml(c.name)} (${c.cat_type})</option>`).join('')}
          </select>
          <select id="tx-acc">
            <option value="">All Accounts</option>
            ${state.accounts.map((a) => `<option value="${a.id}" ${String(a.id) === String(f.account_id) ? 'selected' : ''}>${escapeHtml(a.name)}</option>`).join('')}
          </select>
          <select id="tx-range">
            <option value="month" ${f.range === 'month' ? 'selected' : ''}>This Month</option>
            <option value="prev_month" ${f.range === 'prev_month' ? 'selected' : ''}>Last Month</option>
            <option value="last_3m" ${f.range === 'last_3m' ? 'selected' : ''}>Last 3 Months</option>
            <option value="year" ${f.range === 'year' ? 'selected' : ''}>Selected Year</option>
            <option value="all" ${f.range === 'all' ? 'selected' : ''}>All Time</option>
            <option value="custom" ${f.range === 'custom' ? 'selected' : ''}>Custom Range</option>
          </select>
          <button class="btn btn-ghost btn-sm" id="tx-clear">Clear</button>
        </div>
        ${f.range === 'custom' ? `<div class="custom-dates">
          <span class="muted">From</span><input id="tx-dfrom" type="date" value="${escapeHtml(f.date_from || monthBounds(state.month).from)}" />
          <span class="muted">To</span><input id="tx-dto" type="date" value="${escapeHtml(f.date_to || monthBounds(state.month).to)}" />
          <button class="btn btn-secondary btn-sm" id="tx-apply-dates">Apply</button>
        </div>` : ''}
      </div>

      <div class="card" style="padding:0;overflow:hidden">
        ${!res.rows.length ? `<div class="empty-state">${icon('search', 30, 'var(--text-muted)')}<h4>No matching transactions</h4><p>Adjust your filters or add a new transaction entry.</p></div>`
          : `<div class="table-wrap tx-desktop-table"><table class="data-table">
            <thead><tr>
              <th class="sortable" data-sort="tx_date">Date${sortArrow('tx_date')}</th>
              <th class="sortable" data-sort="title">Description${sortArrow('title')}</th>
              <th class="sortable" data-sort="category">Category${sortArrow('category')}</th>
              <th class="sortable" data-sort="account">Account${sortArrow('account')}</th>
              <th class="sortable" data-sort="tx_type">Type${sortArrow('tx_type')}</th>
              <th class="sortable r" data-sort="amount_paise">Amount${sortArrow('amount_paise')}</th>
              <th class="r">Actions</th>
            </tr></thead>
            <tbody>${res.rows.map((r) => {
              const isInc = r.tx_type === 'income', isTrf = r.tx_type === 'transfer';
              const col = isInc ? 'var(--success)' : (isTrf ? 'var(--primary-text)' : 'var(--danger)');
              const soft = isInc ? 'var(--success-soft)' : (isTrf ? 'var(--primary-soft)' : 'var(--danger-soft)');
              const accTxt = isTrf ? `${r.account_name} → ${r.to_account_name || ''}` : r.account_name;
              const amtTxt = isTrf ? `↔ ${formatINR(r.amount_paise, true)}` : `${isInc ? '+' : '-'}${formatINR(r.amount_paise, true)}`;
              return `<tr>
                <td class="tabular muted">${escapeHtml(r.tx_date)}</td>
                <td><div style="font-weight:600">${escapeHtml(r.title)}</div>${r.tags ? `<div class="subtle" style="font-size:11px">#${escapeHtml(r.tags)}</div>` : ''}</td>
                <td>${isTrf ? badge('Transfer', 'var(--primary-text)', 'var(--primary-soft)') : escapeHtml(r.category_name || 'Uncategorized')}</td>
                <td class="muted">${escapeHtml(accTxt)}</td>
                <td>${badge(r.tx_type.toUpperCase(), col, soft)}</td>
                <td class="r tabular" style="font-weight:800;color:${col}">${amtTxt}</td>
                <td class="r" style="white-space:nowrap">
                  <button class="btn btn-ghost btn-sm" data-tx-edit="${r.id}" title="Edit">${icon('edit', 14)}</button>
                  <button class="btn btn-ghost btn-sm" data-tx-del="${r.id}" title="Delete" style="color:var(--danger)">${icon('trash', 14)}</button>
                </td>
              </tr>`;
            }).join('')}</tbody>
          </table></div>
          <div class="tx-mobile-list">${res.rows.map((r) => {
            const isInc = r.tx_type === 'income', isTrf = r.tx_type === 'transfer';
            const col = isInc ? 'var(--success)' : (isTrf ? 'var(--primary-text)' : 'var(--danger)');
            const soft = isInc ? 'var(--success-soft)' : (isTrf ? 'var(--primary-soft)' : 'var(--danger-soft)');
            const ico = isTrf ? 'arrow_left_right' : (r.category_icon || 'tag');
            const accTxt = isTrf ? `${r.account_name} → ${r.to_account_name || ''}` : `${r.category_name || 'Uncategorized'} • ${r.account_name}`;
            const amtTxt = isTrf ? `↔ ${formatINR(r.amount_paise, true)}` : `${isInc ? '+' : '-'}${formatINR(r.amount_paise, true)}`;
            return `<div class="tx-mcard">
              <div class="tx-mcard-top">
                <div class="icon-badge" style="background:${soft};color:${col}">${icon(ico, 16)}</div>
                <div class="mid">
                  <div class="t-title">${escapeHtml(r.title)}</div>
                  <div class="t-sub">${escapeHtml(accTxt)}</div>
                </div>
                <div class="tx-mcard-amt tabular" style="color:${col}">${amtTxt}</div>
              </div>
              <div class="tx-mcard-bot">
                <span class="subtle tabular">${escapeHtml(r.tx_date)}${r.tags ? ` • #${escapeHtml(r.tags)}` : ''}</span>
                <div class="tx-mcard-acts">
                  <button class="btn btn-secondary btn-sm" data-tx-edit="${r.id}">${icon('edit', 13)} Edit</button>
                  <button class="btn btn-danger btn-sm" data-tx-del="${r.id}" aria-label="Delete">${icon('trash', 13)}</button>
                </div>
              </div>
            </div>`;
          }).join('')}</div>
          <div class="pag-bar">
            <span>Showing ${res.total ? f.page * f.page_size + 1 : 0}–${Math.min(res.total, (f.page + 1) * f.page_size)} of ${res.total}</span>
            <div style="display:flex;align-items:center;gap:8px">
              <button class="btn btn-secondary btn-sm" id="pg-prev" ${f.page <= 0 ? 'disabled' : ''}>Prev</button>
              <span class="tabular">Page ${f.page + 1} / ${totalPages}</span>
              <button class="btn btn-secondary btn-sm" id="pg-next" ${f.page >= totalPages - 1 ? 'disabled' : ''}>Next</button>
            </div>
          </div>`}
      </div>
    </div>`;

    document.getElementById('tx-add-btn').onclick = () => openTxModal();
    document.getElementById('tx-import-btn').onclick = openCsvImportModal;
    window.FVDatePicker?.enhanceDateInputs(el);
    let sTimer;
    document.getElementById('tx-search').oninput = (e) => {
      clearTimeout(sTimer);
      sTimer = setTimeout(() => { f.search = e.target.value; f.page = 0; renderTransactions(el); }, 280);
    };
    document.getElementById('tx-type').onchange = (e) => { f.tx_type = e.target.value; f.page = 0; renderTransactions(el); };
    document.getElementById('tx-cat').onchange = (e) => { f.category_id = e.target.value; f.page = 0; renderTransactions(el); };
    document.getElementById('tx-acc').onchange = (e) => { f.account_id = e.target.value; f.page = 0; renderTransactions(el); };
    document.getElementById('tx-range').onchange = (e) => {
      f.range = e.target.value; f.page = 0;
      if (f.range === 'custom' && !f.date_from) {
        const b = monthBounds(state.month); f.date_from = b.from; f.date_to = b.to;
      }
      renderTransactions(el);
    };
    const ad = document.getElementById('tx-apply-dates');
    if (ad) ad.onclick = () => {
      f.date_from = document.getElementById('tx-dfrom').value;
      f.date_to = document.getElementById('tx-dto').value;
      f.page = 0;
      renderTransactions(el);
    };
    document.getElementById('tx-clear').onclick = () => {
      state.txFilters = { ...state.txFilters, search: '', tx_type: '', category_id: '', account_id: '', range: 'month', page: 0 };
      renderTransactions(el);
    };
    el.querySelectorAll('[data-sort]').forEach((th) => {
      th.onclick = () => {
        const col = th.dataset.sort;
        if (f.sort_by === col) f.sort_dir = f.sort_dir === 'ASC' ? 'DESC' : 'ASC';
        else { f.sort_by = col; f.sort_dir = col === 'tx_date' || col === 'amount_paise' ? 'DESC' : 'ASC'; }
        renderTransactions(el);
      };
    });
    const pp = document.getElementById('pg-prev'), pn = document.getElementById('pg-next');
    if (pp) pp.onclick = () => { f.page = Math.max(0, f.page - 1); renderTransactions(el); };
    if (pn) pn.onclick = () => { f.page += 1; renderTransactions(el); };
    el.querySelectorAll('[data-tx-edit]').forEach((b) => { b.onclick = () => openTxModal(Number(b.dataset.txEdit)); });
    el.querySelectorAll('[data-tx-del]').forEach((b) => {
      b.onclick = async () => {
        try {
          const r = await api(`/api/transactions/${b.dataset.txDel}`, { method: 'DELETE' });
          const snap = r.deleted;
          await refreshLookups();
          renderTransactions(el);
          showToast(`Deleted "${snap.title}"`, 'info', 'Undo', async () => {
            await api('/api/transactions/restore', { method: 'POST', body: snap });
            await refreshLookups();
            showToast('Transaction restored!', 'success');
            renderTransactions(el);
          });
        } catch (err) { showToast(err.message, 'error'); }
      };
    });
  }

  // ==================== TRANSACTION MODAL ====================
  async function openTxModal(txId = null, prefill = {}) {
    await refreshLookups(false);
    const activeAccs = state.accounts.filter((a) => a.is_active);
    if (!activeAccs.length) {
      showToast('Create an active account first.', 'warning');
      return;
    }
    let existing = null;
    if (txId) existing = await api(`/api/transactions/${txId}`);
    let txType = existing?.tx_type || prefill.tx_type || 'expense';
    const defFrom = existing?.account_id || prefill.account_id || activeAccs[0].id;
    const defTo = existing?.to_account_id || (activeAccs[1]?.id || activeAccs[0].id);

    const pickDefaultCat = (type) => {
      if (existing && existing.tx_type === type && existing.category_id) return existing.category_id;
      if (state.lastTxCat[type]) return state.lastTxCat[type];
      const prefName = type === 'expense' ? 'Food & Dining' : 'Salary';
      const found = state.categories.find((c) => c.cat_type === type && c.name === prefName);
      return found ? found.id : (state.categories.find((c) => c.cat_type === type)?.id || '');
    };

    const placeholders = {
      expense: 'e.g. Swiggy Dinner, Petrol, Grocery',
      income: 'e.g. Monthly Salary, Freelance Payout',
      transfer: 'e.g. Bank to UPI Top-Up, CC Bill Payment',
    };

    openModal({
      title: existing ? 'Edit Transaction' : 'New Transaction',
      bodyHtml: `
        <div class="seg-control">
          <button type="button" class="seg-btn ${txType === 'expense' ? 'active' : ''}" data-tt="expense">Expense</button>
          <button type="button" class="seg-btn ${txType === 'income' ? 'active' : ''}" data-tt="income">Income</button>
          <button type="button" class="seg-btn ${txType === 'transfer' ? 'active' : ''}" data-tt="transfer">Transfer</button>
        </div>
        <div id="txm-err" class="banner-error hidden"></div>
        <form id="txm-form">
          <div class="field">
            <label>Amount (₹) *</label>
            <div class="amt-input-wrap"><span class="amt-prefix">₹</span><input id="txm-amt" type="text" inputmode="decimal" placeholder="0.00" value="${existing ? paiseToInput(existing.amount_paise) : ''}" required /></div>
            <div id="txm-preview" class="subtle" style="font-size:11.5px;font-weight:700;min-height:16px"></div>
            <div id="txm-bal-warn" class="banner-warn hidden"></div>
          </div>
          <div class="field">
            <label>Title *</label>
            <input id="txm-title" type="text" placeholder="${placeholders[txType]}" value="${escapeHtml(existing?.title || '')}" required />
          </div>
          <div class="grid-2">
            <div class="field">
              <label>Date *</label>
              <input id="txm-date" type="date" value="${escapeHtml(existing?.tx_date || todayISO())}" required />
            </div>
            <div class="field">
              <label id="txm-acc-lbl">${txType === 'transfer' ? 'From Account *' : 'Account *'}</label>
              <select id="txm-acc">${activeAccs.map((a) => `<option value="${a.id}" ${Number(a.id) === Number(defFrom) ? 'selected' : ''}>${escapeHtml(a.name)} (${formatINR(a.balance_paise)})</option>`).join('')}</select>
            </div>
          </div>
          <div class="field ${txType === 'transfer' ? '' : 'hidden'}" id="txm-to-wrap">
            <label>To Account *</label>
            <select id="txm-to">${activeAccs.map((a) => `<option value="${a.id}" ${Number(a.id) === Number(defTo) ? 'selected' : ''}>${escapeHtml(a.name)} (${formatINR(a.balance_paise)})</option>`).join('')}</select>
          </div>
          <div class="field ${txType === 'transfer' ? 'hidden' : ''}" id="txm-cat-wrap">
            <label>Category</label>
            <select id="txm-cat"></select>
          </div>
          <div class="field">
            <label>Tags</label>
            <input id="txm-tags" type="text" placeholder="Optional tags (comma-separated, e.g. travel, client)" value="${escapeHtml(existing?.tags || '')}" />
          </div>
          <div class="field">
            <label>Notes</label>
            <textarea id="txm-notes" placeholder="Optional notes or reference ID…">${escapeHtml(existing?.notes || '')}</textarea>
          </div>
        </form>
      `,
      footHtml: `<button class="btn btn-secondary" id="txm-cancel">Cancel</button>
        <button class="btn btn-primary" id="txm-save">${existing ? 'Update Transaction' : 'Save Transaction'}</button>`,
      onOpen: () => {
        const amtEl = document.getElementById('txm-amt');
        const prevEl = document.getElementById('txm-preview');
        const warnEl = document.getElementById('txm-bal-warn');
        const titleEl = document.getElementById('txm-title');
        const accEl = document.getElementById('txm-acc');
        const toEl = document.getElementById('txm-to');
        const catEl = document.getElementById('txm-cat');

        const populateCats = () => {
          const defC = pickDefaultCat(txType);
          catEl.innerHTML = state.categories
            .filter((c) => c.cat_type === txType)
            .map((c) => `<option value="${c.id}" ${String(c.id) === String(defC) ? 'selected' : ''}>${escapeHtml(c.name)}</option>`)
            .join('');
        };

        const updatePreviewAndWarn = () => {
          const paise = parseRupeePreview(amtEl.value);
          if (paise !== null && paise > 0) {
            const pref = txType === 'income' ? '+' : (txType === 'expense' ? '-' : '↔ ');
            const col = txType === 'income' ? 'var(--success)' : (txType === 'expense' ? 'var(--danger)' : 'var(--primary-text)');
            prevEl.textContent = `Formatted: ${pref}${formatINR(paise, true)}`;
            prevEl.style.color = col;
          } else {
            prevEl.textContent = '';
          }
          warnEl.classList.add('hidden');
          if ((txType === 'expense' || txType === 'transfer') && paise > 0) {
            const srcAcc = state.accounts.find((a) => Number(a.id) === Number(accEl.value));
            if (srcAcc && srcAcc.account_type !== 'credit_card') {
              let avail = Number(srcAcc.balance_paise);
              if (existing) {
                if (Number(existing.account_id) === Number(srcAcc.id)) {
                  if (existing.tx_type === 'expense' || existing.tx_type === 'transfer') avail += Number(existing.amount_paise);
                  else if (existing.tx_type === 'income') avail -= Number(existing.amount_paise);
                }
                if (existing.tx_type === 'transfer' && Number(existing.to_account_id) === Number(srcAcc.id)) {
                  avail -= Number(existing.amount_paise);
                }
              }
              if (paise > avail) {
                warnEl.textContent = `Note: ${srcAcc.name} has ${formatINR(avail, true)} available — saving will make balance ${formatINR(avail - paise, true)}.`;
                warnEl.classList.remove('hidden');
              }
            }
          }
        };

        const setType = (t) => {
          txType = t;
          document.querySelectorAll('[data-tt]').forEach((b) => b.classList.toggle('active', b.dataset.tt === t));
          titleEl.placeholder = placeholders[t];
          document.getElementById('txm-acc-lbl').textContent = t === 'transfer' ? 'From Account *' : 'Account *';
          document.getElementById('txm-to-wrap').classList.toggle('hidden', t !== 'transfer');
          document.getElementById('txm-cat-wrap').classList.toggle('hidden', t === 'transfer');
          if (t === 'transfer' && accEl.value === toEl.value && activeAccs.length > 1) {
            toEl.value = String(activeAccs.find((a) => String(a.id) !== accEl.value).id);
          }
          if (t !== 'transfer') populateCats();
          updatePreviewAndWarn();
        };

        document.querySelectorAll('[data-tt]').forEach((b) => { b.onclick = () => setType(b.dataset.tt); });
        accEl.onchange = () => {
          if (txType === 'transfer' && accEl.value === toEl.value && activeAccs.length > 1) {
            toEl.value = String(activeAccs.find((a) => String(a.id) !== accEl.value).id);
          }
          updatePreviewAndWarn();
        };
        toEl.onchange = () => {
          if (txType === 'transfer' && toEl.value === accEl.value && activeAccs.length > 1) {
            accEl.value = String(activeAccs.find((a) => String(a.id) !== toEl.value).id);
          }
          updatePreviewAndWarn();
        };
        amtEl.oninput = updatePreviewAndWarn;
        setType(txType);
        amtEl.focus();

        const submit = async () => {
          const err = document.getElementById('txm-err');
          err.classList.add('hidden');
          const payload = {
            tx_type: txType,
            amount: amtEl.value.trim(),
            title: titleEl.value.trim(),
            tx_date: document.getElementById('txm-date').value,
            account_id: Number(accEl.value),
            to_account_id: txType === 'transfer' ? Number(toEl.value) : null,
            category_id: txType === 'transfer' ? null : (catEl.value ? Number(catEl.value) : null),
            tags: document.getElementById('txm-tags').value.trim(),
            notes: document.getElementById('txm-notes').value.trim(),
          };
          if (txType !== 'transfer' && payload.category_id) state.lastTxCat[txType] = payload.category_id;
          try {
            if (existing) await api(`/api/transactions/${existing.id}`, { method: 'PUT', body: payload });
            else await api('/api/transactions', { method: 'POST', body: payload });
            closeModal();
            showToast(existing ? 'Transaction updated!' : 'Transaction saved!', 'success');
            await refreshLookups();
            renderCurrentPage();
          } catch (ex) {
            err.textContent = ex.message;
            err.classList.remove('hidden');
          }
        };

        document.getElementById('txm-cancel').onclick = closeModal;
        document.getElementById('txm-save').onclick = submit;
        document.getElementById('txm-form').addEventListener('keydown', (e) => {
          if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); submit(); }
        });
      },
    });
  }

  // ==================== CSV IMPORT WIZARD ====================
  function openCsvImportModal() {
    let rawRows = [];
    let headers = [];
    let mapping = {};
    let fileObj = null;
    const activeAccs = state.accounts.filter((a) => a.is_active);
    if (!activeAccs.length) { showToast('Create an account first.', 'warning'); return; }

    openModal({
      title: 'Import Bank Statement (CSV)',
      wide: true,
      bodyHtml: `<div id="csv-body">
        <p class="muted" style="margin-bottom:12px">Upload any Indian bank / UPI / custom CSV. FinVault auto-detects columns, guesses merchant categories, and skips duplicate entries safely.</p>
        <div class="field"><label>Step 1: Choose CSV File</label><input id="csv-file" type="file" accept=".csv,text/csv" /></div>
        <div id="csv-err" class="banner-error hidden"></div>
        <div id="csv-step2" class="hidden" style="margin-top:14px"></div>
      </div>`,
      footHtml: `<button class="btn btn-secondary" id="csv-cancel">Close</button>
        <button class="btn btn-secondary hidden" id="csv-refresh">Refresh Preview</button>
        <button class="btn btn-primary hidden" id="csv-commit">Import Valid Rows</button>`,
      onOpen: () => {
        document.getElementById('csv-cancel').onclick = closeModal;
        const err = document.getElementById('csv-err');
        const step2 = document.getElementById('csv-step2');
        const refBtn = document.getElementById('csv-refresh');
        const comBtn = document.getElementById('csv-commit');

        const renderStep2 = (res) => {
          headers = res.headers;
          rawRows = res.raw_rows;
          mapping = res.mapping || {};
          const prev = res.preview || [];
          const validCnt = prev.filter((r) => r.status === 'valid').length;
          const dupCnt = prev.filter((r) => r.status === 'duplicate').length;
          const errCnt = prev.filter((r) => r.status === 'error').length;
          const opt = (sel) => `<option value="">-- Skip --</option>` + headers.map((h) => `<option value="${escapeHtml(h)}" ${h === sel ? 'selected' : ''}>${escapeHtml(h)}</option>`).join('');

          step2.classList.remove('hidden');
          refBtn.classList.remove('hidden');
          comBtn.classList.toggle('hidden', validCnt === 0);
          comBtn.textContent = `Import ${validCnt} Valid Row(s)`;

          step2.innerHTML = `
            <div class="grid-3" style="margin-bottom:12px">
              <div class="field"><label>Target Account</label><select id="csv-acc">${activeAccs.map((a) => `<option value="${a.id}">${escapeHtml(a.name)}</option>`).join('')}</select></div>
              <div class="field"><label>Date Column</label><select id="m-date">${opt(mapping.date)}</select></div>
              <div class="field"><label>Title / Narration</label><select id="m-title">${opt(mapping.title)}</select></div>
              <div class="field"><label>Amount Column</label><select id="m-amt">${opt(mapping.amount)}</select></div>
              <div class="field"><label>Debit Column</label><select id="m-dr">${opt(mapping.debit)}</select></div>
              <div class="field"><label>Credit Column</label><select id="m-cr">${opt(mapping.credit)}</select></div>
            </div>
            <div class="chip-row">
              ${badge(`Total: ${res.row_count}`, 'var(--text)', 'var(--surface-alt)')}
              ${badge(`Valid: ${validCnt}`, 'var(--success)', 'var(--success-soft)')}
              ${badge(`Duplicates Skipped: ${dupCnt}`, 'var(--warning)', 'var(--warning-soft)')}
              ${badge(`Errors: ${errCnt}`, 'var(--danger)', 'var(--danger-soft)')}
            </div>
            <div class="table-wrap" style="max-height:260px;overflow:auto;border:1px solid var(--border);border-radius:10px">
              <table class="data-table"><thead><tr><th>#</th><th>Status</th><th>Date</th><th>Title</th><th>Category</th><th class="r">Amount</th></tr></thead>
              <tbody>${prev.slice(0, 60).map((r) => {
                const c = r.status === 'valid' ? 'var(--success)' : (r.status === 'duplicate' ? 'var(--warning)' : 'var(--danger)');
                return `<tr><td>${r.row_num}</td><td>${badge(r.status.toUpperCase(), c)}</td><td class="tabular">${escapeHtml(r.tx_date)}</td><td>${escapeHtml(r.title)}${r.error ? `<div class="subtle" style="font-size:10.5px">${escapeHtml(r.error)}</div>` : ''}</td><td>${escapeHtml(r.category_name)}</td><td class="r tabular">${r.amount_paise ? formatINR(r.amount_paise, true) : '-'}</td></tr>`;
              }).join('')}</tbody></table>
            </div>`;
        };

        const runPreview = async (customMap = null) => {
          err.classList.add('hidden');
          if (!fileObj) return;
          const fd = new FormData();
          fd.append('file', fileObj);
          if (customMap) fd.append('mapping_json', JSON.stringify(customMap));
          try {
            const res = await api('/api/transactions/import/preview', { method: 'POST', body: fd });
            renderStep2(res);
          } catch (ex) { err.textContent = ex.message; err.classList.remove('hidden'); }
        };

        document.getElementById('csv-file').onchange = (e) => {
          fileObj = e.target.files?.[0] || null;
          runPreview();
        };
        refBtn.onclick = () => {
          runPreview({
            ...mapping,
            date: document.getElementById('m-date').value,
            title: document.getElementById('m-title').value,
            amount: document.getElementById('m-amt').value,
            debit: document.getElementById('m-dr').value,
            credit: document.getElementById('m-cr').value,
          });
        };
        comBtn.onclick = async () => {
          comBtn.disabled = true;
          try {
            const res = await api('/api/transactions/import/commit', {
              method: 'POST',
              body: {
                account_id: Number(document.getElementById('csv-acc').value),
                rows: rawRows,
                mapping: {
                  ...mapping,
                  date: document.getElementById('m-date').value,
                  title: document.getElementById('m-title').value,
                  amount: document.getElementById('m-amt').value,
                  debit: document.getElementById('m-dr').value,
                  credit: document.getElementById('m-cr').value,
                },
              },
            });
            closeModal();
            showToast(`Imported ${res.imported}, skipped ${res.skipped} duplicate(s), ${res.errors} error(s).`, 'success');
            await refreshLookups();
            renderCurrentPage();
          } catch (ex) { err.textContent = ex.message; err.classList.remove('hidden'); }
          finally { comBtn.disabled = false; }
        };
      },
    });
  }

  // ==================== PAGE 3: ACCOUNTS ====================
  async function renderAccounts(el) {
    const res = await api(`/api/accounts?include_archived=${state.showArchivedAccounts}`);
    const s = res.summary;
    const accs = res.accounts || [];

    el.innerHTML = `<div class="stack">
      <div class="page-header">
        <div><h1 class="page-h1">Accounts &amp; Wallets</h1><div class="page-sub">Track banks, UPI wallets, cash, credit cards, and investments with exact balance reconciliation.</div></div>
        <div class="header-actions">
          <label class="chk-label muted" style="font-size:12px"><input type="checkbox" id="acc-show-arch" ${state.showArchivedAccounts ? 'checked' : ''} /> Show Archived</label>
          <button class="btn btn-secondary btn-sm" id="acc-trf-btn">${icon('arrow_left_right', 15)} Transfer Funds</button>
          <button class="btn btn-primary btn-sm" id="acc-add-btn">${icon('plus', 15, '#FFFFFF')} Add Account</button>
        </div>
      </div>

      <div class="card"><div class="summary-strip">
        <div class="stat-block"><div class="kpi-label">Net Worth</div><div class="val tabular">${formatINR(s.net_worth_paise)}</div></div>
        <div class="stat-block"><div class="kpi-label">Liquid Cash</div><div class="val tabular" style="color:var(--success)">${formatINR(s.liquid_paise)}</div></div>
        <div class="stat-block"><div class="kpi-label">Investments / FD</div><div class="val tabular" style="color:var(--info)">${formatINR(s.investments_paise)}</div></div>
        <div class="stat-block"><div class="kpi-label">Credit Debt</div><div class="val tabular" style="color:var(--danger)">${formatINR(s.debt_paise)}</div></div>
        <div class="stat-block"><div class="kpi-label">Goal Allocated</div><div class="val tabular" style="color:var(--primary-text)">${formatINR(s.goal_allocated_paise)}</div></div>
      </div></div>

      <div class="grid-3">${accs.map((a) => {
        const isCC = a.account_type === 'credit_card';
        const used = isCC && a.balance_paise < 0 ? Math.abs(a.balance_paise) : 0;
        const utilPct = isCC && a.credit_limit_paise > 0 ? Math.min(100, (used / a.credit_limit_paise) * 100) : 0;
        const balCol = a.balance_paise < 0 ? 'var(--danger)' : 'var(--text)';
        return `<div class="card acc-card" style="--acc-color:${escapeHtml(a.color)};opacity:${a.is_active ? 1 : 0.65}">
          <div class="acc-strip" style="background:${escapeHtml(a.color)}"></div>
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
            <div>
              <div style="font-size:15px;font-weight:800">${escapeHtml(a.name)}</div>
              <div class="page-sub" title="${escapeHtml(accTypeLabel(a.account_type))}${a.institution ? ` • ${escapeHtml(a.institution)}` : ''}${a.last4 ? ` •••• ${escapeHtml(a.last4)}` : ''}">${escapeHtml(accTypeLabel(a.account_type))}${a.institution ? ` • ${escapeHtml(a.institution)}` : ''}${a.last4 ? ` •••• ${escapeHtml(a.last4)}` : ''}</div>
            </div>
            ${!a.is_active ? badge('ARCHIVED', 'var(--text-muted)') : badge(`${a.tx_count || 0} tx`, 'var(--primary-text)', 'var(--primary-soft)')}
          </div>
          <div class="acc-bal tabular" style="color:${balCol}" title="Exact: ${formatINR(a.balance_paise, true)}">${formatINR(a.balance_paise, true)}</div>
          ${isCC && a.credit_limit_paise > 0 ? `<div style="margin-top:8px">
            <div style="display:flex;justify-content:space-between;font-size:11px;margin-bottom:4px"><span class="muted">Credit Utilization</span><span class="tabular">${utilPct.toFixed(1)}% of ${formatINR(a.credit_limit_paise)}</span></div>
            <div class="pbar-track"><div class="pbar-fill" style="width:${utilPct}%;background:${utilPct > 60 ? 'var(--danger)' : (utilPct > 30 ? 'var(--warning)' : 'var(--success)')}"></div></div>
          </div>` : ''}
          <div class="card-actions">
            <button class="btn btn-secondary btn-sm" data-acc-rec="${a.id}">Reconcile</button>
            <button class="btn btn-ghost btn-sm" data-acc-edit="${a.id}">Edit</button>
            <button class="btn btn-ghost btn-sm" data-acc-tog="${a.id}">${a.is_active ? 'Archive' : 'Restore'}</button>
            ${a.tx_count === 0 ? `<button class="btn btn-ghost btn-sm" data-acc-del="${a.id}" style="color:var(--danger)">${icon('trash', 14)}</button>` : ''}
          </div>
        </div>`;
      }).join('')}</div>
    </div>`;

    document.getElementById('acc-show-arch').onchange = (e) => { state.showArchivedAccounts = e.target.checked; renderAccounts(el); };
    document.getElementById('acc-add-btn').onclick = () => openAccountModal();
    document.getElementById('acc-trf-btn').onclick = () => openTxModal(null, { tx_type: 'transfer' });
    el.querySelectorAll('[data-acc-edit]').forEach((b) => { b.onclick = () => openAccountModal(accs.find((x) => x.id === Number(b.dataset.accEdit))); });
    el.querySelectorAll('[data-acc-rec]').forEach((b) => { b.onclick = () => openReconcileModal(accs.find((x) => x.id === Number(b.dataset.accRec))); });
    el.querySelectorAll('[data-acc-tog]').forEach((b) => {
      b.onclick = async () => {
        await api(`/api/accounts/${b.dataset.accTog}/toggle-active`, { method: 'POST' });
        await refreshLookups();
        renderAccounts(el);
      };
    });
    el.querySelectorAll('[data-acc-del]').forEach((b) => {
      b.onclick = async () => {
        const ok = await confirmModal('Delete Account', 'Delete this empty account permanently?', 'Delete');
        if (!ok) return;
        try {
          await api(`/api/accounts/${b.dataset.accDel}`, { method: 'DELETE' });
          await refreshLookups();
          renderAccounts(el);
          showToast('Account deleted.', 'success');
        } catch (err) { showToast(err.message, 'error'); }
      };
    });
  }

  function colorSwatchHtml(selected, prefix) {
    const pal = state.meta?.color_palette || ['#6366F1', '#10B981', '#F43F5E', '#F59E0B', '#06B6D4', '#8B5CF6'];
    return `<div class="color-swatches" id="${prefix}-sw">${pal.map((c) => `<button type="button" class="swatch ${c === selected ? 'selected' : ''}" data-col="${c}" style="background:${c}"></button>`).join('')}</div>`;
  }

  function openAccountModal(acc = null) {
    let color = acc?.color || '#6366F1';
    const types = state.meta?.account_types || [['bank', 'Bank Account']];
    openModal({
      title: acc ? 'Edit Account' : 'Add Account',
      bodyHtml: `<div id="am-err" class="banner-error hidden"></div>
        <div class="field"><label>Account Name *</label><input id="am-name" value="${escapeHtml(acc?.name || '')}" placeholder="e.g. HDFC Savings, PhonePe UPI" /></div>
        <div class="grid-2">
          <div class="field"><label>Account Type</label><select id="am-type">${types.map(([k, l]) => `<option value="${k}" ${acc?.account_type === k ? 'selected' : ''}>${escapeHtml(l)}</option>`).join('')}</select></div>
          <div class="field"><label>Institution</label><input id="am-inst" value="${escapeHtml(acc?.institution || '')}" placeholder="e.g. HDFC Bank" /></div>
        </div>
        <div class="grid-2">
          <div class="field"><label>Last 4 Digits</label><input id="am-last4" maxlength="4" value="${escapeHtml(acc?.last4 || '')}" placeholder="4821" /></div>
          ${acc ? `<div class="field"><label>Current Balance</label><input value="${formatINR(acc.balance_paise, true)}" disabled /></div>`
            : `<div class="field"><label>Opening Balance (₹)</label><input id="am-open" type="text" inputmode="decimal" value="0" /></div>`}
        </div>
        <div class="field ${(acc?.account_type || '') === 'credit_card' ? '' : 'hidden'}" id="am-cc-wrap">
          <label>Credit Limit (₹)</label><input id="am-limit" type="text" inputmode="decimal" value="${acc ? paiseToInput(acc.credit_limit_paise) : ''}" />
        </div>
        <div class="field"><label>Accent Color</label>${colorSwatchHtml(color, 'am')}</div>`,
      footHtml: `<button class="btn btn-secondary" id="am-cancel">Cancel</button><button class="btn btn-primary" id="am-save">${acc ? 'Update' : 'Create Account'}</button>`,
      onOpen: () => {
        document.getElementById('am-cancel').onclick = closeModal;
        document.getElementById('am-type').onchange = (e) => document.getElementById('am-cc-wrap').classList.toggle('hidden', e.target.value !== 'credit_card');
        document.querySelectorAll('#am-sw .swatch').forEach((s) => {
          s.onclick = () => {
            color = s.dataset.col;
            document.querySelectorAll('#am-sw .swatch').forEach((x) => x.classList.toggle('selected', x === s));
          };
        });
        document.getElementById('am-save').onclick = async () => {
          const body = {
            name: document.getElementById('am-name').value.trim(),
            account_type: document.getElementById('am-type').value,
            institution: document.getElementById('am-inst').value.trim(),
            last4: document.getElementById('am-last4').value.trim(),
            opening_balance: document.getElementById('am-open')?.value || '0',
            credit_limit: document.getElementById('am-limit').value || '0',
            color,
          };
          try {
            if (acc) await api(`/api/accounts/${acc.id}`, { method: 'PUT', body });
            else await api('/api/accounts', { method: 'POST', body });
            closeModal();
            await refreshLookups();
            showToast(acc ? 'Account updated!' : 'Account created!', 'success');
            renderCurrentPage();
          } catch (ex) {
            const er = document.getElementById('am-err'); er.textContent = ex.message; er.classList.remove('hidden');
          }
        };
      },
    });
  }

  function openReconcileModal(acc) {
    if (!acc) return;
    openModal({
      title: `Reconcile: ${acc.name}`,
      bodyHtml: `<div id="rc-err" class="banner-error hidden"></div>
        <p class="muted" style="margin-bottom:12px">Recorded balance: <strong class="tabular">${formatINR(acc.balance_paise, true)}</strong>. FinVault will insert an exact Balance Adjustment entry for the difference.</p>
        <div class="field"><label>Actual Bank / Wallet Balance (₹)</label><input id="rc-tgt" type="text" inputmode="decimal" value="${paiseToInput(acc.balance_paise)}" /></div>
        <div id="rc-delta" class="card-alt tabular" style="margin-bottom:12px;font-weight:700">Difference: ₹0.00</div>
        <div class="field"><label>Reason / Note</label><input id="rc-note" value="Statement balance reconciliation" /></div>`,
      footHtml: `<button class="btn btn-secondary" id="rc-cancel">Cancel</button><button class="btn btn-primary" id="rc-save">Apply Adjustment</button>`,
      onOpen: () => {
        const tgt = document.getElementById('rc-tgt');
        const dl = document.getElementById('rc-delta');
        tgt.oninput = () => {
          const p = parseRupeePreview(tgt.value);
          if (p === null) { dl.textContent = 'Enter a valid amount'; return; }
          const diff = p - Number(acc.balance_paise);
          dl.textContent = diff === 0 ? 'Balanced! No adjustment needed.' : `Adjustment: ${formatINR(diff, true, true)} (${diff > 0 ? 'Income' : 'Expense'})`;
          dl.style.color = diff > 0 ? 'var(--success)' : (diff < 0 ? 'var(--danger)' : 'var(--text)');
        };
        document.getElementById('rc-cancel').onclick = closeModal;
        document.getElementById('rc-save').onclick = async () => {
          try {
            await api(`/api/accounts/${acc.id}/reconcile`, {
              method: 'POST',
              body: { target_balance: tgt.value.trim(), note: document.getElementById('rc-note').value.trim() },
            });
            closeModal();
            await refreshLookups();
            showToast('Balance reconciled!', 'success');
            renderCurrentPage();
          } catch (ex) {
            const er = document.getElementById('rc-err'); er.textContent = ex.message; er.classList.remove('hidden');
          }
        };
      },
    });
  }

  // ==================== PAGE 4: BUDGETS ====================
  async function renderBudgets(el) {
    const res = await api(`/api/budgets?month=${encodeURIComponent(state.month)}`);
    const budgets = res.budgets || [];
    const overall = budgets.find((b) => b.category_id === null);
    const cats = budgets.filter((b) => b.category_id !== null);

    el.innerHTML = `<div class="stack">
      <div class="page-header">
        <div><h1 class="page-h1">Monthly Budgets</h1><div class="page-sub">${escapeHtml(res.month_label)} • Track safe daily spend &amp; end-of-month projections.</div></div>
        <div class="header-actions">
          <button class="btn btn-secondary btn-sm" id="bg-copy-btn">${icon('refresh', 15)} Copy Previous Month</button>
          <button class="btn btn-primary btn-sm" id="bg-add-btn">${icon('plus', 15, '#FFFFFF')} Set Budget</button>
        </div>
      </div>

      ${overall ? budgetCardHtml(overall, true) : ''}
      ${!budgets.length ? `<div class="card empty-state">${icon('pie_chart', 34, 'var(--text-muted)')}<h4>No budgets for ${escapeHtml(res.month_label)}</h4><p>Copy last month's limits or create a category/overall budget to unlock smart alerts.</p></div>`
        : `<div class="grid-3">${cats.map((b) => budgetCardHtml(b, false)).join('')}</div>`}
    </div>`;

    document.getElementById('bg-add-btn').onclick = () => openBudgetModal();
    document.getElementById('bg-copy-btn').onclick = async () => {
      try {
        const r = await api(`/api/budgets/copy-prev?month=${encodeURIComponent(state.month)}`, { method: 'POST' });
        showToast(r.copied ? `Copied ${r.copied} budget(s) from previous month!` : 'No new budgets to copy.', r.copied ? 'success' : 'info');
        renderBudgets(el);
      } catch (err) { showToast(err.message, 'error'); }
    };
    el.querySelectorAll('[data-bg-edit]').forEach((b) => {
      b.onclick = () => openBudgetModal(budgets.find((x) => x.id === Number(b.dataset.bgEdit)));
    });
    el.querySelectorAll('[data-bg-del]').forEach((b) => {
      b.onclick = async () => {
        const ok = await confirmModal('Delete Budget', 'Remove this budget limit and its alerts?', 'Delete');
        if (!ok) return;
        await api(`/api/budgets/${b.dataset.bgDel}`, { method: 'DELETE' });
        showToast('Budget removed.', 'success');
        renderBudgets(el);
      };
    });
  }

  function budgetCardHtml(b, isOverall) {
    const col = b.status === 'exceeded' ? 'var(--danger)' : b.status === 'warning' ? 'var(--warning)' : 'var(--success)';
    const soft = b.status === 'exceeded' ? 'var(--danger-soft)' : b.status === 'warning' ? 'var(--warning-soft)' : 'var(--success-soft)';
    const lbl = b.status === 'exceeded' ? 'EXCEEDED' : b.status === 'warning' ? 'WARNING' : 'ON TRACK';
    return `<div class="card budget-card" ${isOverall ? 'style="border-color:var(--primary)"' : ''}>
      <div class="card-head">
        <div>
          <div class="section-title">${escapeHtml(b.label)}</div>
          <div class="page-sub tabular">${formatINR(b.spent_paise)} spent of ${formatINR(b.limit_paise)}</div>
        </div>
        ${badge(lbl, col, soft)}
      </div>
      <div class="pbar-track" style="height:9px;margin-bottom:10px"><div class="pbar-fill" style="width:${Math.min(100, b.pct)}%;background:${col}"></div></div>
      <div style="display:flex;justify-content:space-between;font-size:12px;flex-wrap:wrap;gap:6px">
        <span class="tabular" style="color:${b.remaining_paise >= 0 ? 'var(--success)' : 'var(--danger)'};font-weight:700">${b.remaining_paise >= 0 ? `${formatINR(b.remaining_paise)} left` : `${formatINR(Math.abs(b.remaining_paise))} over`}</span>
        <span class="muted tabular">${Number(b.pct).toFixed(1)}% used</span>
      </div>
      <div class="card-alt" style="margin-top:10px;padding:8px 10px;display:flex;justify-content:space-between;font-size:11.5px;flex-wrap:wrap;gap:6px">
        <span>Safe/day: <strong class="tabular">${formatINR(b.daily_safe_paise)}</strong></span>
        <span>Projected EOM: <strong class="tabular" style="color:${b.projected_paise > b.limit_paise ? 'var(--danger)' : 'var(--text)'}">${formatINR(b.projected_paise)}</strong></span>
      </div>
      <div class="card-actions">
        <button class="btn btn-secondary btn-sm" data-bg-edit="${b.id}">Edit Limit</button>
        <button class="btn btn-ghost btn-sm" data-bg-del="${b.id}" style="color:var(--danger)">${icon('trash', 14)}</button>
      </div>
    </div>`;
  }

  function openBudgetModal(bg = null) {
    const expCats = state.categories.filter((c) => c.cat_type === 'expense');
    openModal({
      title: bg ? `Edit Budget: ${bg.label}` : 'Set Monthly Budget',
      bodyHtml: `<div id="bm-err" class="banner-error hidden"></div>
        <div class="field"><label>Category</label>
          <select id="bm-cat" ${bg ? 'disabled' : ''}>
            <option value="">Overall Monthly Budget</option>
            ${expCats.map((c) => `<option value="${c.id}" ${bg && Number(bg.category_id) === Number(c.id) ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('')}
          </select>
        </div>
        <div class="field"><label>Monthly Limit (₹) for ${escapeHtml(monthLabel(state.month))}</label><input id="bm-lim" type="text" inputmode="decimal" value="${bg ? paiseToInput(bg.limit_paise) : ''}" placeholder="e.g. 15000" /></div>`,
      footHtml: `<button class="btn btn-secondary" id="bm-cancel">Cancel</button><button class="btn btn-primary" id="bm-save">Save Budget</button>`,
      onOpen: () => {
        document.getElementById('bm-cancel').onclick = closeModal;
        document.getElementById('bm-save').onclick = async () => {
          const cid = bg ? bg.category_id : (document.getElementById('bm-cat').value ? Number(document.getElementById('bm-cat').value) : null);
          try {
            await api('/api/budgets', { method: 'POST', body: { category_id: cid, month_year: state.month, limit: document.getElementById('bm-lim').value.trim() } });
            closeModal();
            showToast('Budget saved!', 'success');
            renderCurrentPage();
          } catch (ex) {
            const er = document.getElementById('bm-err'); er.textContent = ex.message; er.classList.remove('hidden');
          }
        };
      },
    });
  }

  // ==================== PAGE 5: SAVINGS GOALS ====================
  async function renderGoals(el) {
    const res = await api('/api/goals');
    const goals = res.goals || [];
    const saved = goals.reduce((s, g) => s + g.current_paise, 0);
    const target = goals.reduce((s, g) => s + g.target_paise, 0);
    const pct = target > 0 ? Math.min(100, (saved / target) * 100) : 0;

    el.innerHTML = `<div class="stack">
      <div class="page-header">
        <div><h1 class="page-h1">Savings Goals</h1><div class="page-sub">Plan milestones, track monthly savings targets, and maintain full contribution history.</div></div>
        <button class="btn btn-primary btn-sm" id="gl-add-btn">${icon('plus', 15, '#FFFFFF')} New Goal</button>
      </div>

      <div class="card"><div class="summary-strip">
        <div class="stat-block"><div class="kpi-label">Total Saved</div><div class="val tabular" style="color:var(--success)">${formatINR(saved)}</div></div>
        <div class="stat-block"><div class="kpi-label">Total Target</div><div class="val tabular">${formatINR(target)}</div></div>
        <div class="stat-block"><div class="kpi-label">Overall Progress</div><div class="val tabular" style="color:var(--primary-text)">${pct.toFixed(1)}%</div></div>
        <div class="stat-block"><div class="kpi-label">Active Goals</div><div class="val tabular">${goals.filter((g) => g.status === 'active').length}</div></div>
        <div class="stat-block"><div class="kpi-label">Completed</div><div class="val tabular" style="color:var(--success)">${goals.filter((g) => g.status === 'completed').length}</div></div>
      </div></div>

      ${!goals.length ? `<div class="card empty-state">${icon('target', 34, 'var(--text-muted)')}<h4>No savings goals yet</h4><p>Create your first goal to visualize progress with radial rings.</p></div>`
        : `<div class="grid-2">${goals.map((g) => `
          <div class="card">
            <div class="goal-card-body" style="display:flex;gap:16px;align-items:center">
              <div style="flex-shrink:0">${FVCharts.radialGaugeSVG(g.pct, g.color || '#10B981', 96, 8, `${Math.round(g.pct)}%`, g.status === 'completed' ? 'DONE' : '')}</div>
              <div style="flex:1;min-width:0">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px" class="t-row">
                  <span style="font-size:16px;font-weight:800">${escapeHtml(g.title)}</span>
                  ${g.status === 'completed' ? badge('COMPLETED', 'var(--success)', 'var(--success-soft)') : ''}
                </div>
                ${g.description ? `<div class="page-sub" style="margin-bottom:6px">${escapeHtml(g.description)}</div>` : ''}
                <div class="tabular" style="font-size:13.5px;font-weight:700">${formatINR(g.current_paise, true)} <span class="muted" style="font-weight:500">of ${formatINR(g.target_paise)}</span></div>
                <div class="subtle" style="font-size:11.5px;margin-top:4px">
                  ${g.deadline ? `Deadline: ${escapeHtml(g.deadline)} (${g.days_left >= 0 ? `${g.days_left} days left` : 'Overdue'})` : 'No deadline'}
                  ${g.required_monthly_paise > 0 && g.status !== 'completed' ? ` • Need ~${formatINR(g.required_monthly_paise)}/mo` : ''}
                </div>
                <div class="card-actions">
                  <button class="btn btn-success btn-sm" data-gl-dep="${g.id}">+ Add Money</button>
                  <button class="btn btn-secondary btn-sm" data-gl-wd="${g.id}">Withdraw</button>
                  <button class="btn btn-ghost btn-sm" data-gl-hist="${g.id}">History</button>
                  <button class="btn btn-ghost btn-sm" data-gl-edit="${g.id}">${icon('edit', 14)}</button>
                  <button class="btn btn-ghost btn-sm" data-gl-del="${g.id}" style="color:var(--danger)">${icon('trash', 14)}</button>
                </div>
              </div>
            </div>
          </div>`).join('')}</div>`}
    </div>`;

    document.getElementById('gl-add-btn').onclick = () => openGoalModal();
    el.querySelectorAll('[data-gl-dep]').forEach((b) => { b.onclick = () => openGoalAdjustModal(goals.find((x) => x.id === Number(b.dataset.glDep)), 'deposit'); });
    el.querySelectorAll('[data-gl-wd]').forEach((b) => { b.onclick = () => openGoalAdjustModal(goals.find((x) => x.id === Number(b.dataset.glWd)), 'withdraw'); });
    el.querySelectorAll('[data-gl-hist]').forEach((b) => { b.onclick = () => openGoalHistoryModal(goals.find((x) => x.id === Number(b.dataset.glHist))); });
    el.querySelectorAll('[data-gl-edit]').forEach((b) => { b.onclick = () => openGoalModal(goals.find((x) => x.id === Number(b.dataset.glEdit))); });
    el.querySelectorAll('[data-gl-del]').forEach((b) => {
      b.onclick = async () => {
        const ok = await confirmModal('Delete Goal', 'Delete this goal and its contribution log?', 'Delete');
        if (!ok) return;
        await api(`/api/goals/${b.dataset.glDel}`, { method: 'DELETE' });
        showToast('Goal deleted.', 'success');
        renderGoals(el);
      };
    });
  }

  function openGoalModal(g = null) {
    let color = g?.color || '#10B981';
    openModal({
      title: g ? 'Edit Savings Goal' : 'New Savings Goal',
      bodyHtml: `<div id="gm-err" class="banner-error hidden"></div>
        <div class="field"><label>Goal Title *</label><input id="gm-title" value="${escapeHtml(g?.title || '')}" placeholder="e.g. Emergency Fund, Japan Trip" /></div>
        <div class="grid-2">
          <div class="field"><label>Target Amount (₹) *</label><input id="gm-tgt" type="text" inputmode="decimal" value="${g ? paiseToInput(g.target_paise) : ''}" /></div>
          ${g ? `<div class="field"><label>Target Deadline</label><input id="gm-dl" type="date" value="${escapeHtml(g?.deadline || '')}" /></div>` : `<div class="field"><label>Initial Saved (₹)</label><input id="gm-cur" type="text" inputmode="decimal" value="0" /></div>`}
        </div>
        ${g ? '' : `<div class="field"><label>Target Deadline</label><input id="gm-dl" type="date" value="${escapeHtml(g?.deadline || '')}" /></div>`}
        <div class="field"><label>Description</label><textarea id="gm-desc" placeholder="Optional note…">${escapeHtml(g?.description || '')}</textarea></div>
        <div class="field"><label>Accent Color</label>${colorSwatchHtml(color, 'gm')}</div>`,
      footHtml: `<button class="btn btn-secondary" id="gm-cancel">Cancel</button><button class="btn btn-primary" id="gm-save">${g ? 'Update Goal' : 'Create Goal'}</button>`,
      onOpen: () => {
        document.getElementById('gm-cancel').onclick = closeModal;
        document.querySelectorAll('#gm-sw .swatch').forEach((s) => {
          s.onclick = () => {
            color = s.dataset.col;
            document.querySelectorAll('#gm-sw .swatch').forEach((x) => x.classList.toggle('selected', x === s));
          };
        });
        document.getElementById('gm-save').onclick = async () => {
          const body = {
            title: document.getElementById('gm-title').value.trim(),
            target: document.getElementById('gm-tgt').value.trim(),
            current: document.getElementById('gm-cur')?.value || '0',
            deadline: document.getElementById('gm-dl').value || null,
            description: document.getElementById('gm-desc').value.trim(),
            color, icon: g?.icon || 'shield',
          };
          try {
            if (g) await api(`/api/goals/${g.id}`, { method: 'PUT', body });
            else await api('/api/goals', { method: 'POST', body });
            closeModal();
            showToast(g ? 'Goal updated!' : 'Goal created!', 'success');
            renderCurrentPage();
          } catch (ex) {
            const er = document.getElementById('gm-err'); er.textContent = ex.message; er.classList.remove('hidden');
          }
        };
      },
    });
  }

  function openGoalAdjustModal(g, mode) {
    const activeAccs = state.accounts.filter((a) => a.is_active);
    const chips = [1000, 2500, 5000, 10000, 25000];
    openModal({
      title: `${mode === 'deposit' ? 'Add Money to' : 'Withdraw from'} ${g.title}`,
      bodyHtml: `<div id="ga-err" class="banner-error hidden"></div>
        <div class="chip-row">${chips.map((c) => `<button type="button" class="btn btn-secondary btn-sm" data-chip="${c}">₹${_indianGroup(String(c))}</button>`).join('')}</div>
        <div class="grid-2">
          <div class="field"><label>Amount (₹) *</label><input id="ga-amt" type="text" inputmode="decimal" placeholder="0.00" /></div>
          <div class="field"><label>Date</label><input id="ga-date" type="date" value="${todayISO()}" /></div>
        </div>
        <div class="field"><label class="chk-label"><input type="checkbox" id="ga-link" /> Also record as ${mode === 'deposit' ? 'Expense (SIP & Savings)' : 'Income'} transaction</label></div>
        <div class="field hidden" id="ga-acc-wrap"><label>Account</label><select id="ga-acc">${activeAccs.map((a) => `<option value="${a.id}">${escapeHtml(a.name)} (${formatINR(a.balance_paise)})</option>`).join('')}</select></div>
        <div class="field"><label>Note</label><input id="ga-note" placeholder="Optional note…" /></div>`,
      footHtml: `<button class="btn btn-secondary" id="ga-cancel">Cancel</button><button class="btn ${mode === 'deposit' ? 'btn-success' : 'btn-primary'}" id="ga-save">${mode === 'deposit' ? 'Add Money' : 'Withdraw'}</button>`,
      onOpen: () => {
        document.getElementById('ga-cancel').onclick = closeModal;
        document.querySelectorAll('[data-chip]').forEach((c) => { c.onclick = () => { document.getElementById('ga-amt').value = c.dataset.chip; }; });
        document.getElementById('ga-link').onchange = (e) => document.getElementById('ga-acc-wrap').classList.toggle('hidden', !e.target.checked);
        document.getElementById('ga-save').onclick = async () => {
          const link = document.getElementById('ga-link').checked;
          try {
            const res = await api(`/api/goals/${g.id}/adjust`, {
              method: 'POST',
              body: {
                mode,
                amount: document.getElementById('ga-amt').value.trim(),
                entry_date: document.getElementById('ga-date').value,
                link_transaction: link,
                account_id: link ? Number(document.getElementById('ga-acc').value) : null,
                note: document.getElementById('ga-note').value.trim(),
              },
            });
            closeModal();
            await refreshLookups();
            showToast(res.goal?.just_completed ? `Congratulations! Goal "${g.title}" completed!` : 'Goal updated!', 'success');
            renderCurrentPage();
          } catch (ex) {
            const er = document.getElementById('ga-err'); er.textContent = ex.message; er.classList.remove('hidden');
          }
        };
      },
    });
  }

  async function openGoalHistoryModal(g) {
    const res = await api(`/api/goals/${g.id}/contributions`);
    const rows = res.contributions || [];
    openModal({
      title: `Contribution History: ${g.title}`,
      bodyHtml: !rows.length ? `<div class="empty-state"><p>No contribution entries recorded yet.</p></div>`
        : `<div class="table-wrap"><table class="data-table" style="min-width:420px"><thead><tr><th>Date</th><th>Type</th><th>Note</th><th class="r">Amount</th></tr></thead>
          <tbody>${rows.map((r) => `<tr><td class="tabular">${escapeHtml(r.entry_date)}</td><td>${badge(r.entry_type.toUpperCase(), r.entry_type === 'deposit' ? 'var(--success)' : 'var(--danger)')}</td><td class="muted">${escapeHtml(r.note || (r.account_name || '-'))}</td><td class="r tabular" style="font-weight:700">${r.entry_type === 'deposit' ? '+' : '-'}${formatINR(r.amount_paise, true)}</td></tr>`).join('')}</tbody></table></div>`,
      footHtml: `<button class="btn btn-secondary" id="gh-ok">Close</button>`,
      onOpen: () => { document.getElementById('gh-ok').onclick = closeModal; },
    });
  }

  // ==================== PAGE 6: RECURRING BILLS ====================
  async function renderBills(el) {
    const res = await api('/api/bills');
    const bills = res.bills || [];
    const payments = res.payments || [];
    const monthlyFixed = bills.filter((b) => b.is_active).reduce((s, b) => s + Number(b.monthly_equiv_paise || 0), 0);

    el.innerHTML = `<div class="stack">
      <div class="page-header">
        <div><h1 class="page-h1">Recurring Bills &amp; Subscriptions</h1><div class="page-sub">Auto-anchored due dates (no month-end drift) and 1-click payment posting.</div></div>
        <button class="btn btn-primary btn-sm" id="bl-add-btn">${icon('plus', 15, '#FFFFFF')} Add Bill</button>
      </div>

      <div class="card"><div class="summary-strip">
        <div class="stat-block"><div class="kpi-label">Monthly Fixed Est.</div><div class="val tabular">${formatINR(monthlyFixed)}</div></div>
        <div class="stat-block"><div class="kpi-label">Active Bills</div><div class="val tabular">${bills.filter((b) => b.is_active).length}</div></div>
        <div class="stat-block"><div class="kpi-label">Overdue</div><div class="val tabular" style="color:var(--danger)">${bills.filter((b) => b.status === 'overdue').length}</div></div>
        <div class="stat-block"><div class="kpi-label">Due Soon</div><div class="val tabular" style="color:var(--warning)">${bills.filter((b) => b.status === 'due_soon').length}</div></div>
      </div></div>

      ${!bills.length ? `<div class="card empty-state">${icon('calendar_clock', 34, 'var(--text-muted)')}<h4>No recurring bills</h4><p>Add rent, SIPs, EMI, or OTT subscriptions to never miss a due date.</p></div>`
        : `<div class="list-stack">${bills.map((b) => {
          const stCol = b.status === 'overdue' ? 'var(--danger)' : b.status === 'due_soon' ? 'var(--warning)' : (b.status === 'paused' ? 'var(--text-muted)' : 'var(--info)');
          return `<div class="card bills-row">
            <div class="bills-main">
              <div class="icon-badge" style="background:${stCol}22;color:${stCol}">${icon('calendar_clock', 18)}</div>
              <div class="bills-info">
                <div class="bills-title-line">
                  <strong>${escapeHtml(b.title)}</strong>
                  <span class="bills-amt tabular">${formatINR(b.amount_paise, true)}</span>
                </div>
                <div class="bills-badges">
                  ${badge(b.status.replace('_', ' ').toUpperCase(), stCol)}
                  ${badge(freqLabel(b.frequency), 'var(--text-secondary)', 'var(--surface-alt)')}
                </div>
                <div class="page-sub">Due: ${escapeHtml(b.next_due_date)} (${b.days_until_due < 0 ? `${Math.abs(b.days_until_due)}d overdue` : `${b.days_until_due}d left`}) • ${escapeHtml(b.category_name || 'Uncategorized')} • ${escapeHtml(b.account_name || 'Default')}</div>
              </div>
            </div>
            <div class="bills-actions">
              <div class="bills-amt-desktop tabular">${formatINR(b.amount_paise, true)}</div>
              ${b.is_active ? `<button class="btn btn-success btn-sm" data-bl-pay="${b.id}">${icon('check', 14)} Mark Paid</button>` : ''}
              <button class="btn btn-ghost btn-sm" data-bl-edit="${b.id}" aria-label="Edit">${icon('edit', 14)}</button>
              <button class="btn btn-ghost btn-sm" data-bl-del="${b.id}" style="color:var(--danger)" aria-label="Delete">${icon('trash', 14)}</button>
            </div>
          </div>`;
        }).join('')}</div>`}

      ${payments.length ? `<div class="card" style="padding:0;overflow:hidden">
        <div style="padding:14px 18px"><span class="section-title">Recent Payment History</span></div>
        <div class="table-wrap"><table class="data-table" style="min-width:440px"><thead><tr><th>Paid Date</th><th>Bill</th><th>Frequency</th><th class="r">Amount</th></tr></thead>
        <tbody>${payments.map((p) => `<tr><td class="tabular">${escapeHtml(p.paid_date)}</td><td><strong>${escapeHtml(p.bill_title)}</strong></td><td class="muted">${escapeHtml(freqLabel(p.frequency))}</td><td class="r tabular" style="font-weight:700">${formatINR(p.amount_paise, true)}</td></tr>`).join('')}</tbody></table></div>
      </div>` : ''}
    </div>`;

    document.getElementById('bl-add-btn').onclick = () => openBillModal();
    el.querySelectorAll('[data-bl-pay]').forEach((b) => {
      b.onclick = async () => {
        try {
          const r = await api(`/api/bills/${b.dataset.blPay}/pay`, { method: 'POST' });
          showToast(`Paid! Next due: ${r.next_due_date}`, 'success');
          await refreshLookups();
          renderBills(el);
        } catch (err) { showToast(err.message, 'error'); }
      };
    });
    el.querySelectorAll('[data-bl-edit]').forEach((b) => { b.onclick = () => openBillModal(bills.find((x) => x.id === Number(b.dataset.blEdit))); });
    el.querySelectorAll('[data-bl-del]').forEach((b) => {
      b.onclick = async () => {
        const ok = await confirmModal('Delete Bill', 'Delete this recurring bill and its alerts?', 'Delete');
        if (!ok) return;
        await api(`/api/bills/${b.dataset.blDel}`, { method: 'DELETE' });
        showToast('Bill deleted.', 'success');
        renderBills(el);
      };
    });
  }

  function openBillModal(b = null) {
    const expCats = state.categories.filter((c) => c.cat_type === 'expense');
    const activeAccs = state.accounts.filter((a) => a.is_active);
    const freqs = state.meta?.frequencies || [['monthly', 'Monthly']];
    openModal({
      title: b ? 'Edit Recurring Bill' : 'Add Recurring Bill',
      bodyHtml: `<div id="blm-err" class="banner-error hidden"></div>
        <div class="field"><label>Title *</label><input id="blm-title" value="${escapeHtml(b?.title || '')}" placeholder="e.g. House Rent, Netflix, JioFiber" /></div>
        <div class="grid-2">
          <div class="field"><label>Amount (₹) *</label><input id="blm-amt" type="text" inputmode="decimal" value="${b ? paiseToInput(b.amount_paise) : ''}" /></div>
          <div class="field"><label>Frequency</label><select id="blm-freq">${freqs.map(([k, l]) => `<option value="${k}" ${(b?.frequency || 'monthly') === k ? 'selected' : ''}>${escapeHtml(l)}</option>`).join('')}</select></div>
          <div class="field"><label>Next Due Date *</label><input id="blm-due" type="date" value="${escapeHtml(b?.next_due_date || todayISO())}" /></div>
          <div class="field"><label>Remind Days Before</label><input id="blm-rem" type="number" min="0" max="30" value="${b?.auto_remind_days ?? 5}" /></div>
          <div class="field"><label>Category</label><select id="blm-cat"><option value="">None</option>${expCats.map((c) => `<option value="${c.id}" ${b && Number(b.category_id) === Number(c.id) ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('')}</select></div>
          <div class="field"><label>Account</label><select id="blm-acc"><option value="">Default Active</option>${activeAccs.map((a) => `<option value="${a.id}" ${b && Number(b.account_id) === Number(a.id) ? 'selected' : ''}>${escapeHtml(a.name)}</option>`).join('')}</select></div>
        </div>
        <div class="field"><label class="chk-label"><input type="checkbox" id="blm-act" ${!b || b.is_active ? 'checked' : ''} /> Active (include in reminders &amp; fixed total)</label></div>
        <div class="field"><label>Notes</label><textarea id="blm-notes">${escapeHtml(b?.notes || '')}</textarea></div>`,
      footHtml: `<button class="btn btn-secondary" id="blm-cancel">Cancel</button><button class="btn btn-primary" id="blm-save">${b ? 'Update Bill' : 'Save Bill'}</button>`,
      onOpen: () => {
        document.getElementById('blm-cancel').onclick = closeModal;
        document.getElementById('blm-save').onclick = async () => {
          const body = {
            title: document.getElementById('blm-title').value.trim(),
            amount: document.getElementById('blm-amt').value.trim(),
            frequency: document.getElementById('blm-freq').value,
            next_due_date: document.getElementById('blm-due').value,
            auto_remind_days: Number(document.getElementById('blm-rem').value || 5),
            category_id: document.getElementById('blm-cat').value ? Number(document.getElementById('blm-cat').value) : null,
            account_id: document.getElementById('blm-acc').value ? Number(document.getElementById('blm-acc').value) : null,
            notes: document.getElementById('blm-notes').value.trim(),
            is_active: document.getElementById('blm-act').checked,
          };
          try {
            if (b) await api(`/api/bills/${b.id}`, { method: 'PUT', body });
            else await api('/api/bills', { method: 'POST', body });
            closeModal();
            showToast(b ? 'Bill updated!' : 'Bill added!', 'success');
            renderCurrentPage();
          } catch (ex) {
            const er = document.getElementById('blm-err'); er.textContent = ex.message; er.classList.remove('hidden');
          }
        };
      },
    });
  }

  // ==================== PAGE 7: ANALYTICS & ML FORECAST ====================
  async function renderAnalytics(el) {
    const d = await api(`/api/analytics?month=${encodeURIComponent(state.month)}&months=${state.anMonths}`);
    state.lastChartData = d;
    const fc = d.forecast;

    el.innerHTML = `<div class="stack">
      <div class="page-header">
        <div><h1 class="page-h1">Analytics &amp; ML Forecast</h1><div class="page-sub">${escapeHtml(d.month_label)} • Ridge regression expense prediction, daily heatmap &amp; insights.</div></div>
        <div class="seg-control" style="margin:0;width:156px">
          ${[3, 6, 12].map((m) => `<button class="seg-btn ${state.anMonths === m ? 'active' : ''}" data-anm="${m}" style="padding:5px 8px">${m}M</button>`).join('')}
        </div>
      </div>

      <div class="grid-2">
        <div class="card"><div class="card-head"><span class="section-title">Income vs Expense &amp; Net Savings</span></div><div id="an-grouped"></div></div>
        <div class="card"><div class="card-head"><span class="section-title">Net Worth Trajectory</span></div><div id="an-nw"></div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-head">
            <div><div class="section-title">ML Expense Forecast (${escapeHtml(fc.target_label)})</div><div class="page-sub">${escapeHtml(fc.method)}</div></div>
            ${badge(fc.confidence, fc.ready ? 'var(--info)' : 'var(--warning)')}
          </div>
          <div style="display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:8px">
            <span class="tabular" style="font-size:28px;font-weight:800">${formatINR(fc.predicted_paise)}</span>
            ${fc.ready ? badge(`${fc.trend_direction.toUpperCase()} (${fc.trend_pct >= 0 ? '+' : ''}${fc.trend_pct.toFixed(1)}%)`, fc.trend_direction === 'rising' ? 'var(--danger)' : (fc.trend_direction === 'falling' ? 'var(--success)' : 'var(--primary-text)')) : ''}
          </div>
          <div class="page-sub tabular" style="margin-bottom:14px">Expected range: ${formatINR(fc.low_paise)} – ${formatINR(fc.high_paise)}</div>
          <div class="section-title" style="font-size:12.5px;margin-bottom:8px">Top 5 Category Forecasts</div>
          <div id="an-fc-bars"></div>
        </div>

        <div class="card">
          <div class="card-head"><span class="section-title">Financial Health Score</span>${badge(`Grade ${d.health.grade}`, d.health.color)}</div>
          <div style="display:flex;align-items:center;gap:18px;flex-wrap:wrap">
            <div>${FVCharts.radialGaugeSVG(d.health.score, d.health.color, 126, 11, String(d.health.score), d.health.label.toUpperCase())}</div>
            <div style="flex:1;min-width:190px;display:flex;flex-direction:column;gap:9px">
              ${d.health.pillars.map((p) => `<div>
                <div style="display:flex;justify-content:space-between;font-size:12px"><strong>${escapeHtml(p.name)}</strong><span class="tabular">${p.score}/${p.max}</span></div>
                <div class="pbar-track" style="height:6px;margin:3px 0"><div class="pbar-fill" style="width:${(p.score / p.max) * 100}%;background:${p.score / p.max >= 0.75 ? 'var(--success)' : (p.score / p.max >= 0.45 ? 'var(--warning)' : 'var(--danger)')}"></div></div>
                <div class="subtle" style="font-size:10.5px">${escapeHtml(p.note)}</div>
              </div>`).join('')}
            </div>
          </div>
        </div>
      </div>

      <div class="grid-3">
        <div class="card"><div class="card-head"><span class="section-title">Daily Spending Heatmap</span><span class="page-sub">${d.heatmap.active_days} active days</span></div><div id="an-heatmap"></div></div>
        <div class="card"><div class="card-head"><span class="section-title">Weekday Spending</span></div><div id="an-weekday"></div></div>
        <div class="card"><div class="card-head"><span class="section-title">Income Sources</span></div><div id="an-inc-donut"></div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-head"><span class="section-title">Smart Financial Insights</span></div>
          <div class="list-stack">${(d.insights || []).map((ins) => {
            const col = { success: 'var(--success)', warning: 'var(--warning)', danger: 'var(--danger)' }[ins.level] || 'var(--primary-text)';
            return `<div class="card-alt" style="border-left:3px solid ${col}">
              <div style="display:flex;justify-content:space-between;gap:8px"><strong>${escapeHtml(ins.title)}</strong>${badge(ins.metric, col)}</div>
              <div class="page-sub" style="margin-top:4px">${escapeHtml(ins.detail)}</div>
            </div>`;
          }).join('')}</div>
        </div>
        <div class="card"><div class="card-head"><span class="section-title">Top Merchants &amp; Payees</span></div><div id="an-merchants"></div></div>
      </div>
    </div>`;

    FVCharts.renderGroupedCashFlowChart(document.getElementById('an-grouped'), d.cashflow);
    FVCharts.renderNetWorthChart(document.getElementById('an-nw'), d.cashflow);
    FVCharts.renderHorizontalBars(document.getElementById('an-fc-bars'), (fc.category_forecasts || []).map((c) => ({ label: c.name, value: c.predicted_paise, color: c.color })));
    FVCharts.renderCalendarHeatmap(document.getElementById('an-heatmap'), d.heatmap, (iso) => {
      state.txFilters = { ...state.txFilters, range: 'custom', date_from: iso, date_to: iso, tx_type: 'expense', category_id: '', page: 0 };
      navigate('transactions');
    });
    FVCharts.renderHorizontalBars(document.getElementById('an-weekday'), (d.weekday || []).map((w) => ({ label: w.day, value: w.amount_paise, color: 'var(--primary)' })));
    FVCharts.renderDonutChart(document.getElementById('an-inc-donut'), d.income_breakdown, 'INCOME');
    FVCharts.renderHorizontalBars(document.getElementById('an-merchants'), (d.merchants || []).map((m) => ({ label: m.title, value: m.amount_paise, color: 'var(--danger)' })));

    el.querySelectorAll('[data-anm]').forEach((b) => {
      b.onclick = () => { state.anMonths = Number(b.dataset.anm); renderAnalytics(el); };
    });
  }

  // ==================== PAGE 8: REPORTS & BACKUP ====================
  async function renderReports(el) {
    const b = monthBounds(state.month);
    const isSqlite = state.meta?.db_backend === 'sqlite';

    el.innerHTML = `<div class="stack">
      <div class="page-header">
        <div><h1 class="page-h1">Reports &amp; Exports</h1><div class="page-sub">Download audit-ready vector PDF statements, live-formula Excel workbooks, CSV ledgers &amp; backups.</div></div>
      </div>

      <div class="card">
        <div class="card-head"><span class="section-title">Report Period</span></div>
        <div class="seg-control" style="max-width:340px">
          <button class="seg-btn active" id="rp-m-btn">Selected Month (${escapeHtml(monthLabel(state.month, true))})</button>
          <button class="seg-btn" id="rp-c-btn">Custom Date Range</button>
        </div>
        <div id="rp-custom" class="custom-dates hidden" style="margin-bottom:12px">
          <span class="muted">From</span><input id="rp-from" type="date" value="${b.from}" />
          <span class="muted">To</span><input id="rp-to" type="date" value="${b.to}" />
          <button class="btn btn-secondary btn-sm" id="rp-refresh">Preview</button>
        </div>
        <div id="rp-preview" class="summary-strip" style="margin-top:12px"></div>
      </div>

      <div class="grid-3">
        <div class="card report-card">
          <div class="icon-badge" style="background:var(--danger-soft);color:var(--danger);margin-bottom:10px">${icon('file_text', 18)}</div>
          <div class="section-title">Vector A4 PDF Statement</div>
          <p class="page-sub" style="margin:6px 0 14px">Executive KPI summary, expense bars, budgets, insights, and complete transaction ledger.</p>
          <a class="btn btn-primary btn-block" id="dl-pdf" href="/api/reports/pdf?month=${encodeURIComponent(state.month)}">${icon('download', 15, '#FFFFFF')} Download PDF</a>
        </div>
        <div class="card report-card">
          <div class="icon-badge" style="background:var(--success-soft);color:var(--success);margin-bottom:10px">${icon('bar_chart', 18)}</div>
          <div class="section-title">Excel Workbook (.xlsx)</div>
          <p class="page-sub" style="margin:6px 0 14px">5 formatted sheets (Summary, Transactions, Budgets, Goals, Accounts) with live SUM/SUMIF formulas.</p>
          <a class="btn btn-success btn-block" id="dl-xlsx" href="/api/reports/excel?month=${encodeURIComponent(state.month)}">${icon('download', 15)} Download Excel</a>
        </div>
        <div class="card report-card">
          <div class="icon-badge" style="background:var(--info-soft);color:var(--info);margin-bottom:10px">${icon('file_text', 18)}</div>
          <div class="section-title">Raw CSV Ledger</div>
          <p class="page-sub" style="margin:6px 0 14px">UTF-8 BOM CSV compatible with Excel, Google Sheets, tax filing, and FinVault re-import.</p>
          <a class="btn btn-secondary btn-block" id="dl-csv" href="/api/reports/csv?month=${encodeURIComponent(state.month)}">${icon('download', 15)} Download CSV</a>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><span class="section-title">Database Backup &amp; Restore</span>${badge(isSqlite ? 'SQLite Local Mode' : 'PostgreSQL Cloud Mode', isSqlite ? 'var(--success)' : 'var(--info)')}</div>
        ${isSqlite ? `<p class="page-sub" style="margin-bottom:12px">Download a verified online SQLite snapshot (.db) or restore from a previous FinVault backup file.</p>
          <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
            <a class="btn btn-secondary btn-sm" href="/api/reports/backup">${icon('download', 15)} Download .db Backup</a>
            <label class="btn btn-secondary btn-sm" style="cursor:pointer">${icon('upload', 15)} Restore .db Backup<input type="file" id="rp-restore-file" accept=".db,.sqlite,.sqlite3" hidden /></label>
          </div>`
          : `<p class="page-sub">You are running on managed Render PostgreSQL. Cloud snapshots are handled automatically by PostgreSQL; use the Excel/CSV downloads above anytime for portable local backups.</p>`}
      </div>
    </div>`;

    let useCustom = false;
    const updateLinks = async () => {
      const qs = useCustom
        ? `month=${encodeURIComponent(state.month)}&date_from=${encodeURIComponent(document.getElementById('rp-from').value)}&date_to=${encodeURIComponent(document.getElementById('rp-to').value)}`
        : `month=${encodeURIComponent(state.month)}`;
      document.getElementById('dl-pdf').href = `/api/reports/pdf?${qs}`;
      document.getElementById('dl-xlsx').href = `/api/reports/excel?${qs}`;
      document.getElementById('dl-csv').href = `/api/reports/csv?${qs}`;
      const pv = await api(`/api/reports/preview?${qs}`);
      document.getElementById('rp-preview').innerHTML = `
        <div class="stat-block"><div class="kpi-label">Range</div><div style="font-weight:700;font-size:13.5px">${escapeHtml(pv.date_from)} → ${escapeHtml(pv.date_to)}</div></div>
        <div class="stat-block"><div class="kpi-label">Transactions</div><div class="val tabular">${pv.count}</div></div>
        <div class="stat-block"><div class="kpi-label">Income</div><div class="val tabular" style="color:var(--success)">${formatINR(pv.totals.income_paise)}</div></div>
        <div class="stat-block"><div class="kpi-label">Expense</div><div class="val tabular" style="color:var(--danger)">${formatINR(pv.totals.expense_paise)}</div></div>
        <div class="stat-block"><div class="kpi-label">Net Savings</div><div class="val tabular">${formatINR(pv.totals.net_paise, false, true)}</div></div>`;
    };

    document.getElementById('rp-m-btn').onclick = () => {
      useCustom = false;
      document.getElementById('rp-m-btn').classList.add('active');
      document.getElementById('rp-c-btn').classList.remove('active');
      document.getElementById('rp-custom').classList.add('hidden');
      updateLinks();
    };
    document.getElementById('rp-c-btn').onclick = () => {
      useCustom = true;
      document.getElementById('rp-c-btn').classList.add('active');
      document.getElementById('rp-m-btn').classList.remove('active');
      document.getElementById('rp-custom').classList.remove('hidden');
      updateLinks();
    };
    document.getElementById('rp-refresh').onclick = updateLinks;
    window.FVDatePicker?.enhanceDateInputs(el);
    const rf = document.getElementById('rp-restore-file');
    if (rf) {
      rf.onchange = async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        const ok = await confirmModal('Restore Backup', `Replace current database with "${file.name}"?`, 'Restore');
        if (!ok) return;
        const fd = new FormData();
        fd.append('file', file);
        try {
          const r = await api('/api/reports/restore', { method: 'POST', body: fd });
          showToast('Database restored successfully!', 'success');
          if (!r.user_exists) { state.user = null; showAuthView(); }
          else { await refreshLookups(); renderCurrentPage(); }
        } catch (err) { showToast(err.message, 'error'); }
      };
    }
    await updateLinks();
  }

  // ==================== PAGE 9: SETTINGS ====================
  async function renderSettings(el) {
    await refreshLookups(false);
    el.innerHTML = `<div class="stack">
      <div class="page-header"><div><h1 class="page-h1">Settings &amp; Vault Security</h1><div class="page-sub">Manage categories, profile preferences, password, and mathematical ledger audit.</div></div></div>
      <div class="tabs">
        <button class="tab-btn ${state.settingsTab === 'categories' ? 'active' : ''}" data-st="categories">Categories</button>
        <button class="tab-btn ${state.settingsTab === 'profile' ? 'active' : ''}" data-st="profile">Profile &amp; Appearance</button>
        <button class="tab-btn ${state.settingsTab === 'security' ? 'active' : ''}" data-st="security">Security &amp; Vault Audit</button>
      </div>
      <div id="st-body"></div>
    </div>`;

    el.querySelectorAll('[data-st]').forEach((b) => {
      b.onclick = () => { state.settingsTab = b.dataset.st; renderSettings(el); };
    });
    const body = document.getElementById('st-body');

    if (state.settingsTab === 'categories') {
      const list = state.categories.filter((c) => c.cat_type === state.catFilter);
      body.innerHTML = `<div class="stack">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px">
          <div class="seg-control" style="margin:0;width:220px">
            <button class="seg-btn ${state.catFilter === 'expense' ? 'active' : ''}" data-cf-t="expense">Expense</button>
            <button class="seg-btn ${state.catFilter === 'income' ? 'active' : ''}" data-cf-t="income">Income</button>
          </div>
          <button class="btn btn-primary btn-sm" id="cat-add-btn">${icon('plus', 15, '#FFFFFF')} New Category</button>
        </div>
        <div class="grid-3">${list.map((c) => `
          <div class="card" style="display:flex;align-items:center;gap:12px;padding:12px 14px">
            <div class="icon-badge" style="background:${escapeHtml(c.color)}22;color:${escapeHtml(c.color)}">${icon(c.icon, 17)}</div>
            <div style="flex:1;min-width:0">
              <div style="font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escapeHtml(c.name)}</div>
              <div class="subtle" style="font-size:11px">${c.tx_count || 0} transaction(s)</div>
            </div>
            <button class="btn btn-ghost btn-sm" data-cat-edit="${c.id}">${icon('edit', 14)}</button>
            <button class="btn btn-ghost btn-sm" data-cat-del="${c.id}" style="color:var(--danger)">${icon('trash', 14)}</button>
          </div>`).join('')}</div>
      </div>`;
      body.querySelectorAll('[data-cf-t]').forEach((b) => { b.onclick = () => { state.catFilter = b.dataset.cfT; renderSettings(el); }; });
      document.getElementById('cat-add-btn').onclick = () => openCategoryModal(null, state.catFilter);
      body.querySelectorAll('[data-cat-edit]').forEach((b) => { b.onclick = () => openCategoryModal(state.categories.find((x) => x.id === Number(b.dataset.catEdit))); });
      body.querySelectorAll('[data-cat-del]').forEach((b) => {
        b.onclick = async () => {
          const ok = await confirmModal('Delete Category', 'Delete this category? Linked transactions will be reassigned to another category of the same type.', 'Delete');
          if (!ok) return;
          try {
            await api(`/api/categories/${b.dataset.catDel}`, { method: 'DELETE' });
            showToast('Category deleted.', 'success');
            renderSettings(el);
          } catch (err) { showToast(err.message, 'error'); }
        };
      });
    } else if (state.settingsTab === 'profile') {
      const u = state.user;
      body.innerHTML = `<div class="card" style="max-width:560px">
        <div class="section-title" style="margin-bottom:12px">Profile Details</div>
        <div id="pf-err" class="banner-error hidden"></div>
        <div class="field"><label>Full Name</label><input id="pf-name" value="${escapeHtml(u.full_name)}" /></div>
        <div class="field"><label>Email Address</label><input id="pf-email" type="email" value="${escapeHtml(u.email)}" /></div>
        <div class="field"><label>Monthly Income Target (₹)</label><input id="pf-inc" type="text" inputmode="decimal" value="${paiseToInput(u.monthly_income_target_paise)}" /></div>
        <div class="field"><label>Appearance Theme</label>
          <div class="seg-control" style="max-width:240px">
            <button type="button" class="seg-btn ${state.theme === 'dark' ? 'active' : ''}" data-th="dark">Dark Mode</button>
            <button type="button" class="seg-btn ${state.theme === 'light' ? 'active' : ''}" data-th="light">Light Mode</button>
          </div>
        </div>
        <button class="btn btn-primary" id="pf-save">Save Profile</button>
      </div>`;
      body.querySelectorAll('[data-th]').forEach((b) => {
        b.onclick = () => {
          applyTheme(b.dataset.th, true);
          body.querySelectorAll('[data-th]').forEach((x) => x.classList.toggle('active', x === b));
        };
      });
      document.getElementById('pf-save').onclick = async () => {
        try {
          const r = await api('/api/auth/profile', {
            method: 'PUT',
            body: {
              full_name: document.getElementById('pf-name').value.trim(),
              email: document.getElementById('pf-email').value.trim(),
              monthly_income_target: document.getElementById('pf-inc').value.trim() || '0',
            },
          });
          state.user = r.user;
          buildShellChrome();
          showToast('Profile saved!', 'success');
        } catch (ex) {
          const er = document.getElementById('pf-err'); er.textContent = ex.message; er.classList.remove('hidden');
        }
      };
    } else {
      body.innerHTML = `<div class="grid-2">
        <div class="card">
          <div class="section-title" style="margin-bottom:12px">Change Password</div>
          <div id="pwc-err" class="banner-error hidden"></div>
          <div class="field"><label>Current Password</label><input id="pwc-cur" type="password" /></div>
          <div class="field"><label>New Password</label><input id="pwc-new" type="password" placeholder="Min 8 chars, letters & numbers" /></div>
          <button class="btn btn-primary btn-sm" id="pwc-save">Update Password</button>
        </div>
        <div class="card stack">
          <div>
            <div class="section-title">Vault Integrity Audit</div>
            <p class="page-sub" style="margin:4px 0 10px">Verifies database integrity and confirms every account balance equals its complete transaction ledger.</p>
            <button class="btn btn-secondary btn-sm" id="run-audit-btn">${icon('shield', 15)} Run Integrity Audit</button>
            <div id="audit-out" style="margin-top:10px"></div>
          </div>
          <div class="sidebar-divider"></div>
          <div>
            <div class="section-title" style="color:var(--danger)">Danger Zone</div>
            <p class="page-sub" style="margin:4px 0 10px">Reset clears all your transactions, budgets, goals, and bills while keeping your login.</p>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              <button class="btn btn-danger btn-sm" id="reset-data-btn">Reset My Data</button>
              <button class="btn btn-danger btn-sm" id="del-acc-btn">Delete Account</button>
            </div>
          </div>
        </div>
      </div>`;

      document.getElementById('pwc-save').onclick = async () => {
        try {
          await api('/api/auth/password', {
            method: 'PUT',
            body: { current_password: document.getElementById('pwc-cur').value, new_password: document.getElementById('pwc-new').value },
          });
          document.getElementById('pwc-cur').value = '';
          document.getElementById('pwc-new').value = '';
          document.getElementById('pwc-err').classList.add('hidden');
          showToast('Password updated securely!', 'success');
        } catch (ex) {
          const er = document.getElementById('pwc-err'); er.textContent = ex.message; er.classList.remove('hidden');
        }
      };
      document.getElementById('run-audit-btn').onclick = async () => {
        const out = document.getElementById('audit-out');
        out.innerHTML = `<span class="muted">Running audit…</span>`;
        const r = await api('/api/audit', { method: 'POST' });
        const ok = r.db_ok && r.ledger.ok;
        out.innerHTML = `<div class="card-alt" style="border-color:${ok ? 'var(--success)' : 'var(--warning)'}">
          <div style="font-weight:700;color:${ok ? 'var(--success)' : 'var(--warning)'}">${ok ? 'Vault Verified — 0 Drift!' : `Repaired ${r.repaired} mismatch(es)`}</div>
          <div class="page-sub">${escapeHtml(r.db_message)} • Checked ${r.ledger.accounts_checked} account(s) &amp; ${r.ledger.transactions_checked} tx.</div>
        </div>`;
      };
      document.getElementById('reset-data-btn').onclick = async () => {
        const ok = await confirmModal('Reset All Data', 'This will permanently delete all your transactions, budgets, goals, and bills. Your login remains active.', 'Reset Everything');
        if (!ok) return;
        await api('/api/auth/reset-data', { method: 'POST' });
        await refreshLookups();
        showToast('Account data reset to clean defaults.', 'success');
        navigate('dashboard');
      };
      document.getElementById('del-acc-btn').onclick = async () => {
        const ok = await confirmModal('Delete Account Permanently', 'This will permanently erase your account and all data. This cannot be undone.', 'Delete Forever');
        if (!ok) return;
        await api('/api/auth/account', { method: 'DELETE' });
        state.user = null;
        state.accounts = [];
        state.categories = [];
        state.lookupsAt = 0;
        showAuthView();
      };
    }
  }

  function openCategoryModal(cat = null, defaultType = 'expense') {
    let color = cat?.color || '#6366F1';
    let selIcon = cat?.icon || 'tag';
    const icons = state.meta?.category_icons || ['tag', 'utensils', 'wallet', 'briefcase'];
    openModal({
      title: cat ? 'Edit Category' : 'New Category',
      bodyHtml: `<div id="cm-err" class="banner-error hidden"></div>
        <div class="grid-2">
          <div class="field"><label>Name *</label><input id="cm-name" value="${escapeHtml(cat?.name || '')}" placeholder="e.g. Pets, Freelance" /></div>
          <div class="field"><label>Type</label><select id="cm-type" ${cat ? 'disabled' : ''}><option value="expense" ${(cat?.cat_type || defaultType) === 'expense' ? 'selected' : ''}>Expense</option><option value="income" ${(cat?.cat_type || defaultType) === 'income' ? 'selected' : ''}>Income</option></select></div>
        </div>
        <div class="field"><label>Icon</label>
          <div class="chip-row" id="cm-icons">${icons.map((ic) => `<button type="button" class="btn btn-icon cat-icon-btn ${ic === selIcon ? 'is-active' : ''}" data-ic="${ic}" title="${escapeHtml(ic)}">${icon(ic, 16)}</button>`).join('')}</div>
        </div>
        <div class="field"><label>Color</label>${colorSwatchHtml(color, 'cm')}</div>`,
      footHtml: `<button class="btn btn-secondary" id="cm-cancel">Cancel</button><button class="btn btn-primary" id="cm-save">${cat ? 'Update' : 'Create'}</button>`,
      onOpen: () => {
        document.getElementById('cm-cancel').onclick = closeModal;
        document.querySelectorAll('#cm-icons [data-ic]').forEach((b) => {
          b.onclick = () => {
            selIcon = b.dataset.ic;
            document.querySelectorAll('#cm-icons [data-ic]').forEach((x) => x.classList.toggle('is-active', x === b));
          };
        });
        document.querySelectorAll('#cm-sw .swatch').forEach((s) => {
          s.onclick = () => {
            color = s.dataset.col;
            document.querySelectorAll('#cm-sw .swatch').forEach((x) => x.classList.toggle('selected', x === s));
          };
        });
        document.getElementById('cm-save').onclick = async () => {
          const body = {
            name: document.getElementById('cm-name').value.trim(),
            cat_type: cat ? cat.cat_type : document.getElementById('cm-type').value,
            icon: selIcon, color,
          };
          try {
            if (cat) await api(`/api/categories/${cat.id}`, { method: 'PUT', body });
            else await api('/api/categories', { method: 'POST', body });
            closeModal();
            showToast(cat ? 'Category updated!' : 'Category created!', 'success');
            renderCurrentPage();
          } catch (ex) {
            const er = document.getElementById('cm-err'); er.textContent = ex.message; er.classList.remove('hidden');
          }
        };
      },
    });
  }

  // Boot FinVault!
  runSplash();
})();
