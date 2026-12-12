(function () {
  const V = window.Views || (window.Views = {});

  /* "in 8 h 25 min" until t (seconds) */
  function until(t) {
    const s = Math.round(t - Date.now() / 1000);
    if (s <= 0) return 'now';
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return 'in ' + (h ? h + ' h ' : '') + m + ' min';
  }

  function lotClass(o) {
    if (o.status === 'filled' && o.retry > 0) return 'l-retry';
    return 'l-' + o.status;
  }

  /* one plan as a card: header, numbers, lot grid, fills table (detail=true) */
  V.planCard = function (p, compact) {
    const sells = {}, buys = {};
    p.orders.forEach((o) => {
      const m = o.side === 'SELL' ? sells : buys;
      m[o.symbol] = m[o.symbol] || { plan: 0, filled: 0, value: 0 };
      if (o.retry === 0) m[o.symbol].plan += o.plan_qty || 0;
      m[o.symbol].filled += o.filled_qty || 0;
      m[o.symbol].value += (o.filled_qty || 0) * (o.avg_price || 0);
    });
    const rounds = {};
    p.orders.forEach((o) => { const k = o.lot; (rounds[k] = rounds[k] || []).push(o); });
    const est = p.est || {};
    const estBuy = {};                                       // symbol → {qty, value, price} estimated from the latest price
    (est.items || []).forEach((i) => { if (i.side === 'BUY') estBuy[i.symbol] = i; });
    const nRounds = Object.keys(rounds).length || 1;
    const lotsHtml = Object.keys(rounds).sort((a, b) => a - b).map((k) => {
      const os = rounds[k];
      const st = os.some((o) => o.status === 'failed') ? 'l-failed' : os.every((o) => o.status === 'scheduled') ? 'l-scheduled'
        : os.every((o) => ['filled', 'skipped', 'partial', 'cancelled'].includes(o.status)) ? (os.some((o) => o.retry > 0) ? 'l-retry' : os.every((o) => o.status === 'skipped') ? 'l-skipped' : 'l-filled') : 'l-submitted';
      const r = Math.max(0, ...os.map((o) => o.retry));
      const when = os[0] && os[0].scheduled_at ? U.time(os[0].scheduled_at) : '';
      const what = os.map((o) => {
        const q = o.qty || o.plan_qty;
        if (o.cross_with) return `${o.side === 'SELL' ? 'sold' : 'bought'} ${U.qty(o.filled_qty)} ${o.symbol} inside the bot`;
        if (q) return `${o.side === 'SELL' ? 'sell' : 'buy'} ${U.qty(q)} ${o.symbol}`;
        const e = estBuy[o.symbol];
        if (!e || e.qty == null) return `buy ${o.symbol}`;
        const whole = Math.floor(e.qty + 1e-9), part = e.qty - whole;              // whole shares spread over the rounds,
        const base = Math.floor(whole / nRounds), rem = whole - base * nRounds;    // a fraction on the last one
        const mine = base + (Number(k) <= rem ? 1 : 0) + (Number(k) === nRounds && part > 1e-6 ? part : 0);
        return mine ? `buy ≈${U.qty(mine)} ${o.symbol}` : '';
      }).filter(Boolean).join(' · ') || 'small top-up if needed';
      return `<div class="lot ${st}" title="Round ${k}${when ? ' at ' + when : ''}: ${os.map((o) => `${o.side} ${o.qty || o.plan_qty || ''} ${o.symbol} ${o.status}`).join(', ')}"><b>Lot ${k}${r ? ' ↻' + r : ''}</b><span class="tiny num" style="display:block">${when}</span><span class="tiny" style="display:block;opacity:.85">${U.esc(what)}</span></div>`;
    }).join('');
    const stateCls = p.state === 'queued' ? 'warn' : p.state === 'running' ? 'info' : p.status === 'done' ? 'ok' : 'err';
    const stateTxt = p.state === 'queued' ? 'Queued · starts ' + U.dt(p.start_at) + ' · ' + until(p.start_at) : p.state === 'running' ? 'Running' : p.status === 'done' ? 'Done · ' + U.dt(p.finished_at) : 'Cancelled';
    const fills = p.orders.filter((o) => o.status !== 'scheduled');
    const inKind = p.reason === 'move' && (p.note || '').startsWith('moved inside the bot');   // Move as shares (moneyops)
    return `<section class="card col" style="gap:14px;${compact ? 'padding:14px;margin-bottom:12px' : ''}" data-plan="${p.id}">
      <div class="row sb" style="align-items:flex-start"><div class="col" style="gap:5px">
        <div class="row" style="gap:10px">${U.dot(p.color || '#888', 12)}<b style="font-size:16px">${U.esc(p.name)} · ${U.esc(p.reason)}</b>${U.pill(stateCls, stateTxt)}<span class="muted small">#${p.id}</span></div>
        <span class="muted small">${U.esc(p.note || '')}${inKind ? ' · no Webull order, no fee' : ` Target: ${Object.entries(p.target || {}).map(([k, v]) => `${(v * 100).toFixed(0)}% ${k}`).join(' + ') || 'cash'}${est.value != null ? ` of ${U.usd(est.value, 0)}` : ''}`} · created ${U.dt(p.created_at)}</span>
        ${est.why ? `<span class="small" style="color:var(--text2)">Why: ${U.esc(est.why)}</span>` : ''}</div>
        ${p.status === 'active' && !compact ? `<div class="row" style="gap:8px">${p.state === 'queued' ? '<button class="btn s" data-act="start-now">Start now</button>' : ''}<button class="btn d s" data-act="cancel">Cancel plan</button></div>` : ''}</div>
      <div class="grid" style="--min:170px;gap:12px">
        ${Object.entries(sells).map(([s, x]) => `<div><div class="eyebrow">Sell</div><div class="num" style="font-size:18px;font-weight:600">${U.qty(x.filled)} / ${U.n(x.plan, 0)} ${U.esc(s)}</div><div class="muted num small">${x.filled ? 'avg ' + U.usd(x.value / x.filled) : 'not filled yet'}</div></div>`).join('')}
        ${Object.entries(buys).map(([s, x]) => { const e = estBuy[s];
          if (x.filled) return `<div><div class="eyebrow">Bought</div><div class="num" style="font-size:18px;font-weight:600">${U.qty(x.filled)} ${U.esc(s)}</div><div class="muted num small">${U.usd(x.value, 0)} · avg ${U.usd(x.value / x.filled)}${e && e.qty ? ` · ≈${U.qty(e.qty)} still to buy` : ''}</div></div>`;
          return `<div><div class="eyebrow">Buy (estimate)</div><div class="num" style="font-size:18px;font-weight:600">${e && e.qty != null ? '≈' + U.qty(e.qty) : '—'} ${U.esc(s)}</div><div class="muted num small">${e && e.price ? `≈${U.usd(e.value, 0)} at ${U.usd(e.price)} · exact shares when each lot is sent` : 'sized when each lot is sent'}${e && e.blocked ? ' · <span class="dn">Webull refuses it</span>' : ''}</div></div>`; }).join('')}
        ${inKind ? '' : `<div><div class="eyebrow">Rounds</div><div class="num" style="font-size:18px;font-weight:600">${p.lots} × ${p.interval_min} min</div><div class="muted small">each round: sells, then buys</div></div>`}
        <div><div class="eyebrow">Window (BKK)</div><div class="num" style="font-size:18px;font-weight:600">${p.window ? U.time(p.window[0]) + ' → ' + U.time(p.window[1]) : '—'}</div><div class="muted small">US regular session</div></div>
      </div>
      <div class="lots" style="--n:${Math.min(Object.keys(rounds).length, 20)}">${lotsHtml}</div>
      ${!compact && fills.length ? `<details><summary class="small muted" style="cursor:pointer">Lots sent (${fills.length})</summary><div class="tw"><table class="t" style="margin-top:8px"><thead><tr><th>Round</th><th>Sent (BKK)</th><th>Side</th><th>Symbol</th><th class="r">Qty</th><th class="r">Limit</th><th class="r">Filled</th><th class="r">Avg</th><th>Status</th><th>Order id</th></tr></thead><tbody>
        ${fills.map((o) => `<tr><td class="num">${o.lot}${o.retry ? ' (retry ' + o.retry + ')' : ''}</td><td class="num">${U.dt(o.submitted_at || (o.cross_with ? o.updated_at : null))}</td><td class="${o.side === 'BUY' ? 'up' : 'dn'}">${o.side}</td><td class="num">${U.esc(o.symbol)}</td>
          <td class="r num">${U.qty(o.qty)}</td><td class="r num">${o.limit_price ? U.n(o.limit_price, 2) : '—'}</td><td class="r num">${U.qty(o.filled_qty)}</td><td class="r num">${o.avg_price ? U.n(o.avg_price, 2) : '—'}</td>
          <td>${o.cross_with ? U.pill('info', 'inside the bot') + `<div class="muted tiny" style="white-space:normal;max-width:260px">${o.side === 'SELL' ? 'sold to' : 'bought from'} ${U.esc(o.cross_name || o.cross_with)} · no Webull order, no fee</div>`
            : U.pill(o.status === 'filled' ? 'ok' : ['failed', 'cancelled'].includes(o.status) ? 'err' : o.status === 'skipped' ? '' : 'warn', o.status)}${o.error ? `<div class="muted tiny" style="white-space:normal;max-width:260px">${U.esc(o.error)}</div>` : ''}</td>
          <td class="num muted small">${o.cross_with ? '—' : U.esc(o.client_order_id || '')}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
    </section>`;
  };

  /* tonight's plans at a glance */
  function nextHtml(d) {
    const n = d.next, q = d.counts.queued + d.counts.running;
    if (!n || !q) return '';
    return `<section class="card row sb" style="gap:14px;flex-wrap:wrap;padding:16px 20px">
      <div><div class="eyebrow">${d.counts.running ? 'Trading now' : 'Next US open'}</div>
        <div style="font-size:18px;font-weight:600;margin-top:2px">${n.next_start ? U.dt(n.next_start) + ' <span class="muted small" style="font-weight:400">' + until(n.next_start) + '</span>' : 'running'}</div></div>
      <div class="row" style="gap:8px;flex-wrap:wrap">${U.pill('', q + ' plan' + (q > 1 ? 's' : ''))}${U.pill('ok', 'Buys ≈' + U.usd(n.buys, 0))}${U.pill(n.sells ? 'err' : '', 'Sells ' + U.usd(n.sells, 0))}</div>
      <div class="muted small" style="flex-basis:100%">Buys are estimated from the latest price; the exact shares are fixed when each lot is sent. Start now sends the first lot at once while the market is open.</div>
      ${(n.warnings || []).map((w) => `<div class="note warn small" style="flex-basis:100%;margin:0">${U.esc(w)}</div>`).join('')}</section>`;
  }

  /* refused symbols (12 Dec 2026): Webull's account rules (50M THB single-stock 2x; 3x / −3x not allowed) are quiet lines with
     nothing to fix; anything else is red, one box per ETF, with "try again" (that ETF only) and "Dismiss" (hide it, still
     blocked so the bot sends nothing Webull would refuse); dismissed ones fold into one quiet line */
  function blockedHtml(d) {
    const all = Object.entries(d.blocked || {});
    if (!all.length) return '';
    // the 3x / −3x rule is quiet only for ETFs no strategy trades any more (a refusal of one still traded stays red)
    const single = all.filter(([, b]) => b.code === d.rule_code), lever = all.filter(([, b]) => b.code === d.lever_code && !b.traded);
    const quiet = (b) => b.code === d.rule_code || (b.code === d.lever_code && !b.traded);
    const other = all.filter(([, b]) => !quiet(b));
    const live = other.filter(([, b]) => !b.dismissed), gone = other.filter(([, b]) => b.dismissed);
    let h = '';
    h += live.map(([s, b]) => `<div class="note err fx" style="flex-direction:column;align-items:flex-start;gap:6px"><b>Webull refuses ${U.esc(s)} — no orders for it</b>
        <span>${U.esc(s)}: ${U.esc(b.msg)}${b.hint ? ' → ' + U.esc(b.hint) : ''}</span>
        <span class="row" style="gap:8px;flex-wrap:wrap"><button class="btn s" data-unb="${U.esc(s)}">I fixed it — try ${U.esc(s)} again</button><button class="btn s" data-dis="${U.esc(s)}">Dismiss</button></span></div>`).join('');
    if (lever.length) {
      h += `<details class="note info small" style="display:block;margin:0"><summary style="cursor:pointer"><b>3x and −3x ETFs are off for this account</b> — Webull Thailand allows at most 2x and −2x (${lever.map(([s]) => U.esc(s)).join(', ')}). ROM's bear hedge uses QID (−2x) instead. Nothing to fix.</summary>
        <div style="margin-top:8px">${lever.map(([s, b]) => `${U.esc(s)}: ${U.esc(b.msg)}`).join('<br>')}</div>
        <div style="margin-top:8px">If Webull changes this for your account, <button class="btn s" data-unb="${lever.map(([s]) => U.esc(s)).join(',')}">try them again</button></div></details>`;
    }
    if (single.length) {
      h += `<details class="note info small" style="display:block;margin:0"><summary style="cursor:pointer"><b>Single-stock 2x ETFs are off for this account</b> — Webull Thailand allows them only for clients with 50M THB or more (${single.length} ETFs: ${single.slice(0, 4).map(([s]) => U.esc(s)).join(', ')}${single.length > 4 ? ' …' : ''}). C2-7 Momentum 2x holds the stocks themselves instead. Nothing to fix.</summary>
        <div style="margin-top:8px">${single.map(([s]) => U.esc(s)).join(', ')}</div>
        <div style="margin-top:8px">If Webull changes this for your account, <button class="btn s" data-unb="${single.map(([s]) => U.esc(s)).join(',')}">try them again</button></div></details>`;
    }
    if (gone.length) {
      h += `<details class="note small" style="display:block;margin:0"><summary style="cursor:pointer" class="muted">Dismissed refusals · ${gone.length}: ${gone.map(([s]) => U.esc(s)).join(', ')} — still not traded</summary>
        ${gone.map(([s, b]) => `<div style="margin-top:6px">${U.esc(s)}: ${U.esc(b.msg)} <button class="btn s" data-unb="${U.esc(s)}">Try ${U.esc(s)} again</button></div>`).join('')}</details>`;
    }
    return h;
  }

  V.orders = async function (el) {
    const mode = U.mode();
    const hq = new URLSearchParams((location.hash.split('?')[1]) || '');
    let status = 'all', tab = hq.get('tab') === 'history' ? 'history' : 'plans';
    const tabs = () => `<div class="seg" id="otab" style="align-self:flex-start">${[['plans', 'Plans'], ['history', 'Order history']].map(([k, l]) => `<button data-t="${k}" class="${tab === k ? 'on' : ''}">${l}</button>`).join('')}</div>`;
    function bindTabs() {
      U.on(el, '#otab button', 'click', (e, b) => {
        tab = b.dataset.t;
        history.replaceState(null, '', '#/orders' + (tab === 'history' ? '?tab=history' : ''));
        show({});
      });
    }
    async function show(filters) { return tab === 'history' ? hist(filters) : load(); }
    async function hist(filters) {
      el.innerHTML = `<div class="page-head"><div><div class="eyebrow">Every order sent · ${U.modeLabel[mode]}</div><h1 class="h1">Orders</h1>
        <div class="muted" style="margin-top:4px">Every order the bot has sent to Webull, with the ids to check each one against the Webull app.</div></div>
        <a class="btn" href="#/execution">Execution settings</a></div>${tabs()}<div id="ohist"></div>`;
      bindTabs();
      await V.renderOrderHistory(el.querySelector('#ohist'), { filters });
    }
    async function load() {
      const d = await U.api(`/api/plans?mode=${mode}&status=${status}&limit=40`);
      setTimeout(() => {
        el.querySelectorAll('[data-unb]').forEach((u) => { u.onclick = (e) => U.busy(e.target, async () => {
          const symbols = u.dataset.unb.split(',');
          await U.api('/api/orders/unblock', { body: { mode, symbols } }); U.toast(`The bot will try ${symbols.length > 3 ? 'them' : symbols.join(', ')} again at the next tick`); load(); }); });
        el.querySelectorAll('[data-dis]').forEach((u) => { u.onclick = (e) => U.busy(e.target, async () => {
          await U.api('/api/orders/dismiss', { body: { mode, symbols: [u.dataset.dis] } }); U.toast(`${u.dataset.dis} dismissed · still not traded`); load(); }); });
      }, 0);
      el.innerHTML = `<div class="page-head"><div><div class="eyebrow">Split execution · ${U.modeLabel[mode]}</div><h1 class="h1">Orders</h1>
        <div class="muted" style="margin-top:4px">Every signal becomes a plan: lots of limit orders sent a few minutes apart, from the start time you set.</div></div>
        <a class="btn" href="#/execution">Execution settings</a></div>
        ${tabs()}
        ${nextHtml(d)}
        ${blockedHtml(d)}
        <div class="seg" style="align-self:flex-start" id="st">${[['all', 'All'], ['queued', 'Queued · ' + d.counts.queued], ['running', 'Running · ' + d.counts.running], ['done', 'Done']].map(([k, l]) => `<button data-s="${k}" class="${status === k ? 'on' : ''}">${l}</button>`).join('')}</div>
        ${d.plans.map((p) => V.planCard(p)).join('') || '<div class="card empty">No plans here. Plans appear when a strategy\'s target changes or money is added.</div>'}
        <div class="row small muted" style="gap:16px"><span class="row" style="gap:6px"><span class="lot l-scheduled" style="width:20px;height:14px"></span>scheduled</span>
          <span class="row" style="gap:6px"><span class="lot l-submitted" style="width:20px;height:14px"></span>sent</span><span class="row" style="gap:6px"><span class="lot l-filled" style="width:20px;height:14px"></span>filled</span>
          <span class="row" style="gap:6px"><span class="lot l-retry" style="width:20px;height:14px"></span>filled after retry</span><span class="row" style="gap:6px"><span class="lot l-failed" style="width:20px;height:14px"></span>failed</span>
          <span>Unfilled lots are cancelled after the interval and re-sent at a fresh price, up to 3 times; each retry reaches at least 0.5% further (at most 2%).</span></div>`;
      bindTabs();
      U.on(el, '#st button', 'click', (e, b) => { status = b.dataset.s; load(); });
      U.on(el, '[data-act]', 'click', async (e, b) => {
        const id = b.closest('[data-plan]').dataset.plan, act = b.dataset.act;
        if (act === 'cancel' && !(await U.confirm('Cancel this plan?', 'Unsent lots are dropped and working orders are cancelled. Fills that already happened stay. The strategy plans again at the next tick if its target still differs.', { danger: true, ok: 'Cancel plan' }))) return;
        await U.api(`/api/plans/${id}/${act}`, { body: {} });
        U.toast('Done'); load();
      });
    }
    const f0 = {};
    ['strategy', 'side', 'result'].forEach((k) => { if (hq.get(k)) f0[k] = hq.get(k); });
    if (hq.get('days')) f0.days = +hq.get('days');
    await show(f0);
    return { cleanup: () => {}, refresh: () => (tab === 'plans' ? load().catch(() => {}) : null), every: 20000 };
  };

  /* ---------------------------------------------------------------- execution settings */
  V.execution = async function (el) {
    const d = await U.api('/api/settings/execution');
    const x = d.defaults, tl = d.timeline;
    const pos = (t) => Math.max(0, Math.min(100, (t - tl.start) / (tl.end - tl.start) * 100));
    const hours = [0, 3, 6, 9, 12].map((h) => tl.start + h * 3600);
    el.innerHTML = `<div class="page-head"><div><div class="eyebrow">Configure</div><h1 class="h1">Execution</h1>
      <div class="muted" style="margin-top:4px">How targets turn into orders: split size, spacing and start time. Strategies can override the defaults.</div></div>
      <button class="btn p" id="save">Save changes</button></div>
    <section class="card col" style="gap:10px"><div class="row sb"><h2 class="h2">Tonight in Bangkok time</h2><span class="muted small">US daylight saving changes are handled automatically</span></div>
      <div style="position:relative;height:${74 + tl.items.length * 26}px;border-radius:10px;background:var(--panel2);border:1px solid var(--line);overflow:hidden">
        ${tl.session ? `<div style="position:absolute;left:${pos(tl.session[0])}%;width:${pos(tl.session[1]) - pos(tl.session[0])}%;top:0;bottom:0;background:var(--info-bg)"></div>
          <div style="position:absolute;left:calc(${pos(tl.session[0])}% + 6px);top:6px;font-size:11.5px;color:var(--info)">US regular session ${U.time(tl.session[0])} – ${U.time(tl.session[1])}</div>` : ''}
        ${tl.marks.map((m) => `<div style="position:absolute;left:${pos(m.t)}%;top:24px;bottom:0;border-left:1px dashed var(--accent)"></div><div style="position:absolute;left:calc(${pos(m.t)}% + 4px);bottom:4px;font-size:11px;color:var(--warn-fg)">${U.esc(m.label)}</div>`).join('')}
        ${tl.items.map((it, i) => `<div style="position:absolute;left:${pos(it.from)}%;width:max(${pos(it.to) - pos(it.from)}%, 6px);top:${30 + i * 26}px;height:20px;border-radius:5px;background:${it.color};color:#0B0E13;font-size:11px;font-weight:600;padding-left:6px;white-space:nowrap;overflow:visible">${U.esc(it.label)} · ${U.esc(U.modeLabel[it.mode])}</div>`).join('')}
      </div>
      <div class="row sb num muted tiny">${hours.map((h) => `<span>${U.time(h)}</span>`).join('')}</div></section>
    <div class="grid" style="--min:min(420px, 100%)">
      <section class="card"><h2 class="h2" style="margin-bottom:8px">Defaults for every plan</h2>
        ${row('Number of lots', 'One order is split into this many smaller orders.', `<input class="in num" id="lots" value="${x.exec_lots}" style="width:110px">`)}
        ${row('Minutes between lots', 'Unfilled lots are cancelled and re-priced when the next one goes.', `<input class="in num" id="int" value="${x.exec_interval_min}" style="width:110px">`)}
        ${row('Start entries', '"Not before" this time. A later signal starts at once if the market is open.', `<div class="row"><div class="seg" id="sm"><button data-v="time" class="${x.exec_start_mode === 'time' ? 'on' : ''}">At a set time</button><button data-v="asap" class="${x.exec_start_mode !== 'time' ? 'on' : ''}">At market open</button></div><input class="in num" id="stime" value="${x.exec_start_time}" style="width:90px"></div>`)}
        ${row('Start exits', 'Selling is usually more urgent than buying.', `<div class="seg" id="em"><button data-v="asap" class="${x.exec_exit_mode !== 'same' ? 'on' : ''}">As soon as the market is open</button><button data-v="same" class="${x.exec_exit_mode === 'same' ? 'on' : ''}">Same as entries</button></div>`)}
        ${row('Limit price', 'Each lot is a limit order this far through the market (%).', `<input class="in num" id="off" value="${x.exec_limit_offset_pct}" style="width:110px">`)}
        ${row('Price room for sells', 'Sells are priced this far below the market (%). Only a floor: Webull still fills at the best bid. More room gets exits done when prices fall fast.', `<input class="in num" id="soff" value="${x.exec_sell_offset_pct ?? 0.5}" style="width:110px">`)}
        ${row('Wait when the quote gap is above', 'A thin ETF\'s quote can blow out for a few seconds (LTL 22.41 / 23.87 on 2 Dec, back to 23.10 / 23.15 three seconds later). A lot that meets a gap above this waits a minute and looks again, up to 5 times, then goes out as usual. Busy ETFs never get near it. 0 = off (%).', `<input class="in num" id="gapw" value="${x.exec_gap_wait_pct ?? 3}" style="width:110px">`)}
        ${row('Retries per lot', 'After this many re-sends a lot is marked failed and LINE tells you.', `<input class="in num" id="ret" value="${x.exec_retries}" style="width:110px">`)}
        ${row('Smallest lot (USD)', 'Small plans use fewer lots so each lot is at least this big.', `<input class="in num" id="minlot" value="${x.exec_min_lot_usd}" style="width:110px">`)}
        ${row('Largest single order (USD)', 'A safety cap per order.', `<input class="in num" id="maxo" value="${x.exec_max_order_usd}" style="width:110px">`)}
        ${row('Opposite orders between strategies', 'When one strategy sells what another buys on the same day (e.g. 2x Semis regime buys USD while USD Trend + IBS-dip sells USD), move the shares between them inside the bot at one price, with no fee. Only the rest goes to Webull. Both strategies\' books stay exact.', `<div class="seg" id="xc"><button data-v="1" class="${x.exec_cross !== '0' ? 'on' : ''}">Settle inside the bot</button><button data-v="0" class="${x.exec_cross === '0' ? 'on' : ''}">Send both to Webull</button></div>`)}
        ${row('When new money arrives', 'The default for Add money, Move and the paper start money. You can still choose each time you add money.', `<div class="seg" id="nm"><button data-v="now" class="${x.new_money_start !== 'buy' ? 'on' : ''}">Invest at today's signal</button><button data-v="buy" class="${x.new_money_start === 'buy' ? 'on' : ''}">Wait for the next buy signal</button></div>`)}
      </section>
      <div class="col" style="gap:20px">
        <section class="card"><h2 class="h2" style="margin-bottom:4px">Fractional shares</h2>
          <div class="muted small" style="margin-bottom:6px">On: each lot still buys whole shares, and the last lot of an ETF adds the leftover fraction (e.g. 0.6 ROM) as a limit order, so the money is not left waiting as cash. Sells sell exactly what the strategy holds, fractions included. If Webull refuses a fraction for an ETF, the bot goes back to whole shares for it and tells you once on LINE.</div>
          ${['live', 'test', 'paper'].map((m) => frRow(m, (d.fractional || {})[m])).join('')}</section>
        <section class="card"><h2 class="h2" style="margin-bottom:6px">Per strategy</h2><div class="tw"><table class="t"><thead><tr><th>Strategy</th><th>Now</th><th></th></tr></thead><tbody>
          ${d.strategies.map((s) => `<tr><td><span class="row" style="gap:8px">${U.dot(s.color)}${U.esc(s.name)}</span></td><td class="small">${U.esc(s.text)}${Object.keys(s.override).length ? ' ' + U.pill('info', 'own') : ''}</td>
            <td class="r"><a class="btn s" href="#/strategies/${s.id}">Edit</a></td></tr>`).join('')}</tbody></table></div>
          <div class="muted small" style="margin-top:8px">Regimes decide after the US close and start at the next market open (the research filled at the next open). Edit a strategy's own lots and start time on its Execution tab.</div></section>
        <section class="card"><h2 class="h2" style="margin-bottom:6px">US market calendar</h2>
          ${d.calendar.map((c) => `<div class="kv"><span>${U.esc(c.date)}</span>${U.pill(c.kind === 'closed' ? 'warn' : 'info', c.kind)}</div>`).join('') || '<div class="muted">No holidays in the next 4 months</div>'}
          <div class="muted small" style="margin-top:8px">Plans that land on a closed day wait for the next session. The holiday list lives in app/markethours.py; check it each January.</div></section>
      </div>
    </div>`;
    function frRow(m, f) {
      if (!f) return '';
      const src = f.source === 'set' ? 'your choice' : f.source === 'live' ? 'follows Live' : f.test ? (f.test.ok ? `Go-live test passed ${U.day(f.test.at)}` : 'Go-live test: refused') : 'Go-live fractional test not run yet';
      const refused = Object.keys(f.refused || {});
      return `<div style="display:grid;grid-template-columns:minmax(120px,1fr) auto;gap:12px;align-items:center;padding:12px 0;border-bottom:1px solid var(--line2)">
        <div><b style="font-weight:500">${U.esc(U.modeLabel[m] || m)}</b> ${f.on ? U.pill('ok', 'fractions on') : U.pill('', 'whole shares')}
          <div class="muted small">${U.esc(src)}${refused.length ? ` · <span class="dn">whole shares only: ${refused.map(U.esc).join(', ')}</span> <button class="btn s" data-frreset="${m}">Reset</button>` : ''}</div></div>
        <div class="seg" data-fr="${m}"><button data-v="" class="${!f.value ? 'on' : ''}">Auto</button><button data-v="1" class="${f.value === '1' ? 'on' : ''}">On</button><button data-v="0" class="${f.value === '0' ? 'on' : ''}">Off</button></div></div>`;
    }
    function row(t, h, input) { return `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(200px,100%),1fr));gap:10px 16px;align-items:center;padding:14px 0;border-bottom:1px solid var(--line2)"><div><b style="font-weight:500">${t}</b><div class="muted small">${h}</div></div><div>${input}</div></div>`; }
    U.on(el, '[data-frreset]', 'click', (e, b) => U.busy(b, async () => {
      await U.api('/api/settings/execution', { body: { reset_fractions: [b.dataset.frreset] } });
      U.toast('Fractions allowed again'); V.execution(el);
    }));
    U.on(el, '#sm button, #em button, #nm button, #xc button, [data-fr] button', 'click', (e, b) => b.parentElement.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b)));
    el.querySelector('#save').onclick = (e) => U.busy(e.target, async () => {
      const v = (id) => el.querySelector(id).value.trim();
      await U.api('/api/settings/execution', { body: { defaults: { exec_lots: v('#lots'), exec_interval_min: v('#int'), exec_start_mode: el.querySelector('#sm .on').dataset.v,
        exec_start_time: v('#stime'), exec_exit_mode: el.querySelector('#em .on').dataset.v, exec_limit_offset_pct: v('#off'), exec_sell_offset_pct: v('#soff'), exec_gap_wait_pct: v('#gapw'), exec_retries: v('#ret'),
        exec_min_lot_usd: v('#minlot'), exec_max_order_usd: v('#maxo'), new_money_start: el.querySelector('#nm .on').dataset.v,
        exec_cross: el.querySelector('#xc .on').dataset.v,
        ...Object.fromEntries([...el.querySelectorAll('[data-fr]')].map((g) => ['exec_fractional_' + g.dataset.fr, g.querySelector('.on').dataset.v])) } } });
      U.toast('Execution settings saved'); V.execution(el);
    });
  };

  /* ---------------------------------------------------------------- trades: now Orders → Order history (filled) */
  V.trades = async function (el) {
    location.replace('#/orders?tab=history&result=filled');
  };

  /* ---------------------------------------------------------------- sold by hand (app/handsale.py) */
  const dayTxt = (t) => (t ? new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Bangkok', weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(t * 1000)) : '—');
  async function hand(box, mode, reload) {
    if (!box) return;
    box.innerHTML = '<div class="card"><span class="spin"></span> Looking for sales made by hand in Webull\'s order history…</div>';
    let d;
    try { d = await U.api('/api/positions/hand?mode=' + mode); } catch (e) { box.innerHTML = `<div class="note err">${U.esc(e.message)}</div>`; return; }
    if (!box.isConnected) return;
    if (!d.rows.length) { box.innerHTML = ''; return; }
    const today = new Date().toISOString().slice(0, 10);
    const sym = (r, i) => {
      const open = r.found.filter((c) => !c.booked);
      const pick = r.best ? r.best.cid : '';
      const src = open.length ? open.map((c) => `<label class="hs-f"><input type="radio" name="hs-src-${i}" value="${U.esc(c.cid)}" ${c.cid === pick ? 'checked' : ''}>
          <span>SELL ${U.qty(c.qty)} ${U.esc(r.symbol)} · avg ${U.usd(c.avg)} · fee ${U.usd(c.fee)} · ${dayTxt(c.t)} · not sent by the bot</span></label>`).join('')
          + `<label class="hs-f hs-f0"><input type="radio" name="hs-src-${i}" value="" ${pick ? '' : 'checked'}><span>None of these: type the price</span></label>`
        : `<div class="hs-none">${r.history_error ? U.esc(r.history_error) + ' ' : `No matching sale in Webull's order history for the last ${d.days} days. `}Type the price from the Webull app.</div>`;
      return `<div class="hs-sym" data-i="${i}" data-sym="${U.esc(r.symbol)}">
        <div class="row sb" style="flex-wrap:wrap;gap:6px"><b class="num">${U.esc(r.symbol)}</b><span class="muted small">Bot ${U.qty(r.bot)} · Webull ${U.qty(r.account)} · <b style="color:var(--warn-fg)">${U.qty(r.missing)} missing</b></span></div>
        ${r.working ? `<div class="note warn" style="margin:6px 0">The bot has a ${U.esc(r.symbol)} sell order working at Webull. Wait until it finishes, then book.</div>` : ''}
        <div class="hs-src">${src}</div>
        <div class="hs-typed" ${open.length && pick ? 'hidden' : ''}><label>Average price <input class="in num hs-px" inputmode="decimal" style="width:96px"></label>
          <label>Fee <input class="in num hs-fee" inputmode="decimal" value="0" style="width:76px"></label>
          <label>Day <input class="in hs-day" type="date" value="${today}" max="${today}"></label></div>
        <table class="t hs-t"><thead><tr><th>Strategy that held it</th><th class="r">Shares</th><th class="r">Book as sold</th></tr></thead><tbody>
          ${r.owners.map((o) => `<tr><td>${U.dot(o.color || '#888')} ${U.esc(o.name)}</td><td class="r num">${U.qty(o.qty)}</td>
            <td class="r"><input class="in num hs-q" data-sid="${U.esc(o.id)}" data-max="${o.qty}" value="${+o.split.toFixed(4)}" inputmode="decimal" style="width:96px;text-align:right"></td></tr>`).join('')}</tbody></table>
        ${r.owners.filter((o) => o.signal_in && o.control === 'active').map((o) => `<label class="hs-p"><input type="checkbox" class="hs-pause" data-sid="${U.esc(o.id)}" checked>
          Pause ${U.esc(o.name)} after booking: its signal still says hold ${U.esc(r.symbol)}, so it would buy it back at the next open</label>`).join('')}
        <div class="muted tiny hs-err" style="color:var(--err-fg)"></div>
        <div class="row" style="justify-content:flex-end"><button class="btn p hs-book" type="button" ${r.working ? 'disabled' : ''}>Book this sale</button></div></div>`;
    };
    box.innerHTML = `<section class="card hs-card"><div class="row sb" style="flex-wrap:wrap;gap:6px"><h2 class="h2">Sold outside the bot · ${d.rows.length}</h2><span class="muted small">Webull holds less than the bot's books</span></div>
      <div class="muted small" style="margin:2px 0 10px">Book each sale so the strategy's money is right and, with the pool on, goes back to the pool. This changes the bot's books only; nothing is sent to Webull. Tip: press <b>Pause all trading</b> first.</div>
      ${d.rows.map(sym).join('')}</section>`;
    box.querySelectorAll('.hs-sym').forEach((card) => {
      const r = d.rows[+card.dataset.i];
      const typed = card.querySelector('.hs-typed');
      card.querySelectorAll('input[type=radio]').forEach((x) => x.addEventListener('change', () => { typed.hidden = !!x.value && x.checked; }));
      card.querySelector('.hs-book').addEventListener('click', (e) => {
        const err = card.querySelector('.hs-err');
        err.textContent = '';
        const sel = card.querySelector('input[type=radio]:checked');
        const c = sel && sel.value ? r.found.find((f) => f.cid === sel.value) : null;
        const price = c ? c.avg : parseFloat(card.querySelector('.hs-px').value);
        const fee = c ? c.fee : parseFloat(card.querySelector('.hs-fee').value || '0');
        const splits = [...card.querySelectorAll('.hs-q')].map((x) => ({ id: x.dataset.sid, qty: parseFloat(x.value || '0') || 0, max: +x.dataset.max }));
        const tot = splits.reduce((a, x) => a + x.qty, 0);
        if (!(price > 0)) { err.textContent = 'Enter the average price of the sale.'; return; }
        if (!(fee >= 0)) { err.textContent = 'Enter the fee (0 if none).'; return; }
        if (tot <= 0) { err.textContent = 'Enter the shares sold for at least one strategy.'; return; }
        if (tot > r.missing + 1e-4) { err.textContent = `That is ${U.qty(tot)}; only ${U.qty(r.missing)} ${r.symbol} are missing at Webull.`; return; }
        const over = splits.find((x) => x.qty > x.max + 1e-6);
        if (over) { err.textContent = `${r.owners.find((o) => o.id === over.id).name} holds only ${U.qty(over.max)}.`; return; }
        const pause = [...card.querySelectorAll('.hs-pause:checked')].map((x) => x.dataset.sid);
        const lines = splits.filter((x) => x.qty > 0).map((x) => { const o = r.owners.find((y) => y.id === x.id);
          return `<div>${U.esc(o.name)} sold <b>${U.qty(x.qty)} ${U.esc(r.symbol)}</b> at ${U.usd(price)} = ${U.usd(x.qty * price)}</div>`; }).join('');
        U.confirm('Book this sale?', `${lines}<div style="margin-top:6px">Fee ${U.usd(fee)}${c ? ' (from Webull)' : ''}. Waiting orders of ${splits.filter((x) => x.qty > 0).length === 1 ? 'this strategy' : 'these strategies'} are cancelled; the next check makes new ones from the corrected books.
          ${pause.length ?  ' Paused after booking: ' + pause.map((s) => U.esc(r.owners.find((o) => o.id === s).name)).join(', ') + '.' : ''}
          With the pool on, a strategy that now holds nothing and whose signal is out gives its cash back to the pool at the next check. Orders history shows it as "by hand". Nothing is sent to Webull.</div>`)
          .then((yes) => {
            if (!yes) return;
            U.busy(e.target, async () => {
              try {
                const res = await U.api('/api/positions/hand?mode=' + mode, { body: { symbol: r.symbol, price, fee, splits: splits.map(({ id, qty }) => ({ id, qty })),
                  t: c ? c.t : card.querySelector('.hs-day').value, source: c ? { cid: c.cid, order_id: c.order_id } : null, pause } });
                U.toast(`Booked: SELL ${U.qty(res.booked.reduce((a, b) => a + b.qty, 0))} ${r.symbol} at ${U.usd(res.price)}`);
                await reload();
              } catch (x) { err.textContent = x.message; }
            });
          });
      });
    });
  }

  /* ---------------------------------------------------------------- positions */
  V.positions = async function (el) {
    const mode = U.mode();
    let handKey = '';
    async function load() {
      const d = await U.api('/api/positions?mode=' + mode);
      const bad = d.rows.filter((r) => r.status === 'missing');
      const oldHand = el.querySelector('#hand');
      const c = d.cash;
      const cashOk = c.outside == null || c.outside > -1;
      el.innerHTML = `<div class="page-head"><div><div class="eyebrow">Bot books vs ${U.modeLabel[mode]} account · checked ${d.checked_at ? U.time(d.checked_at) : '—'}</div><h1 class="h1">Positions</h1></div>
        <button class="btn p" id="rc">Reconcile now</button></div>
        ${d.account_error ? `<div class="note err">${U.esc(d.account_error)}</div>` : bad.length || !cashOk ? `<div class="note err"><b>${bad.length} symbol(s) differ from the account.</b> Buys in those symbols wait until you check. Did you sell something by hand in Webull?</div>`
          : `<div class="note ok fx"><b>All ${d.rows.length} symbols and cash match the account.</b><span>No action needed. A mismatch shows up in the nightly Health check and on LINE.</span></div>`}
        <div id="hand"></div>
        <section class="card flush"><div style="padding:14px 18px 4px"><h2 class="h2">Bot positions</h2></div><div class="tw"><table class="t"><thead><tr><th>Symbol</th><th class="r">Account shares</th><th class="r">Bot books</th><th>Owned by</th><th class="r">Price</th><th class="r">Value</th><th class="r">Difference</th><th>Status</th></tr></thead><tbody>
          ${d.rows.map((r) => `<tr><td><b class="num">${U.esc(r.symbol)}</b></td><td class="r num">${U.n(r.account, 0)}</td><td class="r num">${U.n(r.bot, 0)}</td>
            <td>${r.owners.map((o) => `<span class="pill" style="margin-right:4px">${U.dot(o.color)} ${U.esc(o.name.split(' · ')[0])} · ${U.qty(o.qty)}</span>`).join('')}</td>
            <td class="r num">${U.usd(r.price)}</td><td class="r num">${U.usd(r.value, 0)}</td><td class="r num">${r.diff == null ? '—' : U.n(r.diff, 0)}</td>
            <td>${U.pill(r.status === 'match' ? 'ok' : r.status === 'extra' ? 'info' : r.status === 'missing' ? 'err' : '', r.status === 'extra' ? 'extra = yours' : r.status)}</td></tr>`).join('') || '<tr><td colspan="8" class="empty">The bot holds nothing in this mode yet</td></tr>'}</tbody></table></div></section>
        <div class="grid" style="--min:380px">
          <section class="card"><h2 class="h2" style="margin-bottom:8px">Cash</h2>
            <div class="kv"><span class="muted">Account cash balance</span><span class="num">${U.usd(c.account)}</span></div>
            <div class="kv"><span class="muted">Cash inside strategies</span><span class="num">${U.usd(c.strategies)}</span></div>
            <div class="kv"><span class="muted">Bot unassigned</span><span class="num">${U.usd(c.unassigned)}</span></div>
            <div class="kv"><span class="muted">Not for the bot (free cash)</span><span class="num">${U.usd(c.outside)}</span></div>
            <div class="kv"><b>Bot's cash covered by the account</b><span class="num ${cashOk ? 'up' : 'dn'}">${cashOk ? 'yes ✓' : 'no ✗'}</span></div></section>
          <section class="card"><div class="row sb" style="margin-bottom:8px"><h2 class="h2">Not bot — your own holdings</h2>${U.pill('', 'never traded by the bot')}</div>
            ${d.not_bot.map((p) => `<div class="kv"><span class="num">${U.esc(p.symbol)} · ${U.qty(p.qty)} sh</span><span class="num">${U.usd(p.value)}</span></div>`).join('') || '<div class="muted small">None</div>'}
            <div class="muted small" style="margin-top:10px">Shares in the account beyond the bot's books (e.g. you bought QLD yourself) are yours and are never sold by the bot.</div></section>
        </div>`;
      el.querySelector('#rc').onclick = (e) => U.busy(e.target, load);
      const key = bad.map((r) => r.symbol + ':' + r.diff).join(',');          // the card keeps what you typed across the 1-minute refresh
      if (bad.length && oldHand && oldHand.innerHTML && key === handKey) el.querySelector('#hand').replaceWith(oldHand);
      else if (bad.length) hand(el.querySelector('#hand'), mode, load);
      handKey = key;
    }
    await load();
    return { cleanup: () => {}, refresh: () => load().catch(() => {}), every: 60000 };
  };
})();
