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

  function fanSvg(g, cw) {
    const f = g.fan, W = Math.max(320, Math.min(1500, cw || 640)), H = 210, L = 56, R = 16, T = 12, B = 26;
    const rows = f.rows, wk = f.weeks, n = wk[wk.length - 1] || 1;
    const top = Math.max(g.target * 1.5, rows[rows.length - 1][3] * 1.08);
    const X = (w) => L + (W - L - R) * w / n, Y = (v) => T + (H - T - B) * (1 - Math.min(Math.max(v, 0), top) / top);
    const step = [1e3, 2e3, 5e3, 1e4, 2e4, 5e4, 1e5, 2.5e5, 5e5, 1e6, 2.5e6, 5e6, 1e7].find((s) => top / s <= 6) || top / 5;
    const ticks = []; for (let v = 0; v <= top; v += step) ticks.push(v);
    const band = (a, b) => rows.map((r, i) => `${X(wk[i]).toFixed(1)},${Y(r[b]).toFixed(1)}`).join(' ') + ' ' + rows.slice().reverse().map((r, i) => `${X(wk[rows.length - 1 - i]).toFixed(1)},${Y(r[a]).toFixed(1)}`).join(' ');
    const line = (j) => rows.map((r, i) => `${X(wk[i]).toFixed(1)},${Y(r[j]).toFixed(1)}`).join(' ');
    const end = rows[rows.length - 1];
    const now = new Date(), y0 = now.getFullYear();
    const xl = wk.map((w, i) => (i === 0 ? 'Now' : i === wk.length - 1 ? ym(g.by) : String(y0 + Math.round(w / 52))));
    const keep = xl.map((_, i) => i === 0 || i === xl.length - 1 || (((wk.length <= 8 && W >= 560) || i % 2 === 0) && (n - wk[i]) / n * W >= 70));
    return `<svg class="gl-fan" viewBox="0 0 ${W} ${H}" role="img" aria-label="Possible values to ${ym(g.by)} if you top up ${usd(g.suggest)} a month">
      ${ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line2)"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end" class="xr-ax">${v ? kM(v) : '$0'}</text>`).join('')}
      <polygon points="${band(1, 4)}" fill="color-mix(in srgb,var(--ok-fg) 22%,transparent)"/>
      <polyline points="${line(2)}" fill="none" stroke="var(--ok-fg)" stroke-width="2"/>
      <polyline points="${line(1)}" fill="none" stroke="var(--ok-fg)" stroke-width="1" stroke-dasharray="2 3"/>
      <line x1="${L}" x2="${W - R}" y1="${Y(g.target)}" y2="${Y(g.target)}" stroke="var(--dn)" stroke-width="1.5" stroke-dasharray="5 4"/>
      <text x="${L + 6}" y="${Y(g.target) - 6}" class="xr-ax" style="fill:var(--dn)">${kM(g.target)} target</text>
      <text x="${W - R - 4}" y="${Y(end[2]) - 6}" text-anchor="end" class="xr-ax" style="fill:var(--ok-fg)">middle ${kM(end[2])}</text>
      ${end[4] > top ? `<text x="${W - R - 4}" y="${T + 10}" text-anchor="end" class="xr-ax">top paths above ${kM(top)}</text>` : ''}
      <circle cx="${X(0)}" cy="${Y(g.value)}" r="4" fill="var(--text)"/>
      ${xl.map((t, i) => (keep[i] ? `<text x="${X(wk[i])}" y="${H - 8}" text-anchor="${i === 0 ? 'start' : i === xl.length - 1 ? 'end' : 'middle'}" class="xr-ax">${t}</text>` : '')).join('')}</svg>`;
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
        <span class="num">${kM(r.value)}</span><span>${r.basis === 'cautious' ? U.pill('err', 'Cautious') : r.basis ? '<span class="muted tiny">Backtest</span>' : '—'}</span>
        <span class="num" style="color:${r.after != null && r.after < g.conf - 0.005 ? 'var(--warn-fg)' : 'inherit'}">${r.after == null ? '—' : pct(r.after)}</span></div>`;
    }).join('');
    const n = done.length;
    const tiles = `<div class="xr-tiles" style="margin-bottom:8px">${n ? `
      <div class="xr-tile"><div class="muted tiny">Suggested, past months</div><b class="num">${n ? usd(sugT) : '—'}</b><div class="muted tiny">${n ? `${n} month${n === 1 ? '' : 's'}` : 'none finished yet'}</div></div>
      <div class="xr-tile"><div class="muted tiny">You added, past months</div><b class="num">${n ? usd(addT) : '—'}</b><div class="muted tiny">${n && sugT ? Math.round(addT / sugT * 100) + '% of suggested' : 'given to the bot'}</div></div>
      <div class="xr-tile"><div class="muted tiny">${!n ? 'Past months' : gap < -0.5 ? 'Behind by' : gap > 0.5 ? 'Ahead by' : 'On plan'}</div><b class="num" style="color:${gap < -0.5 ? 'var(--warn-fg)' : gap > 0.5 ? 'var(--up)' : 'inherit'}">${n ? usd(Math.abs(gap)) : '—'}</b><div class="muted tiny">${n ? `${under} month${under === 1 ? '' : 's'} under` : 'the first month is running'}</div></div>` : ''}
      ${cur && cur.suggest != null ? `<div class="xr-tile"><div class="muted tiny">This month</div><b class="num">${usd(cur.added)} of ${usd(cur.suggest)}</b><div class="muted tiny">${cur.added + 0.5 >= cur.suggest ? 'done' : usd(cur.suggest - cur.added) + ' to go'}</div></div>` : ''}</div>`;
    return `<div class="gl-sec"><h3 class="gl-h3">Your top-ups</h3>${tiles}
      <div class="gl-tab"><div class="gl-row gl-h"><span>Month</span><span>Pool</span><span>Suggested</span><span>Added</span><span>Difference</span><span>Value</span><span>Based on</span><span>Chance after</span></div>${body}</div>
      <div class="muted tiny" style="margin-top:6px">Added = money given to the bot that month (Money page: Webull → bot) less money given back. Moves inside the bot do not count. Chance after = the chance at the start of the next month if top-ups had stayed at that month's suggestion.</div></div>`;
  }

  const p1 = (x) => (x == null ? '—' : Math.round(x * 100) + '%');
  function strip(g) {
    const c = g.check;
    if (!c) return '';
    const sh = Math.round(Math.abs(c.short) * 100);
    const fl = (c.flagged || []).map((f) => `${U.esc(f.name.split(' ·')[0])} is ${f.flag}`).join(', ');
    const S = {
      early: ['', 'clock', `<b>Live check starts after ${c.need_weeks} weeks.</b> ${c.weeks} of ${c.need_weeks} so far. Until then the top-up comes from the backtest alone.`],
      ok: ['ok', 'check', `<b>Strategies on track.</b> Over ${c.weeks} weeks live is ${c.short <= 0 ? sh + '% a year ahead of' : sh + '% a year behind'} its backtest${c.short > 0 ? ', within the normal range' : ''}. No member with money is flagged.`],
      watch: ['warn', 'alert', `<b>Watch.</b> ${c.streak > 0 ? `Over ${c.weeks} weeks live trails its backtest by ${sh}% a year, outside the normal range. ` : ''}${fl ? fl + '. ' : ''}This month stays at the backtest number${g.cautious ? '; the cautious one is shown beside it' : ''}.`],
      behind: ['err', 'alert', `<b>Behind, switched automatically.</b> Live has trailed its backtest beyond the normal range for ${c.streak} weeks in a row: ${sh}% a year over ${c.weeks} weeks. This month's top-up uses the cautious number.`]}[c.state];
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

  function card(g) {
    if (!g.set) {
      return `<div class="row sb"><div><h2 class="h2">Goal</h2><div class="muted small">Set a target and how long you give it. Each month this card says how much to top up for an 80% chance.</div></div></div>${form(g)}`;
    }
    const head = `<div class="row sb" style="flex-wrap:wrap;gap:8px"><div><h2 class="h2">Goal · ${kM(g.target)} by ${ym(g.by)}</h2>
      <div class="muted small">80% chance · from the pool backtest of today's ${g.members} members${g.history_from ? `, history since ${ym(g.history_from.slice(0, 7))}` : ''}</div></div>
      <div class="row" style="gap:6px"><button type="button" class="btn s" id="gl-edit">Change goal</button></div></div><div id="gl-formbox" hidden>${form(g)}</div>`;
    if (g.over) return head + `<div class="muted small">The goal month has passed. Change the goal to set a new one.</div>${logHtml(g)}`;
    if (g.pending) return head + `<div class="muted small"><span class="spin"></span> Working out the pool backtest of today's members${g.of ? ` (${g.done || 0} of ${g.of})` : ''}…</div>`;
    if (g.error) return head + `<div class="muted small">${U.esc(g.error)}</div>`;
    const m = g.moves || {};
    const left = g.months_left;
    const lineup = (g.events || []).filter((e) => e.kind === 'lineup').slice(-1)[0];
    const tile = (k, v, n, c) => `<div class="xr-tile"><div class="muted tiny">${k}</div><b class="num"${c ? ` style="color:${c}"` : ''}>${v}</b><div class="muted tiny">${n}</div></div>`;
    const alts = (g.alts || []).map((a) => `<div class="gl-alt"><span>${kM(a.target)} by ${ym(a.by)} <span class="muted tiny">${yearsTo(g.month, a.by)}</span></span><b class="num">${a.suggest ? usd(a.suggest) + ' / mo' : 'nothing more'}</b></div>`).join('');
    const moves = [['A flat month', m.flat], ['A +10% month', m.up, 'var(--up)'], ['A −10% month', m.down, 'var(--warn-fg)'], ['−10%, then −5%', m.down2, 'var(--warn-fg)']]
      .filter((x) => x[1] != null).map((x) => tile(x[0], usd(x[1]), '', x[2])).join('');
    const end = g.fan.rows[g.fan.rows.length - 1];
    const cautious = g.basis === 'cautious' && g.before != null;
    const watchBox = g.check && g.check.state === 'watch' && g.cautious ? `<div class="gl-watch"><div class="muted tiny">If the shortfall continues</div>
        <div class="num" style="font-size:22px;font-weight:650;color:var(--warn-fg)">${usd(g.cautious.suggest)}</div>
        <div class="muted tiny">80% with returns ${Math.round(g.check.believed * 100)}% a year lower · at ${usd(g.this_month)} the chance would be ${p1(g.cautious.stay)}</div></div>` : '';
    const hero = `<div class="gl-hero"><div class="gl-big${cautious ? ' gl-cau' : ''}">
        <div class="muted small">Top up this month (${ym(g.month)})${cautious ? ' · switched to cautious' : g.check && g.check.state === 'watch' ? ' · by the backtest' : ''}</div>
        ${cautious ? `<div class="gl-ba"><span class="gl-old num">${usd(g.before)}</span><span class="muted">→</span><span class="gl-amt num" style="color:var(--err-fg)">${usd(g.this_month)}</span></div>` : `<div class="gl-amt num">${usd(g.this_month)}</div>`}
        <div class="small">for an <b>80% chance</b> to reach <b>${usd(g.target)}</b> by ${ym(g.by)}${cautious ? ' if live keeps trailing the way it has' : ''}</div>
        ${cautious ? `<div class="muted tiny">Before: ${usd(g.before)} by the backtest. Staying there gives about a ${p1(g.stay)} chance.</div>` : ''}
        ${watchBox}
        <div class="muted tiny" style="margin-top:6px">${g.added_now > 0.5 ? `Added this month: <b style="color:var(--text)">${usd(g.added_now)}</b> · ${g.to_go > 0.5 ? usd(g.to_go) + ' to go' : 'done for this month'}` : `Today's pool ${kM(g.value)} · without top-ups the chance is ${pct(g.chance_none)}`}</div>
        ${Math.abs(g.suggest - g.this_month) >= 10 ? `<div class="muted tiny">Worked out from today's value it would be ${usd(g.suggest)}; this month's number stays as set on the 1st.</div>` : ''}</div>
      <div class="xr-tiles gl-side">
        ${tile("You'd put in", '≈ ' + kM(g.this_month * left), `${left} month${left === 1 ? '' : 's'}`)}
        ${tile('8 in 10 paths end', 'above ' + kM(end[1]), 'middle ' + kM(end[2]))}
        ${tile('Lineup', `${g.members} members`, lineup ? 'changed ' + ym(lineup.month) : 'no change since the goal')}
        ${tile('Without top-ups', pct(g.chance_none), 'chance from today')}</div></div>`;
    return head + strip(g) + hero + whyHtml(g) + `
      <div class="gl-sec"><h3 class="gl-h3">Possible paths if you top up ${usd(g.this_month)} every month</h3><div id="gl-fan">${fanSvg(g)}</div>
        <div class="row tiny muted" style="gap:14px;flex-wrap:wrap"><span class="row" style="gap:5px"><i class="xr-lg" style="background:color-mix(in srgb,var(--ok-fg) 35%,transparent)"></i>8 in 10 paths above the lower edge</span>
        <span class="row" style="gap:5px"><i class="xr-lg" style="background:var(--ok-fg);height:3px"></i>Middle path</span><span class="row" style="gap:5px"><i class="xr-lg" style="border-top:2px dashed var(--dn);height:0"></i>Target</span></div></div>
      <div class="gl-sec gl-two"><div><h3 class="gl-h3">Next month's top-up after</h3><div class="gl-moves">${moves}</div>
          <div class="muted tiny" style="margin-top:6px">A bad month raises the top-up a little each month, not in one lump. It never asks you to take money out.</div></div>
        <div><h3 class="gl-h3">Other ways to an 80% chance</h3>${alts}</div></div>
      ${logHtml(g)}
      <div class="muted tiny" style="margin-top:8px">Paths: 6-month blocks of the backtest's own weeks in new orders, 2,000 of them. Worked out again every day and whenever the lineup changes. A plan, not a promise: the strategies were picked on this history.</div>`;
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
    if (fb && fb.clientWidth && g.fan) fb.innerHTML = fanSvg(g, fb.clientWidth);
    const ed = box.querySelector('#gl-edit'), fbx = box.querySelector('#gl-formbox');
    let bound = false;
    if (ed && fbx) ed.addEventListener('click', () => { fbx.hidden = !fbx.hidden; if (!fbx.hidden && !bound) { bound = true; bindForm(box, mode, g, me); } });
    if (!g.set) bindForm(box, mode, g, me);
    if (g.pending) setTimeout(() => { if (box.isConnected && box._req === me) V.goalCard(box, mode); }, 6000);
  }
})();
