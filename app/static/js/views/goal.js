/* Goal card (app/goal.py): you set a target and the month to reach it; each month the card says how much to top up for
   an 80% chance, from the pool backtest of today's members, and keeps score of what you gave the bot. */
(function () {
  const V = window.Views || (window.Views = {});
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const usd = (x) => (x == null ? '—' : (x < 0 ? '−$' : '$') + Math.round(Math.abs(x)).toLocaleString('en-US'));
  const kM = (x) => (x == null ? '—' : Math.abs(x) >= 1e6 ? '$' + (x / 1e6).toFixed(2).replace(/\.?0+$/, '') + 'M' : Math.abs(x) >= 1e4 ? '$' + Math.round(x / 1000) + 'k' : usd(x));
  const ym = (s) => (s ? `${MON[+s.slice(5, 7) - 1]} ${s.slice(0, 4)}` : '—');
  const pct = (x) => (x == null ? '—' : Math.round(x * 100) + '%');
  const sp = (x) => (x == null ? '—' : (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x * 100).toFixed(1) + '%');
  const yearsTo = (from, to) => { const n = (+to.slice(0, 4) - +from.slice(0, 4)) * 12 + (+to.slice(5, 7) - +from.slice(5, 7)); return n >= 12 ? `${(n / 12).toFixed(n % 12 ? 1 : 0)} years` : `${n} months`; };

  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const addM = (k, n) => { const t = +k.slice(0, 4) * 12 + (+k.slice(5, 7) - 1) + n; return `${Math.floor(t / 12)}-${String(t % 12 + 1).padStart(2, '0')}`; };
  const diffM = (a, b) => (+b.slice(0, 4) - +a.slice(0, 4)) * 12 + (+b.slice(5, 7) - +a.slice(5, 7));
  const PICKS = [250e3, 500e3, 1e6, 2e6, 5e6], YEARS = [3, 5, 7, 10];

  function form(g) {
    const t = g.set ? Math.round(g.target) : 1e6;
    const by = g.set ? g.by : g.default_by;
    const yrs = diffM(g.month, by) / 12;
    const exact = !Number.isInteger(yrs);
    const y0 = +g.month.slice(0, 4);
    return `<div class="gl-form2" data-by="${by}" data-exact="${exact ? 1 : 0}">
      <div><span class="gl-lab">Target</span>
        <div class="gl-in gl-big-in"><span class="muted">$</span><input id="gl-t" inputmode="numeric" autocomplete="off" value="${t.toLocaleString('en-US')}" aria-label="Target in dollars"></div>
        <div class="gl-chips" id="gl-tc">${PICKS.map((v) => `<button type="button" data-v="${v}">${kM(v)}</button>`).join('')}</div>
        <div class="muted tiny" id="gl-x"></div></div>
      <div><span class="gl-lab">In</span>
        <div class="gl-step"><button type="button" id="gl-ym" aria-label="One year less">−</button><span id="gl-y"></span><button type="button" id="gl-yp" aria-label="One year more">+</button></div>
        <div class="gl-chips" id="gl-yc">${YEARS.map((y) => `<button type="button" data-y="${y}">${y} yrs</button>`).join('')}</div>
        <div class="muted tiny">By <b style="color:var(--text)" id="gl-byt"></b> · <a href="#" id="gl-exl">pick an exact month</a></div>
        <div class="gl-exact" id="gl-ex" ${exact ? '' : 'hidden'}><select id="gl-mon" aria-label="Month">${MONTHS.map((m, i) => `<option value="${i + 1}">${m}</option>`).join('')}</select>
          <select id="gl-yr" aria-label="Year">${Array.from({ length: 51 }, (_, i) => `<option>${y0 + i}</option>`).join('')}</select></div></div></div>
      <div class="gl-pv"><div><div class="muted tiny">Preview before you save</div><div class="small" id="gl-pv"><span class="spin"></span></div><div class="muted tiny" id="gl-pvn"></div></div>
        <div class="row" style="gap:8px"><button type="button" class="btn p" id="gl-save">${g.set ? 'Save goal' : 'Set goal'}</button>${g.set ? '<button type="button" class="btn s" id="gl-cancel">Cancel</button>' : ''}</div></div>
      <div class="muted tiny" id="gl-err" style="color:var(--err-fg)"></div>`;
  }

  function bindForm(box, mode, g, me) {
    const root = box.querySelector('.gl-form2');
    if (!root) return;
    const $ = (s) => box.querySelector(s);
    let T = Math.round(g.set ? g.target : 1e6), BY = root.dataset.by, timer = null, seq = 0;
    const cur = g.month;
    const show = () => {
      $('#gl-t').value = T ? T.toLocaleString('en-US') : '';
      box.querySelectorAll('#gl-tc button').forEach((b) => b.classList.toggle('on', +b.dataset.v === T));
      const m = diffM(cur, BY), y = m / 12;
      $('#gl-y').textContent = Number.isInteger(y) ? `${y} year${y === 1 ? '' : 's'}` : `${Math.floor(y) ? Math.floor(y) + ' yr ' : ''}${m % 12} mo`;
      box.querySelectorAll('#gl-yc button').forEach((b) => b.classList.toggle('on', +b.dataset.y * 12 === m));
      $('#gl-byt').textContent = `${MONTHS[+BY.slice(5, 7) - 1]} ${BY.slice(0, 4)}`;
      $('#gl-mon').value = String(+BY.slice(5, 7)); $('#gl-yr').value = BY.slice(0, 4);
      const v = g.value || null;
      $('#gl-x').textContent = v && T ? `${T / v >= 10 ? Math.round(T / v) : (T / v).toFixed(1)}× today's pool (${kM(v)})` : '';
      clearTimeout(timer); timer = setTimeout(preview, 350);
    };
    const preview = async () => {
      const my = ++seq, pv = $('#gl-pv'), pn = $('#gl-pvn');
      if (!T || T < 1000) { pv.textContent = 'Enter a target of at least $1,000.'; pn.textContent = ''; return; }
      if (BY < cur) { pv.textContent = 'Pick a month from this month on.'; pn.textContent = ''; return; }
      pv.innerHTML = '<span class="spin"></span>';
      try {
        const r = await U.api('/api/goal/preview?mode=' + mode, { body: { target: T, by: BY } });
        if (my !== seq || !box.isConnected) return;
        if (r.pending) { pv.textContent = 'Working out the pool backtest of today\'s members…'; pn.textContent = ''; timer = setTimeout(preview, 5000); return; }
        if (r.error) { pv.textContent = r.error; pn.textContent = ''; return; }
        if (!g.value) { g.value = r.value; $('#gl-x').textContent = `${T / r.value >= 10 ? Math.round(T / r.value) : (T / r.value).toFixed(1)}× today's pool (${kM(r.value)})`; }
        pv.innerHTML = r.suggest ? `<b class="num gl-pva">≈ ${usd(r.suggest)}</b> a month for an 80% chance` : '<b class="gl-pva">No top-up needed</b> for an 80% chance';
        pn.textContent = r.suggest ? `You'd put in about ${kM(r.put_in)} over ${r.months_left} months · without top-ups the chance is ${pct(r.chance_none)}` : `Without top-ups the chance is already ${pct(r.chance_none)}`;
      } catch (e) { if (my === seq) { pv.textContent = e.message; pn.textContent = ''; } }
    };
    $('#gl-t').addEventListener('input', (e) => {
      const el = e.target, before = el.value.slice(0, el.selectionStart).replace(/[^0-9]/g, '').length;
      T = +el.value.replace(/[^0-9]/g, '') || 0;
      show();
      let n = 0, pos = 0; const s = el.value;                // keep the caret after the same digit once commas move
      while (pos < s.length && n < before) { if (/[0-9]/.test(s[pos])) n++; pos++; }
      el.setSelectionRange(pos, pos);
    });
    box.querySelectorAll('#gl-tc button').forEach((b) => b.addEventListener('click', () => { T = +b.dataset.v; show(); }));
    box.querySelectorAll('#gl-yc button').forEach((b) => b.addEventListener('click', () => { BY = addM(cur, +b.dataset.y * 12); show(); }));
    $('#gl-ym').addEventListener('click', () => { const m = diffM(cur, BY); BY = addM(cur, Math.max(12, (Math.ceil(m / 12) - 1) * 12)); show(); });
    $('#gl-yp').addEventListener('click', () => { const m = diffM(cur, BY); BY = addM(cur, Math.min(600, (Math.floor(m / 12) + 1) * 12)); show(); });
    $('#gl-exl').addEventListener('click', (e) => { e.preventDefault(); $('#gl-ex').hidden = !$('#gl-ex').hidden; });
    const pick = () => { BY = `${$('#gl-yr').value}-${String($('#gl-mon').value).padStart(2, '0')}`; show(); };
    $('#gl-mon').addEventListener('change', pick); $('#gl-yr').addEventListener('change', pick);
    const save = $('#gl-save');
    save.addEventListener('click', () => U.busy(save, async () => {
      const err = $('#gl-err');
      if (!T || T < 1000) { err.textContent = 'Enter a target of at least $1,000.'; return; }
      if (BY < cur) { err.textContent = 'Pick a month from this month on.'; return; }
      try { const ng = await U.api('/api/goal?mode=' + mode, { body: { target: T, by: BY } }); draw(box, mode, ng, me); }
      catch (e) { err.textContent = e.message; }
    }));
    const cancel = $('#gl-cancel');
    if (cancel) cancel.addEventListener('click', () => { $('#gl-formbox').hidden = true; });
    show();
  }

  function trackSvg(g, cw) {
    const t = g.track, W = Math.max(320, Math.min(1500, cw || 640)), H = 240, L = 56, R = 16, T = 14, B = 26;
    if (!t || !t.mid || !t.mid.length) return '';
    const start = g.start || g.month, last = t.months[t.months.length - 1];
    const n = Math.max(diffM(start, last), 1), day = new Date().getDate();
    const nowX = diffM(start, g.month) + Math.min((day - 1) / 30, 0.95);
    const px = t.months.map((m, i) => (i === 0 ? nowX : diffM(start, m)));
    const act = (g.log || []).filter((r) => !r.now && r.value != null).map((r) => ({ x: diffM(start, addM(r.month, 1)), v: r.value }))
      .filter((p) => p.x < nowX).sort((a, b) => a.x - b.x).concat([{ x: nowX, v: g.value }]);
    const top0 = Math.max(g.target * 1.3, t.mid[t.mid.length - 1] * 1.1, ...act.map((p) => p.v));
    const step = [1e3, 2e3, 5e3, 1e4, 2e4, 5e4, 1e5, 2.5e5, 5e5, 1e6, 2e6, 2.5e6, 5e6, 1e7, 2e7, 5e7].find((s) => top0 / s <= 6) || top0 / 5;
    const top = Math.ceil(top0 / step) * step;
    const X = (x) => L + (W - L - R) * x / n, Y = (v) => T + (H - T - B) * (1 - Math.min(Math.max(v, 0), top) / top);
    const ticks = []; for (let v = 0; v <= top + 1; v += step) ticks.push(v);
    const pl = (xs, ys) => ys.map((v, i) => `${X(xs[i]).toFixed(1)},${Y(v).toFixed(1)}`).join(' ');
    const band = pl(px, t.hi) + ' ' + pl(px.slice().reverse(), t.lo.slice().reverse());
    const y0 = +start.slice(0, 4), y1 = +last.slice(0, 4), span = y1 - y0, every = span <= 6 ? 1 : W < 520 ? 4 : 2;
    const yrs = []; for (let y = y0 + 1; y <= y1; y++) if ((y - y0) % every === 0) yrs.push(y);
    const lab = yrs.map((y) => ({ x: diffM(start, `${y}-01`), t: String(y) })).filter((o) => o.x > 4 && o.x <= n - 4);
    const endHi = t.hi[t.hi.length - 1];
    return `<svg class="gl-fan" viewBox="0 0 ${W} ${H}" role="img" aria-label="Plan path to ${ym(g.by)} topping up ${usd(g.this_month)} a month, and what you have">
      ${ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line2)"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end" class="xr-ax">${v ? kM(v) : '$0'}</text>`).join('')}
      <polygon points="${band}" fill="color-mix(in srgb,var(--info) 18%,transparent)"/>
      <line x1="${L}" x2="${W - R}" y1="${Y(g.target)}" y2="${Y(g.target)}" stroke="var(--up)" stroke-width="1.5" stroke-dasharray="2 3"/>
      <text x="${W - R - 4}" y="${Y(g.target) - 6}" text-anchor="end" class="xr-ax" style="fill:var(--up)">${kM(g.target)} target</text>
      <polyline points="${pl(px, t.none)}" fill="none" stroke="var(--dim)" stroke-width="1.5" stroke-dasharray="5 4"/>
      <polyline points="${pl(px, t.mid)}" fill="none" stroke="var(--info)" stroke-width="2"/>
      ${act.length > 1 ? `<polyline points="${act.map((p) => `${X(p.x).toFixed(1)},${Y(p.v).toFixed(1)}`).join(' ')}" fill="none" stroke="var(--warn-fg)" stroke-width="2"/>` : ''}
      <circle cx="${X(nowX)}" cy="${Y(g.value)}" r="4" fill="var(--warn-fg)"/>
      <text x="${X(nowX) + 7}" y="${Y(g.value) - 7}" class="xr-ax">${ym(g.month)} · ${kM(g.value)}</text>
      ${endHi > top ? `<text x="${W - R - 4}" y="${T + 10}" text-anchor="end" class="xr-ax">top paths above ${kM(top)}</text>` : ''}
      <text x="${X(0)}" y="${H - 8}" class="xr-ax">${ym(start)}</text>
      ${lab.map((o) => `<text x="${X(o.x)}" y="${H - 8}" text-anchor="middle" class="xr-ax">${o.t}</text>`).join('')}
      <text x="${X(n)}" y="${H - 8}" text-anchor="end" class="xr-ax">${ym(g.by)}</text></svg>`;
  }

  function logHtml(g) {
    const rows = g.log || [];
    if (!rows.length) return '';
    const done = rows.filter((r) => !r.now && r.suggest != null), cur = rows.find((r) => r.now);
    const sugT = done.reduce((s, r) => s + r.suggest, 0), addT = done.reduce((s, r) => s + r.added, 0);
    const gap = addT - sugT, under = done.filter((r) => r.diff < -0.5).length;
    const body = rows.map((r) => {
      const d = r.diff;
      return `<div class="gl-row"><span>${ym(r.month)}${r.now ? ' <span class="muted tiny">so far</span>' : ''}${(r.events || []).map((e) => `<div class="tiny" style="color:var(--info)">${U.esc(e)}</div>`).join('')}</span>
        <span class="num ${U.cls(r.ret)}">${sp(r.ret)}</span><span class="num">${usd(r.suggest)}</span><span class="num">${usd(r.added)}</span>
        <span class="num" style="color:${d == null ? 'var(--muted)' : r.now ? 'var(--muted)' : d < -0.5 ? 'var(--warn-fg)' : d > 0.5 ? 'var(--up)' : 'var(--muted)'}">${d == null ? '—' : r.now ? (d < 0 ? usd(-d) + ' to go' : 'done') : Math.abs(d) < 0.5 ? 'on plan' : (d > 0 ? '+' : '') + usd(d)}</span>
        <span class="num">${kM(r.value)}</span><span>${r.basis === 'cautious' ? U.pill('err', 'Cautious') : r.basis === 'realistic' ? '<span class="tiny">Realistic</span>' : r.basis ? '<span class="muted tiny">Backtest</span>' : '—'}</span>
        <span class="num" style="color:${r.after != null && r.after < g.conf - 0.005 ? 'var(--warn-fg)' : 'inherit'}">${r.after == null ? '—' : pct(r.after)}</span></div>`;
    }).join('');
    const n = done.length;
    const tiles = `<div class="xr-tiles" style="margin-bottom:8px">${n ? `
      <div class="xr-tile"><div class="muted tiny">Suggested, past months</div><b class="num">${n ? usd(sugT) : '—'}</b><div class="muted tiny">${n ? `${n} month${n === 1 ? '' : 's'}` : 'none finished yet'}</div></div>
      <div class="xr-tile"><div class="muted tiny">You added, past months</div><b class="num">${n ? usd(addT) : '—'}</b><div class="muted tiny">${n && sugT ? Math.round(addT / sugT * 100) + '% of suggested' : 'given to the bot'}</div></div>
      <div class="xr-tile"><div class="muted tiny">${!n ? 'Past months' : gap < -0.5 ? 'Behind by' : gap > 0.5 ? 'Ahead by' : 'On plan'}</div><b class="num" style="color:${gap < -0.5 ? 'var(--warn-fg)' : gap > 0.5 ? 'var(--up)' : 'inherit'}">${n ? usd(Math.abs(gap)) : '—'}</b><div class="muted tiny">${n ? `${under} month${under === 1 ? '' : 's'} under` : 'the first month is running'}</div></div>` : ''}
      ${cur && cur.suggest != null ? `<div class="xr-tile"><div class="muted tiny">This month</div><b class="num">${usd(cur.added)} of ${usd(cur.suggest)}</b><div class="muted tiny">${cur.added + 0.5 >= cur.suggest ? 'done' : usd(cur.suggest - cur.added) + ' to go'}</div></div>` : ''}</div>`;
    return `<div class="gl-sec"><h3 class="gl-h3">Your top-ups</h3>${tiles}
      <div class="gl-tab"><div class="gl-row gl-h"><span>Month</span><span>Pool</span><span>Suggested</span><span>Added</span><span>Difference</span><span>Value</span><span>Plan</span><span>Chance after</span></div>${body}</div>
      <div class="muted tiny" style="margin-top:6px">Added = money given to the bot that month (Money page: Webull → bot) less money given back. Moves inside the bot do not count. Chance after = the chance at the start of the next month if top-ups had stayed at that month's suggestion.</div></div>`;
  }

  const p1 = (x) => (x == null ? '—' : Math.round(x * 100) + '%');
  function strip(g) {
    const c = g.check;
    if (!c) return '';
    const sh = Math.round(Math.abs(c.short) * 100);
    const fl = (c.flagged || []).map((f) => `${U.esc(f.name.split(' ·')[0])} is ${f.flag}`).join(', ');
    const S = {
      early: ['', 'clock', `<b>Live check starts after ${c.need_weeks} weeks.</b> ${c.weeks} of ${c.need_weeks} so far. Until then the top-up comes from the ${g.basis === 'realistic' ? 'realistic plan alone' : 'backtest alone'}.`],
      ok: ['ok', 'check', `<b>Strategies on track.</b> Over ${c.weeks} weeks live is ${c.short <= 0 ? sh + '% a year ahead of' : sh + '% a year behind'} its backtest${c.short > 0 ? ', within the normal range' : ''}. No member with money is flagged.`],
      watch: ['warn', 'alert', `<b>Watch.</b> ${c.streak > 0 ? `Over ${c.weeks} weeks live trails its backtest by ${sh}% a year, outside the normal range. ` : ''}${fl ? fl + '. ' : ''}${g.basis === 'realistic' ? 'The plan stays as it is unless this continues.' : `This month stays at the backtest number${g.cautious ? '; the cautious one is shown beside it' : ''}.`}`],
      behind: ['err', 'alert', `<b>Behind, switched automatically.</b> Live has trailed its backtest beyond the normal range for ${c.streak} weeks in a row: ${sh}% a year over ${c.weeks} weeks. ${g.basis === 'realistic' ? 'The realistic plan is lowered by the believed shortfall.' : "This month's top-up uses the cautious number."}`]}[c.state];
    return `<div class="gl-strip ${S[0]}"><span class="gl-ic" aria-hidden="true">${S[1] === 'check' ? '✓' : S[1] === 'clock' ? '◔' : '!'}</span><div>${S[2]}</div></div>`;
  }
  function whyHtml(g) {
    const c = g.check;
    if (!c || c.state === 'early') return '';
    const t = Math.round(c.trust * 100);
    const meter = `<div class="gl-h3" style="margin-top:10px">How much of the shortfall is believed</div>
      <div class="gl-meter"><i style="width:${t}%"></i></div>
      <div class="gl-mk"><span>0%</span><span>3 mo · 33%</span><span>6 mo · 50%</span><span>1 yr · 67%</span><span>2 yrs · 80%</span></div>
      <div class="muted tiny">${c.weeks} weeks of live trading → ${t}% believed. A short record is mostly luck, so it counts less; half at 6 months.</div>`;
    if (c.state === 'ok') return `<div class="gl-sec">${meter}<div class="muted tiny" style="margin-top:6px">${c.short <= 0 ? 'Live is ahead, so nothing is taken off: the card never shows a lower, more hopeful number.' : 'The gap is inside the normal range, so nothing is taken off yet.'}</div></div>`;
    const cg = g.cagr || {};
    const fl = (c.flagged || []).map((f) => `<div class="gl-alt"><span>${U.esc(f.name)} · ${usd(f.money)} in it</span>${U.pill('err', f.flag)}</div>`).join('');
    return `<div class="gl-sec"><h3 class="gl-h3">Why</h3><div class="gl-kv">
        <span>Live vs its own backtest, same weeks, today's members only</span><span class="num">${c.weeks} weeks</span>
        <span>Live fell short by</span><span class="num">${c.short > 0 ? Math.round(c.short * 100) + '% a year' : 'nothing'}</span>
        <span>Believed (${c.weeks} ÷ (${c.weeks} + ${c.half_trust}))</span><span class="num"><b>${Math.round(c.believed * 100)}% a year</b></span>
        ${cg.backtest != null ? `<span>Backtest since ${g.history_from ? g.history_from.slice(0, 4) : 'its start'} → cautious paths</span><span class="num">${cg.backtest > 0 ? '+' : ''}${Math.round(cg.backtest * 100)}% → ${cg.cautious > 0 ? '+' : ''}${Math.round(cg.cautious * 100)}% a year</span>` : ''}</div>
      ${meter}
      ${fl ? `<div class="gl-h3" style="margin-top:12px">Members flagged</div>${fl}` : ''}
      <div class="gl-do"><b>What you can do:</b> top up the cautious amount, give it longer${g.basis === 'cautious' ? ' ("other ways" use the cautious paths too)' : ''}, or review the flagged members on the <a href="#/money">Money page</a>. Replacing a member drops its shortfall and both numbers are worked out again.</div></div>`;
  }

  const f2 = (x) => (x == null ? '—' : x.toFixed(2));
  const KIND = { 'walk-forward': 'Walk-forward', 'planning figure': 'Planning figure', default: 'Default' };
  function planHtml(g) {
    const p = g.plan_info, ev = g.evidence;
    if (!p || !ev) return '';
    const real = g.basis === 'realistic';
    const since = g.history_from ? ` since ${g.history_from.slice(0, 4)}` : '';
    let step3 = '';
    if (p.stage === 'cap') {
      step3 = `<span>Cap until Live has run a year (${p.pool_weeks} of ${p.cap_weeks} weeks)</span><span class="num">${p.capped ? '<b>' + pct(p.cap) + ' max</b>' : pct(p.cap) + ' max, not reached'}</span>`;
      if (p.braked > 0) step3 += `<span>Live behind its backtest: lowered by the believed ${pct(p.braked)} a year</span><span class="num" style="color:var(--warn-fg)">÷ ${(1 + p.braked).toFixed(2)}</span>`;
      step3 += `<span>Live correction</span><span class="num muted">from week ${p.cap_weeks}</span>`;
    } else {
      step3 = `<span>Live says (backtest less Live's shortfall)</span><span class="num">${pct(p.live)}</span>
        <span>Live counts ${pct(p.t)} (weeks ÷ (weeks + 26))</span><span class="num">${pct(p.evidence)} × ${pct(1 - p.t)} + ${pct(p.live)} × ${pct(p.t)}</span>`;
    }
    const rows = ev.rows.map((r) => `<div class="gl-ev"><span>${U.esc(r.name)}<div class="muted tiny">${U.esc(r.note)}</div></span>
      <span class="num"${r.factor < 0.3 ? ' style="color:var(--warn-fg)"' : ''}>${f2(r.factor)}</span><span class="num">${r.use == null ? '—' : (r.use * 100).toFixed(1) + '%'}</span><span class="muted tiny">${KIND[r.kind] || U.esc(r.kind)}</span></div>`).join('');
    return `<div><h3 class="gl-h3">How the plan is worked out${real ? '' : ' <span class="muted tiny">(not used: you plan on the backtest)</span>'}</h3><div class="gl-kv">
        <span>1 · Pool backtest of today's ${g.members} members${since}</span><span class="num">${pct(p.backtest)} a year</span>
        <span>2 · Evidence factor, the lower of: plain average ${f2(ev.equal)} · by money use ${f2(ev.money)}</span><span class="num">× ${f2(p.factor)}</span>
        <span>= Evidence says</span><span class="num">${pct(p.evidence)}</span>
        ${step3}
        <span><b>Planning on</b></span><span class="num"><b>${pct(p.rate)} a year</b></span></div>
      <details class="gl-det"><summary>Evidence by member (${ev.rows.length})</summary>
        <div class="gl-ev gl-h"><span>Member</span><span>Factor</span><span>Money use</span><span>From</span></div>${rows}
        <div class="muted tiny" style="margin-top:6px">Factor = how much of the backtest's return survived an honest test in the strategy's research: walk-forward (rules picked on past years only) ÷ the same rules with hindsight over the same years; else the research's own planning figure ÷ its backtest; else 0.5. Money use = the member's average share of the pool's money in the pool backtest.</div></details></div>`;
  }

  function card(g) {
    if (!g.set) {
      return `<div class="row sb"><div><h2 class="h2">Goal</h2><div class="muted small">Set a target and how long you give it. Each month this card says how much to top up for an 80% chance.</div></div></div>${form(g)}`;
    }
    const real = g.plan_name !== 'backtest';
    const head = `<div class="row sb" style="flex-wrap:wrap;gap:8px"><div><h2 class="h2">Goal · ${kM(g.target)} by ${ym(g.by)}</h2>
      <div class="muted small">80% chance · ${g.plan_info ? (g.basis === 'realistic' ? `planning on ${pct(g.plan_info.rate)} a year (realistic)` : `planning on the backtest, ${pct(g.plan_info.backtest)} a year`) : 'from the pool backtest'} · today's ${g.members} members</div></div>
      <div class="row" style="gap:8px;flex-wrap:wrap"><div class="seg" role="group" aria-label="Plan on"><button type="button" data-plan="realistic" class="${real ? 'on' : ''}">Realistic</button><button type="button" data-plan="backtest" class="${real ? '' : 'on'}">Backtest</button></div>
      <button type="button" class="btn s" id="gl-edit">Change goal</button></div></div><div id="gl-formbox" hidden>${form(g)}</div>`;
    if (g.over) return head + `<div class="muted small">The goal month has passed. Change the goal to set a new one.</div>${logHtml(g)}`;
    if (g.pending) return head + `<div class="muted small"><span class="spin"></span> Working out the pool backtest of today's members${g.of ? ` (${g.done || 0} of ${g.of})` : ''}…</div>`;
    if (g.error) return head + `<div class="muted small">${U.esc(g.error)}</div>`;
    const m = g.moves || {};
    const tile = (k, v, n, c) => `<div class="xr-tile"><div class="muted tiny">${k}</div><b class="num"${c ? ` style="color:${c}"` : ''}>${v}</b><div class="muted tiny">${n}</div></div>`;
    const alts = (g.alts || []).map((a) => `<div class="gl-alt"><span>${kM(a.target)} by ${ym(a.by)} <span class="muted tiny">${yearsTo(g.month, a.by)}</span></span><b class="num">${a.suggest ? usd(a.suggest) + ' / mo' : 'nothing more'}</b></div>`).join('');
    const moves = [['A flat month', m.flat], ['A +10% month', m.up, 'var(--up)'], ['A −10% month', m.down, 'var(--warn-fg)'], ['−10%, then −5%', m.down2, 'var(--warn-fg)']]
      .filter((x) => x[1] != null).map((x) => `<div class="gl-alt"><span>${x[0]}</span><b class="num"${x[2] ? ` style="color:${x[2]}"` : ''}>${usd(x[1])}</b></div>`).join('');
    const cautious = g.basis === 'cautious' && g.before != null;
    const o = g.on_track || { state: 'first' };
    const OT = { first: ['First month', 'var(--text)', 'checked against the plan from next month'],
      on: ['On track', 'var(--up)', `${kM(o.value)} · plan ${kM(o.lo)}–${kM(o.hi)}`],
      ahead: ['Ahead', 'var(--up)', `${kM(o.value)} · above the plan's ${kM(o.hi)}`],
      behind: ['Behind', 'var(--warn-fg)', `${kM(o.value)} · under the plan's ${kM(o.lo)}`] }[o.state] || ['—', '', ''];
    const topNote = cautious ? `was ${usd(g.before)} by the backtest`
      : g.basis === 'realistic' && g.before != null ? `by the backtest: ${g.before > 0 ? usd(g.before) : 'none needed'}` : `without top-ups: ${pct(g.chance_none)} chance`;
    const pi = g.plan_info || {};
    const hero = `<div class="xr-tiles gl-tiles">
        <div class="xr-tile gl-top${cautious ? ' gl-cau' : ''}"><div class="muted tiny">Top up this month (${ym(g.month)})</div><b class="num gl-amt2"${cautious ? ' style="color:var(--err-fg)"' : ''}>${usd(g.this_month)}</b><div class="muted tiny">${topNote}</div></div>
        ${tile('Planning on', g.basis === 'realistic' ? pct(pi.rate) + ' a year' : g.basis === 'cautious' ? 'cautious' : pct(pi.backtest) + ' a year', g.basis === 'realistic' ? `realistic · backtest ${pct(pi.backtest)}` : `backtest · realistic would be ${pct(pi.rate)}`)}
        ${tile('Now', kM(g.value), g.basis === 'realistic' ? `without top-ups: ${pct(g.chance_none)} chance` : `${g.months_left} months left`)}
        ${tile('vs plan path', OT[0], OT[2], OT[1])}</div>
      <div class="muted tiny" style="margin-top:6px">${g.added_now > 0.5 ? `Added this month: <b style="color:var(--text)">${usd(g.added_now)}</b> · ${g.to_go > 0.5 ? usd(g.to_go) + ' to go' : 'done for this month'} · ` : ''}For an 80% chance to reach ${usd(g.target)} by ${ym(g.by)}; you'd put in about ${kM(g.this_month * g.months_left)} over ${g.months_left} months.${Math.abs(g.suggest - g.this_month) >= 10 ? ` Worked out from today's value it would be ${usd(g.suggest)}; this month's number stays as set.` : ''}</div>`;
    return head + strip(g) + hero + `
      <div class="gl-sec"><h3 class="gl-h3">On track?</h3><div id="gl-fan">${trackSvg(g)}</div>
        <div class="row tiny muted" style="gap:14px;flex-wrap:wrap"><span class="row" style="gap:5px"><i class="xr-lg" style="background:var(--info);height:3px"></i>Plan path (middle), topping up ${usd(g.this_month)} a month</span>
        <span class="row" style="gap:5px"><i class="xr-lg" style="background:color-mix(in srgb,var(--info) 30%,transparent)"></i>8 in 10 paths</span>
        <span class="row" style="gap:5px"><i class="xr-lg" style="background:var(--warn-fg);height:3px"></i>What you have</span>
        <span class="row" style="gap:5px"><i class="xr-lg" style="border-top:2px dashed var(--dim);height:0"></i>No top-ups</span>
        <span class="row" style="gap:5px"><i class="xr-lg" style="border-top:2px dotted var(--up);height:0"></i>Target</span></div></div>
      <div class="gl-sec gl-two">${planHtml(g)}
        <div><h3 class="gl-h3">Other ways to an 80% chance, same plan</h3>${alts}
          <h3 class="gl-h3" style="margin-top:14px">Next month's top-up after</h3>${moves}
          <div class="muted tiny" style="margin-top:6px">A bad month raises the top-up a little each month, not in one lump. It never asks you to take money out.</div></div></div>
      ${g.basis !== 'realistic' ? whyHtml(g) : ''}
      ${logHtml(g)}
      <div class="muted tiny" style="margin-top:8px">Paths: 6-month blocks of the backtest's own weeks in new orders, 2,000 of them${g.basis === 'realistic' ? ', each week lowered so the long-run return is the plan' : ''}. Worked out again every day and whenever the lineup changes. A plan, not a promise.</div>`;
  }

  V.goalCard = async function (box, mode) {
    const me = (box._req = (box._req || 0) + 1);
    let g;
    try { g = await U.api('/api/goal?mode=' + mode); } catch (e) { if (box.isConnected) box.innerHTML = `<h2 class="h2">Goal</h2><div class="muted small">${U.esc(e.message)}</div>`; return; }
    if (!box.isConnected || box._req !== me) return;
    draw(box, mode, g, me);
  };

  function draw(box, mode, g, me) {
    box.innerHTML = card(g);
    const fb = box.querySelector('#gl-fan');
    if (fb && fb.clientWidth && g.track) fb.innerHTML = trackSvg(g, fb.clientWidth);
    box.querySelectorAll('[data-plan]').forEach((b) => b.addEventListener('click', () => {
      if (b.classList.contains('on')) return;
      U.busy(b, async () => {
        try { const ng = await U.api('/api/goal/plan?mode=' + mode, { body: { plan: b.dataset.plan } }); if (box.isConnected) draw(box, mode, ng, me); }
        catch (e) { U.toast(e.message, 'err'); }
      });
    }));
    const ed = box.querySelector('#gl-edit'), fbx = box.querySelector('#gl-formbox');
    let bound = false;
    if (ed && fbx) ed.addEventListener('click', () => { fbx.hidden = !fbx.hidden; if (!fbx.hidden && !bound) { bound = true; bindForm(box, mode, g, me); } });
    if (!g.set) bindForm(box, mode, g, me);
    if (g.pending) setTimeout(() => { if (box.isConnected && box._req === me) V.goalCard(box, mode); }, 6000);
  }
})();
