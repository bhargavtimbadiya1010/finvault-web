/* Interactive zero-CDN SVG charting suite matching desktop FinVault */
(() => {
  let _ttEl = null;

  function _getTooltip() {
    if (!_ttEl) _ttEl = document.getElementById('chart-tooltip');
    return _ttEl;
  }

  function showChartTooltip(evt, head, rows) {
    const tt = _getTooltip();
    if (!tt) return;
    const esc = window.FV_ESC || ((s) => String(s));
    let html = `<div class="tt-head">${esc(head)}</div>`;
    for (const r of rows) {
      html += `<div class="tt-row">
        <span class="tt-lbl">${r.color ? `<span class="tt-dot" style="background:${esc(r.color)}"></span>` : ''}${esc(r.label)}</span>
        <span class="tt-val tabular" style="color:${r.valColor || 'var(--text)'}">${esc(r.value)}</span>
      </div>`;
    }
    tt.innerHTML = html;
    tt.classList.remove('hidden');
    const pad = 14;
    const tw = tt.offsetWidth || 170;
    const th = tt.offsetHeight || 70;
    let x = (evt.clientX ?? window.innerWidth / 2) + pad;
    let y = (evt.clientY ?? window.innerHeight / 2) - th / 2;
    if (x + tw + 10 > window.innerWidth) x = (evt.clientX ?? window.innerWidth / 2) - tw - pad;
    if (y < 8) y = 8;
    if (y + th + 8 > window.innerHeight) y = window.innerHeight - th - 8;
    tt.style.left = `${x}px`;
    tt.style.top = `${y}px`;
  }

  function hideChartTooltip() {
    const tt = _getTooltip();
    if (tt) tt.classList.add('hidden');
  }

  function _css(name, fallback) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  }

  function _smoothPath(pts) {
    if (!pts.length) return '';
    if (pts.length === 1) return `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
    let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i];
      const p1 = pts[i + 1];
      const cx = ((p0.x + p1.x) / 2).toFixed(1);
      d += ` C ${cx} ${p0.y.toFixed(1)}, ${cx} ${p1.y.toFixed(1)}, ${p1.x.toFixed(1)} ${p1.y.toFixed(1)}`;
    }
    return d;
  }

  function _niceMax(val) {
    if (val <= 0) return 10000;
    const exp = Math.pow(10, Math.floor(Math.log10(val)));
    const f = val / exp;
    const nice = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10;
    return nice * exp;
  }

  function sparklineSVG(values, color = '#6366F1', width = 92, height = 34) {
    const arr = (values || []).map((v) => Number(v || 0));
    if (arr.length < 2) return '';
    const min = Math.min(...arr);
    const max = Math.max(...arr);
    const span = max - min || 1;
    const pad = 3;
    const pts = arr.map((v, i) => ({
      x: pad + (i / (arr.length - 1)) * (width - pad * 2),
      y: height - pad - ((v - min) / span) * (height - pad * 2),
    }));
    const lineD = _smoothPath(pts);
    const areaD = `${lineD} L ${pts[pts.length - 1].x.toFixed(1)} ${height} L ${pts[0].x.toFixed(1)} ${height} Z`;
    const last = pts[pts.length - 1];
    const gid = `sp_${Math.random().toString(36).slice(2, 8)}`;
    return `<svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" aria-hidden="true">
      <defs>
        <linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${color}" stop-opacity="0.34"/>
          <stop offset="100%" stop-color="${color}" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <path d="${areaD}" fill="url(#${gid})"/>
      <path d="${lineD}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round"/>
      <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="2.6" fill="${color}"/>
    </svg>`;
  }

  function radialGaugeSVG(pct, color = '#10B981', size = 112, stroke = 10, centerText = '', subText = '') {
    const p = Math.max(0, Math.min(100, Number(pct || 0)));
    const r = (size - stroke - 4) / 2;
    const c = size / 2;
    const circ = 2 * Math.PI * r;
    const dash = (p / 100) * circ;
    const esc = window.FV_ESC || ((s) => String(s));
    const track = _css('--surface-hover', '#1B263B');
    const txt = _css('--text', '#F1F5F9');
    const sub = _css('--text-secondary', '#94A3B8');
    const fs = size >= 110 ? 22 : size >= 90 ? 17 : 14;
    const sfs = size >= 110 ? 9.5 : 8.5;
    return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}">
      <circle cx="${c}" cy="${c}" r="${r}" fill="none" stroke="${track}" stroke-width="${stroke}"/>
      <circle cx="${c}" cy="${c}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}"
        stroke-linecap="round" stroke-dasharray="${dash.toFixed(2)} ${circ.toFixed(2)}"
        transform="rotate(-90 ${c} ${c})"/>
      <text x="${c}" y="${subText ? c - 2 : c + fs * 0.34}" text-anchor="middle" fill="${txt}"
        font-size="${fs}" font-weight="800" font-family="inherit">${esc(centerText || `${Math.round(p)}%`)}</text>
      ${subText ? `<text x="${c}" y="${c + fs * 0.62}" text-anchor="middle" fill="${sub}"
        font-size="${sfs}" font-weight="700" font-family="inherit">${esc(subText)}</text>` : ''}
    </svg>`;
  }

  function _emptyChartMsg(container, msg) {
    const esc = window.FV_ESC || ((s) => String(s));
    container.innerHTML = `<div style="height:210px;display:flex;align-items:center;justify-content:center;color:var(--text-muted);font-size:13px">${esc(msg)}</div>`;
  }

  function renderCashFlowAreaChart(container, data) {
    if (!container) return;
    if (!data || !data.length || data.every((d) => !d.income_paise && !d.expense_paise)) {
      _emptyChartMsg(container, 'No income or expense activity in this period.');
      return;
    }
    const fmtCompact = window.FV_INR_COMPACT;
    const fmtFull = window.FV_INR;
    const W = Math.max(260, container.clientWidth || 340);
    const isNarrow = W < 420;
    const H = isNarrow ? 206 : 236;
    const padL = isNarrow ? 44 : 54, padR = isNarrow ? 10 : 16, padT = 26, padB = 28;
    const fs = isNarrow ? 9.8 : 10.5;
    const cw = W - padL - padR;
    const ch = H - padT - padB;
    const rawMax = Math.max(...data.flatMap((d) => [d.income_paise, d.expense_paise]), 10000);
    const maxY = _niceMax(rawMax * 1.12);
    const gridCol = _css('--grid', '#1E293B');
    const txtMuted = _css('--text-muted', '#64748B');
    const incCol = _css('--success', '#10B981');
    const expCol = _css('--danger', '#F43F5E');

    const xOf = (i) => (data.length === 1 ? padL + cw / 2 : padL + (i / (data.length - 1)) * cw);
    const yOf = (v) => padT + ch - (Math.max(0, v) / maxY) * ch;

    const incPts = data.map((d, i) => ({ x: xOf(i), y: yOf(d.income_paise) }));
    const expPts = data.map((d, i) => ({ x: xOf(i), y: yOf(d.expense_paise) }));
    const incLine = _smoothPath(incPts);
    const expLine = _smoothPath(expPts);
    const incArea = `${incLine} L ${incPts[incPts.length - 1].x.toFixed(1)} ${padT + ch} L ${incPts[0].x.toFixed(1)} ${padT + ch} Z`;
    const expArea = `${expLine} L ${expPts[expPts.length - 1].x.toFixed(1)} ${padT + ch} L ${expPts[0].x.toFixed(1)} ${padT + ch} Z`;

    let grid = '';
    for (let k = 0; k <= 4; k++) {
      const val = (maxY * k) / 4;
      const y = yOf(val).toFixed(1);
      grid += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${gridCol}" stroke-dasharray="${k === 0 ? '' : '3 4'}"/>
        <text x="${padL - 6}" y="${Number(y) + 3.5}" text-anchor="end" fill="${txtMuted}" font-size="${fs}">${fmtCompact(Math.round(val))}</text>`;
    }
    const labels = data.map((d, i) => {
      if ((data.length > 8 || (isNarrow && data.length > 6)) && i % 2 === 1 && i !== data.length - 1) return '';
      return `<text x="${xOf(i).toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="${txtMuted}" font-size="${fs}">${d.label}</text>`;
    }).join('');
    const gidI = `cfi_${Math.random().toString(36).slice(2, 7)}`;
    const gidE = `cfe_${Math.random().toString(36).slice(2, 7)}`;
    const colW = cw / Math.max(1, data.length);
    const zones = data.map((d, i) => {
      const zx = i === 0 ? padL : xOf(i) - colW / 2;
      const zw = i === 0 || i === data.length - 1 ? colW / 2 + 12 : colW;
      return `<rect class="cf-zone" data-idx="${i}" x="${zx.toFixed(1)}" y="${padT}" width="${zw.toFixed(1)}" height="${ch}" fill="transparent" style="cursor:crosshair"/>`;
    }).join('');

    const legX = isNarrow ? padL : W - 150;
    container.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:${H}px;display:block">
      <defs>
        <linearGradient id="${gidI}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${incCol}" stop-opacity="0.28"/><stop offset="100%" stop-color="${incCol}" stop-opacity="0"/></linearGradient>
        <linearGradient id="${gidE}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${expCol}" stop-opacity="0.22"/><stop offset="100%" stop-color="${expCol}" stop-opacity="0"/></linearGradient>
      </defs>
      <g font-size="${isNarrow ? 10.5 : 11}" font-weight="600" fill="var(--text-secondary)">
        <rect x="${legX}" y="5" width="10" height="4" rx="2" fill="${incCol}"/><text x="${legX + 14}" y="11">Income</text>
        <rect x="${legX + 66}" y="5" width="10" height="4" rx="2" fill="${expCol}"/><text x="${legX + 80}" y="11">Expense</text>
      </g>
      ${grid}
      <path d="${incArea}" fill="url(#${gidI})"/>
      <path d="${expArea}" fill="url(#${gidE})"/>
      <path d="${incLine}" fill="none" stroke="${incCol}" stroke-width="2.6" stroke-linecap="round"/>
      <path d="${expLine}" fill="none" stroke="${expCol}" stroke-width="2.4" stroke-linecap="round"/>
      <line class="cf-cross" x1="0" y1="${padT}" x2="0" y2="${padT + ch}" stroke="${txtMuted}" stroke-dasharray="3 3" opacity="0"/>
      <circle class="cf-dot-i" r="4.5" fill="${incCol}" stroke="var(--surface)" stroke-width="2" opacity="0"/>
      <circle class="cf-dot-e" r="4.5" fill="${expCol}" stroke="var(--surface)" stroke-width="2" opacity="0"/>
      ${labels}${zones}
    </svg>`;

    const cross = container.querySelector('.cf-cross');
    const di = container.querySelector('.cf-dot-i');
    const de = container.querySelector('.cf-dot-e');
    container.querySelectorAll('.cf-zone').forEach((z) => {
      const idx = Number(z.dataset.idx);
      const show = (e) => {
        const d = data[idx];
        cross.setAttribute('x1', incPts[idx].x); cross.setAttribute('x2', incPts[idx].x); cross.setAttribute('opacity', '0.7');
        di.setAttribute('cx', incPts[idx].x); di.setAttribute('cy', incPts[idx].y); di.setAttribute('opacity', '1');
        de.setAttribute('cx', expPts[idx].x); de.setAttribute('cy', expPts[idx].y); de.setAttribute('opacity', '1');
        showChartTooltip(e, d.full_label || d.label, [
          { label: 'Income', value: fmtFull(d.income_paise, true), color: incCol, valColor: incCol },
          { label: 'Expense', value: fmtFull(d.expense_paise, true), color: expCol, valColor: expCol },
          { label: 'Net', value: fmtFull(d.net_paise, true, true), color: 'var(--primary)' },
        ]);
      };
      z.addEventListener('mousemove', show);
      z.addEventListener('click', show);
      z.addEventListener('mouseleave', () => {
        cross.setAttribute('opacity', '0'); di.setAttribute('opacity', '0'); de.setAttribute('opacity', '0');
        hideChartTooltip();
      });
    });
  }

  function renderGroupedCashFlowChart(container, data) {
    if (!container) return;
    if (!data || !data.length || data.every((d) => !d.income_paise && !d.expense_paise)) {
      _emptyChartMsg(container, 'No cash flow data in this range.');
      return;
    }
    const fmtCompact = window.FV_INR_COMPACT;
    const fmtFull = window.FV_INR;
    const W = Math.max(260, container.clientWidth || 340);
    const isNarrow = W < 420;
    const H = isNarrow ? 216 : 260;
    const padL = isNarrow ? 44 : 56, padR = isNarrow ? 10 : 16, padT = 28, padB = 28;
    const fs = isNarrow ? 9.5 : 10.5;
    const cw = W - padL - padR;
    const ch = H - padT - padB;
    const vals = data.flatMap((d) => [d.income_paise, d.expense_paise, d.net_paise]);
    const minVal = Math.min(0, ...vals);
    const maxVal = _niceMax(Math.max(...vals, 10000) * 1.12);
    const span = Math.max(1, maxVal - minVal);
    const yOf = (v) => padT + ch - ((v - minVal) / span) * ch;
    const zeroY = yOf(0);
    const gridCol = _css('--grid', '#1E293B');
    const txtMuted = _css('--text-muted', '#64748B');
    const incCol = _css('--success', '#10B981');
    const expCol = _css('--danger', '#F43F5E');
    const netCol = _css('--primary', '#6366F1');

    let grid = '';
    for (let k = 0; k <= 4; k++) {
      const val = minVal + (span * k) / 4;
      const y = yOf(val).toFixed(1);
      grid += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${gridCol}" stroke-dasharray="3 4"/>
        <text x="${padL - 6}" y="${Number(y) + 3.5}" text-anchor="end" fill="${txtMuted}" font-size="${fs}">${fmtCompact(Math.round(val))}</text>`;
    }
    const grpW = cw / data.length;
    const bw = Math.min(18, Math.max(4, grpW * 0.30));
    const netPts = [];
    let bars = '';
    let zones = '';
    data.forEach((d, i) => {
      const cx = padL + grpW * (i + 0.5);
      const iy = yOf(d.income_paise);
      const ey = yOf(d.expense_paise);
      bars += `<rect x="${(cx - bw - 1.5).toFixed(1)}" y="${iy.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, zeroY - iy).toFixed(1)}" rx="3" fill="${incCol}" opacity="0.9"/>`;
      bars += `<rect x="${(cx + 1.5).toFixed(1)}" y="${ey.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, zeroY - ey).toFixed(1)}" rx="3" fill="${expCol}" opacity="0.88"/>`;
      netPts.push({ x: cx, y: yOf(d.net_paise) });
      const skip = isNarrow ? (data.length > 6 && i % (data.length > 9 ? 3 : 2) !== 0 && i !== data.length - 1) : (data.length > 9 && i % 2 === 1 && i !== data.length - 1);
      if (!skip) {
        bars += `<text x="${cx.toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="${txtMuted}" font-size="${fs}">${d.label}</text>`;
      }
      zones += `<rect class="gc-zone" data-idx="${i}" x="${(padL + grpW * i).toFixed(1)}" y="${padT}" width="${grpW.toFixed(1)}" height="${ch}" fill="transparent" style="cursor:pointer"/>`;
    });
    const netLine = _smoothPath(netPts);
    const dots = netPts.map((p) => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.2" fill="${netCol}" stroke="var(--surface)" stroke-width="1.5"/>`).join('');

    const glX = isNarrow ? padL : W - 216;
    container.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:${H}px;display:block">
      <g font-size="${isNarrow ? 10 : 11}" font-weight="600" fill="var(--text-secondary)">
        <rect x="${glX}" y="4" width="10" height="8" rx="2" fill="${incCol}"/><text x="${glX + 14}" y="12">Income</text>
        <rect x="${glX + 66}" y="4" width="10" height="8" rx="2" fill="${expCol}"/><text x="${glX + 80}" y="12">Expense</text>
        <line x1="${glX + 136}" y1="8" x2="${glX + 149}" y2="8" stroke="${netCol}" stroke-width="2.5"/><text x="${glX + 153}" y="12">Net</text>
      </g>
      ${grid}
      <line x1="${padL}" y1="${zeroY.toFixed(1)}" x2="${W - padR}" y2="${zeroY.toFixed(1)}" stroke="${txtMuted}" opacity="0.45"/>
      ${bars}
      <path d="${netLine}" fill="none" stroke="${netCol}" stroke-width="2.3" stroke-linecap="round"/>
      ${dots}${zones}
    </svg>`;

    container.querySelectorAll('.gc-zone').forEach((z) => {
      const idx = Number(z.dataset.idx);
      const d = data[idx];
      const show = (e) => showChartTooltip(e, d.full_label || d.label, [
        { label: 'Income', value: fmtFull(d.income_paise, true), color: incCol, valColor: incCol },
        { label: 'Expense', value: fmtFull(d.expense_paise, true), color: expCol, valColor: expCol },
        { label: 'Net Savings', value: fmtFull(d.net_paise, true, true), color: netCol },
        { label: 'Savings Rate', value: `${Number(d.savings_rate_pct || 0).toFixed(1)}%` },
      ]);
      z.addEventListener('mousemove', show);
      z.addEventListener('click', show);
      z.addEventListener('mouseleave', hideChartTooltip);
    });
  }

  function renderNetWorthChart(container, data) {
    if (!container) return;
    if (!data || !data.length) {
      _emptyChartMsg(container, 'Add transactions to plot your net worth curve.');
      return;
    }
    const fmtCompact = window.FV_INR_COMPACT;
    const fmtFull = window.FV_INR;
    const W = Math.max(260, container.clientWidth || 340);
    const isNarrow = W < 420;
    const H = isNarrow ? 210 : 260;
    const padL = isNarrow ? 44 : 56, padR = isNarrow ? 10 : 16, padT = 22, padB = 28;
    const fs = isNarrow ? 9.5 : 10.5;
    const cw = W - padL - padR;
    const ch = H - padT - padB;
    const vals = data.map((d) => Number(d.net_worth_paise || 0));
    let minY = Math.min(...vals);
    let maxY = Math.max(...vals);
    const pad = Math.max(5000, (maxY - minY) * 0.14);
    minY -= pad;
    maxY += pad;
    const span = Math.max(1, maxY - minY);
    const xOf = (i) => (data.length === 1 ? padL + cw / 2 : padL + (i / (data.length - 1)) * cw);
    const yOf = (v) => padT + ch - ((v - minY) / span) * ch;
    const pts = data.map((d, i) => ({ x: xOf(i), y: yOf(d.net_worth_paise) }));
    const lineD = _smoothPath(pts);
    const areaD = `${lineD} L ${pts[pts.length - 1].x.toFixed(1)} ${padT + ch} L ${pts[0].x.toFixed(1)} ${padT + ch} Z`;
    const gridCol = _css('--grid', '#1E293B');
    const txtMuted = _css('--text-muted', '#64748B');
    const col = _css('--info', '#06B6D4');
    const gid = `nw_${Math.random().toString(36).slice(2, 7)}`;

    let grid = '';
    for (let k = 0; k <= 4; k++) {
      const val = minY + (span * k) / 4;
      const y = yOf(val).toFixed(1);
      grid += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${gridCol}" stroke-dasharray="3 4"/>
        <text x="${padL - 6}" y="${Number(y) + 3.5}" text-anchor="end" fill="${txtMuted}" font-size="${fs}">${fmtCompact(Math.round(val))}</text>`;
    }
    const labels = data.map((d, i) => {
      const skip = isNarrow ? (data.length > 6 && i % (data.length > 9 ? 3 : 2) !== 0 && i !== data.length - 1) : (data.length > 8 && i % 2 === 1 && i !== data.length - 1);
      if (skip) return '';
      return `<text x="${xOf(i).toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="${txtMuted}" font-size="${fs}">${d.label}</text>`;
    }).join('');
    const colW = cw / Math.max(1, data.length);
    const zones = data.map((d, i) => `<rect class="nw-zone" data-idx="${i}" x="${(xOf(i) - colW / 2).toFixed(1)}" y="${padT}" width="${colW.toFixed(1)}" height="${ch}" fill="transparent" style="cursor:crosshair"/>`).join('');

    container.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:${H}px;display:block">
      <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${col}" stop-opacity="0.32"/><stop offset="100%" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>
      ${grid}
      <path d="${areaD}" fill="url(#${gid})"/>
      <path d="${lineD}" fill="none" stroke="${col}" stroke-width="2.6" stroke-linecap="round"/>
      <circle class="nw-dot" r="5" fill="${col}" stroke="var(--surface)" stroke-width="2" opacity="0"/>
      ${labels}${zones}
    </svg>`;
    const dot = container.querySelector('.nw-dot');
    container.querySelectorAll('.nw-zone').forEach((z) => {
      const idx = Number(z.dataset.idx);
      const d = data[idx];
      const show = (e) => {
        dot.setAttribute('cx', pts[idx].x); dot.setAttribute('cy', pts[idx].y); dot.setAttribute('opacity', '1');
        showChartTooltip(e, d.full_label || d.label, [
          { label: 'Net Worth', value: fmtFull(d.net_worth_paise, true), color: col },
          { label: 'Month Net', value: fmtFull(d.net_paise, true, true) },
        ]);
      };
      z.addEventListener('mousemove', show);
      z.addEventListener('click', show);
      z.addEventListener('mouseleave', () => { dot.setAttribute('opacity', '0'); hideChartTooltip(); });
    });
  }

  function renderDonutChart(container, items, centerLabel = 'TOTAL', onSliceClick = null) {
    if (!container) return;
    const fmtCompact = window.FV_INR_COMPACT;
    const fmtFull = window.FV_INR;
    const esc = window.FV_ESC || ((s) => String(s));
    const list = (items || []).filter((x) => Number(x.amount_paise) > 0);
    if (!list.length) {
      container.innerHTML = `<div style="padding:38px 12px;text-align:center;color:var(--text-muted);font-size:13px">No data in this period.</div>`;
      return;
    }
    let display = list.slice(0, 6);
    if (list.length > 6) {
      const rest = list.slice(6);
      display.push({
        category_id: null,
        name: 'Others',
        color: '#64748B',
        amount_paise: rest.reduce((s, r) => s + Number(r.amount_paise), 0),
        pct: rest.reduce((s, r) => s + Number(r.pct || 0), 0),
      });
    }
    const total = display.reduce((s, x) => s + Number(x.amount_paise), 0) || 1;
    const size = 176, cx = size / 2, cy = size / 2, r = 64, sw = 22;
    const circ = 2 * Math.PI * r;
    let offset = 0;
    const segs = display.map((item, i) => {
      const frac = Number(item.amount_paise) / total;
      const len = Math.max(0, frac * circ - 1.5);
      const seg = `<circle class="donut-seg" data-idx="${i}" cx="${cx}" cy="${cy}" r="${r}"
        fill="none" stroke="${esc(item.color)}" stroke-width="${sw}"
        stroke-dasharray="${len.toFixed(2)} ${circ.toFixed(2)}"
        stroke-dashoffset="${(-offset).toFixed(2)}"
        transform="rotate(-90 ${cx} ${cy})"
        style="cursor:${onSliceClick && item.category_id ? 'pointer' : 'default'};transition:stroke-width .15s"/>`;
      offset += frac * circ;
      return seg;
    }).join('');

    const legend = display.map((item, i) => `
      <div class="legend-row" data-idx="${i}" title="${esc(item.name)}: ${fmtFull(item.amount_paise, true)}">
        <span class="legend-dot" style="background:${esc(item.color)}"></span>
        <span class="legend-name">${esc(item.name)}</span>
        <span class="legend-pct tabular">${Number(item.pct || 0).toFixed(1)}%</span>
      </div>`).join('');

    container.innerHTML = `<div class="donut-layout">
      <div class="donut-svg-wrap">
        <svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}">
          ${segs}
          <text class="dn-val" x="${cx}" y="${cy + 3}" text-anchor="middle" fill="var(--text)" font-size="16" font-weight="800" font-family="inherit">${fmtCompact(total)}</text>
          <text class="dn-lbl" x="${cx}" y="${cy + 18}" text-anchor="middle" fill="var(--text-muted)" font-size="9.5" font-weight="700" font-family="inherit">${esc(centerLabel)}</text>
        </svg>
      </div>
      <div class="donut-legend">${legend}</div>
    </div>`;

    const dnVal = container.querySelector('.dn-val');
    const dnLbl = container.querySelector('.dn-lbl');
    const activate = (idx, e) => {
      const it = display[idx];
      dnVal.textContent = fmtCompact(it.amount_paise);
      dnLbl.textContent = it.name.length > 13 ? it.name.slice(0, 12) + '…' : it.name.toUpperCase();
      container.querySelectorAll('.donut-seg').forEach((s) => s.setAttribute('stroke-width', Number(s.dataset.idx) === idx ? String(sw + 4) : String(sw)));
      if (e) {
        showChartTooltip(e, it.name, [
          { label: 'Amount', value: fmtFull(it.amount_paise, true), color: it.color },
          { label: 'Share', value: `${Number(it.pct || 0).toFixed(1)}%` },
        ]);
      }
    };
    const reset = () => {
      dnVal.textContent = fmtCompact(total);
      dnLbl.textContent = centerLabel;
      container.querySelectorAll('.donut-seg').forEach((s) => s.setAttribute('stroke-width', String(sw)));
      hideChartTooltip();
    };
    container.querySelectorAll('.donut-seg, .legend-row').forEach((el) => {
      const idx = Number(el.dataset.idx);
      const it = display[idx];
      el.addEventListener('mousemove', (e) => activate(idx, e));
      el.addEventListener('mouseleave', reset);
      el.addEventListener('click', () => {
        if (onSliceClick && it.category_id) onSliceClick(it.category_id, it.name);
      });
    });
  }

  function renderCalendarHeatmap(container, hm, onDayClick = null) {
    if (!container || !hm || !hm.days) return;
    const fmtFull = window.FV_INR;
    const today = new Date();
    const todayIso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
    const heads = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
      .map((d, i) => `<div class="hm-head ${i === 6 ? 'is-sun' : ''}">${d}</div>`).join('');
    let cells = '';
    for (let i = 0; i < (hm.first_weekday || 0); i++) cells += '<div></div>';
    const maxA = Number(hm.max_day_paise || 0);
    hm.days.forEach((d, idx) => {
      const amt = Number(d.amount_paise || 0);
      let lvl = 0;
      if (amt > 0 && maxA > 0) {
        const r = amt / maxA;
        lvl = r >= 0.75 ? 4 : r >= 0.45 ? 3 : r >= 0.2 ? 2 : 1;
      }
      const isToday = d.iso_date === todayIso;
      const txtCol = lvl >= 2 ? '#FFFFFF' : 'var(--text-secondary)';
      const dot = amt > 0 ? `<span class="hm-dot" style="background:${lvl >= 2 ? 'rgba(255,255,255,0.85)' : 'var(--primary-hover)'}"></span>` : '';
      cells += `<div class="hm-cell ${isToday ? 'is-today' : ''}" data-idx="${idx}" style="background:var(--heat-${lvl});color:${txtCol}" title="${d.iso_date}: ${fmtFull(amt, true)}"><span>${d.day}</span>${dot}</div>`;
    });
    const legend = `<div class="hm-legend">
      <span>Less</span>
      ${[0, 1, 2, 3, 4].map((l) => `<span class="sw" style="background:var(--heat-${l})"></span>`).join('')}
      <span>More</span>
      <span style="margin-left:auto" class="tabular">Peak: ${fmtFull(maxA)}</span>
    </div>`;
    container.innerHTML = `<div class="hm-grid">${heads}${cells}</div>${legend}`;
    container.querySelectorAll('.hm-cell').forEach((cell) => {
      const d = hm.days[Number(cell.dataset.idx)];
      const show = (e) => showChartTooltip(e, `${d.iso_date}${d.iso_date === todayIso ? ' (Today)' : ''}`, [
        { label: 'Spent', value: fmtFull(d.amount_paise, true), color: d.amount_paise > 0 ? 'var(--danger)' : 'var(--text-muted)' },
        { label: 'Transactions', value: String(d.tx_count || 0) },
        ...(onDayClick && d.tx_count > 0 ? [{ label: 'Tip', value: 'Click to view' }] : []),
      ]);
      cell.addEventListener('mousemove', show);
      cell.addEventListener('mouseleave', hideChartTooltip);
      cell.addEventListener('click', (e) => {
        if (onDayClick && d.tx_count > 0) {
          hideChartTooltip();
          onDayClick(d.iso_date);
        } else {
          show(e);
        }
      });
    });
  }

  function renderHorizontalBars(container, items) {
    if (!container) return;
    const fmtCompact = window.FV_INR_COMPACT;
    const fmtFull = window.FV_INR;
    const esc = window.FV_ESC || ((s) => String(s));
    if (!items || !items.length || items.every((x) => !x.value)) {
      container.innerHTML = `<div style="padding:26px 0;text-align:center;color:var(--text-muted);font-size:13px">No data yet.</div>`;
      return;
    }
    const maxV = Math.max(...items.map((x) => Number(x.value || 0)), 1);
    container.innerHTML = `<div class="hbar-list">${items.map((x) => `
      <div class="hbar-row" title="${esc(x.label)}: ${fmtFull(x.value, true)}">
        <span class="hbar-lbl">${esc(x.label)}</span>
        <div class="pbar-track" style="height:10px"><div class="pbar-fill" style="width:${Math.max(x.value > 0 ? 3 : 0, (x.value / maxV) * 100).toFixed(1)}%;background:${esc(x.color || 'var(--primary)')}"></div></div>
        <span class="hbar-val tabular">${fmtCompact(x.value)}</span>
      </div>`).join('')}</div>`;
  }

  window.FVCharts = {
    sparklineSVG,
    radialGaugeSVG,
    renderCashFlowAreaChart,
    renderGroupedCashFlowChart,
    renderNetWorthChart,
    renderDonutChart,
    renderCalendarHeatmap,
    renderHorizontalBars,
    hideChartTooltip,
  };
})();
