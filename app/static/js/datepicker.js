/* Custom Theme-Aware FinVault Calendar & Month Picker Popovers */
(() => {
  'use strict';

  const MONTHS = [
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December',
  ];
  const MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

  let _activePop = null;
  let _activeTrigger = null;

  function _pad(n) { return String(n).padStart(2, '0'); }

  function _todayISO() {
    const d = new Date();
    return `${d.getFullYear()}-${_pad(d.getMonth() + 1)}-${_pad(d.getDate())}`;
  }

  function _shiftDaysISO(baseIso, deltaDays) {
    const parts = (baseIso || _todayISO()).split('-').map(Number);
    const d = new Date(parts[0], (parts[1] || 1) - 1, (parts[2] || 1) + deltaDays);
    return `${d.getFullYear()}-${_pad(d.getMonth() + 1)}-${_pad(d.getDate())}`;
  }

  function _formatDisplay(iso) {
    if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return '';
    const [y, m, d] = iso.split('-').map(Number);
    return `${_pad(d)} ${MONTHS_SHORT[m - 1]} ${y}`;
  }

  function closePopovers() {
    if (_activePop) {
      _activePop.remove();
      _activePop = null;
    }
    if (_activeTrigger) {
      _activeTrigger.classList.remove('is-open');
      _activeTrigger = null;
    }
    const bd = document.getElementById('fv-pop-backdrop');
    if (bd) bd.remove();
  }

  function hasOpenPopover() {
    return Boolean(_activePop);
  }

  function _positionPop(pop, anchor) {
    if (window.innerWidth <= 560) {
      const bd = document.createElement('div');
      bd.id = 'fv-pop-backdrop';
      bd.className = 'fv-pop-backdrop';
      bd.addEventListener('click', closePopovers);
      document.body.appendChild(bd);
      pop.classList.add('is-sheet');
      return;
    }
    pop.classList.remove('is-sheet');
    const r = anchor.getBoundingClientRect();
    const pw = pop.offsetWidth || 292;
    const ph = pop.offsetHeight || 340;
    let left = r.left;
    let top = r.bottom + 7;
    if (left + pw > window.innerWidth - 12) left = window.innerWidth - pw - 12;
    if (left < 12) left = 12;
    if (top + ph > window.innerHeight - 12) {
      top = Math.max(12, r.top - ph - 7);
    }
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;
  }

  function _openDatePopover(anchor, input, optional) {
    const wasSame = _activeTrigger === anchor;
    closePopovers();
    if (wasSame) return;

    const todayIso = _todayISO();
    const curVal = /^\d{4}-\d{2}-\d{2}$/.test(input.value) ? input.value : '';
    const ref = curVal ? curVal.split('-').map(Number) : todayIso.split('-').map(Number);
    let viewY = ref[0];
    let viewM = ref[1] - 1;

    const pop = document.createElement('div');
    pop.className = 'fv-cal-pop';
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Choose date');
    pop.addEventListener('click', (e) => e.stopPropagation());
    document.body.appendChild(pop);
    _activePop = pop;
    _activeTrigger = anchor;
    anchor.classList.add('is-open');

    const pick = (iso) => {
      input.value = iso;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      _syncLabel(anchor, input);
      closePopovers();
    };

    const render = () => {
      const firstDow = (new Date(viewY, viewM, 1).getDay() + 6) % 7; // Mon=0..Sun=6
      const daysInCur = new Date(viewY, viewM + 1, 0).getDate();
      const daysInPrev = new Date(viewY, viewM, 0).getDate();
      const curYear = Number(todayIso.slice(0, 4));
      const years = [];
      for (let y = Math.min(viewY, curYear - 10); y <= Math.max(viewY, curYear + 15); y++) years.push(y);

      const cells = [];
      for (let i = firstDow - 1; i >= 0; i--) {
        const d = daysInPrev - i;
        const pm = viewM === 0 ? 11 : viewM - 1;
        const py = viewM === 0 ? viewY - 1 : viewY;
        const iso = `${py}-${_pad(pm + 1)}-${_pad(d)}`;
        cells.push(`<button type="button" class="fv-cal-day is-out" data-iso="${iso}">${d}</button>`);
      }
      for (let d = 1; d <= daysInCur; d++) {
        const iso = `${viewY}-${_pad(viewM + 1)}-${_pad(d)}`;
        const dow = (firstDow + d - 1) % 7;
        const cls = [
          'fv-cal-day',
          iso === todayIso ? 'is-today' : '',
          iso === input.value ? 'is-sel' : '',
          dow === 6 ? 'is-sun' : '',
        ].filter(Boolean).join(' ');
        cells.push(`<button type="button" class="${cls}" data-iso="${iso}">${d}</button>`);
      }
      const rem = (7 - (cells.length % 7)) % 7;
      for (let d = 1; d <= rem; d++) {
        const nm = viewM === 11 ? 0 : viewM + 1;
        const ny = viewM === 11 ? viewY + 1 : viewY;
        const iso = `${ny}-${_pad(nm + 1)}-${_pad(d)}`;
        cells.push(`<button type="button" class="fv-cal-day is-out" data-iso="${iso}">${d}</button>`);
      }

      pop.innerHTML = `
        <div class="fv-cal-head">
          <button type="button" class="fv-cal-nav" data-nav="-1" aria-label="Previous month">${icon('chevron_left', 15)}</button>
          <div class="fv-cal-selects">
            <select class="fv-cal-sel" data-sel="m" aria-label="Month">
              ${MONTHS.map((mn, i) => `<option value="${i}" ${i === viewM ? 'selected' : ''}>${mn}</option>`).join('')}
            </select>
            <select class="fv-cal-sel fv-cal-yr" data-sel="y" aria-label="Year">
              ${years.map((y) => `<option value="${y}" ${y === viewY ? 'selected' : ''}>${y}</option>`).join('')}
            </select>
          </div>
          <button type="button" class="fv-cal-nav" data-nav="1" aria-label="Next month">${icon('chevron_right', 15)}</button>
        </div>
        <div class="fv-cal-dow">
          ${WEEKDAYS.map((w, i) => `<span class="${i === 6 ? 'is-sun' : ''}">${w}</span>`).join('')}
        </div>
        <div class="fv-cal-grid">${cells.join('')}</div>
        <div class="fv-cal-foot">
          <button type="button" class="fv-cal-chip" data-q="${_shiftDaysISO(todayIso, -1)}">Yesterday</button>
          <button type="button" class="fv-cal-chip is-accent" data-q="${todayIso}">Today</button>
          ${optional ? `<button type="button" class="fv-cal-chip is-clear" data-q="">Clear</button>` : `<button type="button" class="fv-cal-chip" data-q="${_shiftDaysISO(todayIso, 1)}">Tomorrow</button>`}
        </div>
      `;

      pop.querySelectorAll('[data-nav]').forEach((btn) => {
        btn.onclick = () => {
          viewM += Number(btn.dataset.nav);
          if (viewM < 0) { viewM = 11; viewY -= 1; }
          if (viewM > 11) { viewM = 0; viewY += 1; }
          render();
        };
      });
      pop.querySelector('[data-sel="m"]').onchange = (e) => { viewM = Number(e.target.value); render(); };
      pop.querySelector('[data-sel="y"]').onchange = (e) => { viewY = Number(e.target.value); render(); };
      pop.querySelectorAll('[data-iso]').forEach((b) => { b.onclick = () => pick(b.dataset.iso); });
      pop.querySelectorAll('[data-q]').forEach((b) => { b.onclick = () => pick(b.dataset.q); });
      _positionPop(pop, anchor);
    };

    render();
  }

  function _syncLabel(trigger, input) {
    const lbl = trigger.querySelector('.fv-dp-val');
    if (!lbl) return;
    if (input.value) {
      lbl.textContent = _formatDisplay(input.value);
      lbl.classList.remove('is-empty');
    } else {
      lbl.textContent = input.getAttribute('placeholder') || 'Select date';
      lbl.classList.add('is-empty');
    }
  }

  function enhanceDateInputs(root = document) {
    root.querySelectorAll('input[type="date"]').forEach((input) => {
      if (input.dataset.fvEnhanced === '1') return;
      input.dataset.fvEnhanced = '1';
      const optional = !input.required;
      const wrap = document.createElement('div');
      wrap.className = 'fv-dp-wrap';
      if (input.closest('.custom-dates')) wrap.classList.add('is-inline');

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'fv-dp-trigger';
      btn.innerHTML = `<span class="fv-dp-val tabular"></span><span class="fv-dp-ico">${icon('calendar_clock', 15)}</span>`;
      if (input.id) btn.dataset.for = input.id;

      input.parentNode.insertBefore(wrap, input);
      wrap.appendChild(input);
      wrap.appendChild(btn);
      input.classList.add('fv-dp-native');
      input.tabIndex = -1;
      input.setAttribute('aria-hidden', 'true');

      _syncLabel(btn, input);
      btn.onclick = (e) => {
        e.preventDefault();
        e.stopPropagation();
        _openDatePopover(btn, input, optional);
      };
      input.addEventListener('change', () => _syncLabel(btn, input));
    });
  }

  function openMonthPickerPopover(anchor, currentYM, onSelect) {
    const wasSame = _activeTrigger === anchor;
    closePopovers();
    if (wasSame) return;

    const todayYM = _todayISO().slice(0, 7);
    let viewY = Number((currentYM || todayYM).split('-')[0]);
    const selYM = currentYM || todayYM;

    const pop = document.createElement('div');
    pop.className = 'fv-cal-pop fv-mp-pop';
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Jump to month');
    pop.addEventListener('click', (e) => e.stopPropagation());
    document.body.appendChild(pop);
    _activePop = pop;
    _activeTrigger = anchor;
    anchor.classList.add('is-open');

    const render = () => {
      pop.innerHTML = `
        <div class="fv-cal-head">
          <button type="button" class="fv-cal-nav" data-yr="-1" aria-label="Previous year">${icon('chevron_left', 15)}</button>
          <div class="fv-mp-year tabular">${viewY}</div>
          <button type="button" class="fv-cal-nav" data-yr="1" aria-label="Next year">${icon('chevron_right', 15)}</button>
        </div>
        <div class="fv-mp-grid">
          ${MONTHS_SHORT.map((mn, i) => {
            const ym = `${viewY}-${_pad(i + 1)}`;
            const cls = [
              'fv-mp-cell',
              ym === selYM ? 'is-sel' : '',
              ym === todayYM ? 'is-today' : '',
            ].filter(Boolean).join(' ');
            return `<button type="button" class="${cls}" data-ym="${ym}">${mn}</button>`;
          }).join('')}
        </div>
        <div class="fv-cal-foot">
          <button type="button" class="fv-cal-chip is-accent" data-ym="${todayYM}">Jump to Current Month</button>
        </div>
      `;
      pop.querySelectorAll('[data-yr]').forEach((b) => {
        b.onclick = () => { viewY += Number(b.dataset.yr); render(); };
      });
      pop.querySelectorAll('[data-ym]').forEach((b) => {
        b.onclick = () => { closePopovers(); onSelect(b.dataset.ym); };
      });
      _positionPop(pop, anchor);
    };

    render();
  }

  document.addEventListener('click', () => closePopovers());
  window.addEventListener('resize', () => {
    if (_activePop && _activeTrigger) _positionPop(_activePop, _activeTrigger);
  });

  window.FVDatePicker = {
    enhanceDateInputs,
    openMonthPickerPopover,
    closePopovers,
    hasOpenPopover,
  };
})();
