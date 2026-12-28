import { $, icon, t, loc, number, fmt, escapeHTML } from './ui.js';

export const metrics = {
  total_workforce: {
    title: ['العاملون في مراكز الرعاية الأولية', 'Primary care workforce'],
    scope: ['يشمل العدد موظفي مراكز الرعاية الصحية الأولية التابعة لوزارة الصحة فقط.',
      'Staff at primary care centers operated by the Ministry of Health.'],
  },
  total_inpatients: {
    title: ['المنوّمون في مستشفيات المملكة', 'Hospital inpatients'],
    scope: ['يشمل العدد المنوّمين في مستشفيات المملكة بجميع القطاعات الصحية.',
      'Hospital inpatients across all health sectors in Saudi Arabia.'],
  },
};

const kind = p => p.kind === 'forecast' ? t('تقديري','Forecast') : t('فعلي','Actual');
const count = p => p.value > 0 && p.value < 1 ? '&lt;1' : escapeHTML(p.display ?? fmt(p.value));

export function explainExample(topic, language, report) {
  if (!report?.points?.length || !Object.hasOwn(metrics, report.target)) return '';
  const ar = language === 'ar';
  const staff = report.target === 'total_workforce';
  const metric = staff
    ? (ar ? 'عدد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة' : 'staff at Ministry of Health primary care centers')
    : (ar ? 'عدد المنوّمين في مستشفيات المملكة بجميع القطاعات الصحية' : 'inpatients across all health sectors in Saudi hospitals');
  const observed = report.points.findLast(p => p.kind === 'actual');
  const estimate = report.points.findLast(p => p.kind === 'forecast');
  const lines = [];
  if (observed && (topic === 'actual' || topic === 'actual_vs_forecast')) {
    lines.push(ar
      ? `في نتيجتك، بلغ ${metric} ${observed.display} عام ${observed.year}.`
      : `Your result shows ${observed.display} ${metric} in ${observed.year}.`);
  }
  if (estimate && (topic === 'forecast' || topic === 'actual_vs_forecast')) {
    const size = estimate.value > 0 && estimate.value < 1
      ? (ar ? 'أقل من واحد' : 'less than one')
      : (ar ? `نحو ${estimate.display}` : `about ${estimate.display}`);
    lines.push(ar
      ? `توقّع النموذج أن يبلغ ${metric} ${size} عام ${estimate.year}.`
      : `The model estimated ${size} ${metric} for ${estimate.year}.`);
  }
  return lines.join(' ');
}

export function showSources(turns, index) {
  const answer = turns[index]?.answer;
  const current = answer?.report;
  $('dialogHeading').textContent = current
    ? t('المصدر وطريقة الحساب', 'Source and calculation')
    : t('مصادر البيانات', 'Data sources');

  const keys = current ? [current.target] : Object.keys(metrics);
  $('sourceContent').innerHTML = keys.map(key => {
    const m = metrics[key];
    const report = current ?? turns.findLast(x => x.answer?.report?.target === key)?.answer.report;
    const files = report?.sources.map(name => `<code dir="ltr">${escapeHTML(name)}</code>`).join(' · ');
    const notes = [];
    if (!report) {
      notes.push(t('يظهر اسم ملف المصدر بعد استرجاع الأرقام.', 'Source filenames appear after a successful query.'));
    } else {
      const years = report.points.filter(p => p.kind === 'actual').map(p => p.year);
      notes.push(t('السنوات الفعلية في الرسم', 'Observed years in the chart') + ' · ' + number(years.join(', ')));
    }
    if (current) {
      if (current.method) {
        notes.push(t('نموذج التوقع', 'Forecast model') + ' · <code dir="ltr">' + escapeHTML(current.method) + '</code>');
      }
      if (current.comparison) {
        notes.push(t('يستخدم المؤشر نسبة التغيّر عن سنة الأساس قبل تقريب الأعداد.',
          'The agent reports change relative to the baseline before display rounding.'));
      }
      notes.push(answer.model
        ? t('فَهِم السؤال باستخدام ', 'Question interpreted by ') + `<code dir="ltr">${escapeHTML(answer.model)}</code>`
        : t('اكتمل السؤال بالرد على طلب التوضيح.', 'This answer completes a pending question.'));
    }
    return `<article class="detail"><h3>${loc(m.title)}</h3>${files ?? ''}
      <p>${loc(m.scope)}</p>${notes.map(text => `<p>${text}</p>`).join('')}</article>`;
  }).join('');
  $('sourceDialog').showModal();
}

function statistic(p, earlier) {
  const css = p.kind === 'forecast' ? 'estimate' : earlier ? 'previous' : '';
  return `<div class="stat"><dt class="${css}">${kind(p)} ${p.year}</dt>
    <dd class="num">${number(count(p))}</dd></div>`;
}

function difference(report) {
  const value = report.change_pct;
  const label = report.method ? t('التغيّر المتوقع','Projected change') : t('التغيّر السنوي','Annual change');
  if (value == null) {
    return `<div class="stat"><dt>${label}</dt><dd>${t('غير متاح','N/A')}</dd></div>`;
  }
  const sign = value < 0 ? '−' : value > 0 ? '+' : '';
  const trend = value === 0 ? '' : icon(value < 0 ? 'fall' : 'trend');
  const rate = escapeHTML(report.display_pct);
  return `<div class="stat"><dt>${label}</dt><dd>
    <span class="rate ${value < 0 ? 'down' : ''}">${trend}${sign}${rate}</span></dd></div>`;
}

function table(points, title) {
  const rows = points.map(p => `<tr class="${p.kind === 'forecast' ? 'is-estimate' : ''}">
    <td>${p.year}</td><td>${kind(p)}</td><td>${number(count(p))}</td></tr>`);
  return `<table class="report-table" aria-label="${title}"><thead><tr>
    <th>${t('السنة','Year')}</th><th>${t('النوع','Type')}</th><th>${t('العدد','Count')}</th>
    </tr></thead><tbody>${rows.join('')}</tbody></table>`;
}

// A zero-based comparison, independent of historical plots and forecast labels.
export function scenarioHTML(s) {
  // For counts outside JS integer precision, keep only the exact server text.
  if (![s.actual, s.value, s.difference, s.basis_points].every(Number.isSafeInteger)) return '';
  const size = Math.max(1, s.actual, s.value);
  const signed = (value, display) =>
    number((value < 0 ? '−' : value > 0 ? '+' : '') + escapeHTML(display));
  function bar(label, value) {
    const width = 100 * value / size;
    return `<div class="scenario-row"><dt>${label}</dt><dd>${number(fmt(value))}</dd>
      <dd aria-hidden="true"><svg width="100%" height="8" focusable="false">
        <rect width="${width}%" height="8" rx="4" fill="currentColor"/></svg></dd></div>`;
  }
  const rate = signed(s.basis_points, s.percent);
  const delta = signed(s.difference, fmt(Math.abs(s.difference)));
  return `<figure class="scenario">
    <figcaption><strong>${t('ماذا لو؟','What if?')}</strong>
      <span>${t('الفرق عن الفعلي','Difference from actual')} ${delta}</span></figcaption>
    <dl>${bar(t('فعلي','Actual') + ' ' + number(escapeHTML(s.year)), s.actual)}
      ${bar(t('افتراضي','Hypothetical') + ' ' + rate, s.value)}</dl>
  </figure>`;
}

export function reportHTML(turn, index) {
  const r = turn.answer.report;
  const title = loc(metrics[r.target].title);
  const last = r.points.at(-1);
  const controls = [['plot', 'chart', t('رسم','Chart')], ['table', 'table', t('جدول','Table')]]
    .map(([view, image, label]) => `<button type="button" data-view="${view}" aria-label="${label}"
        aria-pressed="${view === turn.view}">${icon(image)}<span>${label}</span></button>`).join('');
  const source = escapeHTML(r.sources.join(', '));
  const stats = (r.comparison ? statistic(r.points.at(-2), last.kind === 'actual') : '')
    + statistic(last, false) + (r.comparison ? difference(r) : '');
  const info = r.method ? t('طريقة التقدير','Forecast method') : t('تفاصيل المؤشر','Details');
  return `<figure class="report" data-report="${index}">
    <div class="report-head"><figcaption class="report-title">${title}</figcaption>
    <div class="switcher" role="group" aria-label="${t('طريقة العرض','Display')}">${controls}</div></div>
    <dl class="stats">${stats}</dl>
    ${turn.view === 'table' ? table(r.points, title) : '<div class="plot"></div>'}
    <div class="report-footer">
      <button class="source-link" data-source="${index}" type="button">${icon('file')}<bdi dir="ltr">${source}</bdi></button>
      <button class="method" type="button" data-source="${index}">${icon('info')}${info}</button>
    </div>
  </figure>`;
}

function scale(points, height) {
  const values = points.map(p => p.value);
  const min = Math.min(...values), max = Math.max(...values);
  const span = Math.max(max - min, max * 0.04, 4);
  const base = 10 ** Math.floor(Math.log10(span / 4));
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map(n => n * base)
    .find(s => s * 4 >= span && s >= 1);
  const low = Math.max(0, Math.floor((min - (max === min ? span / 2 : 0)) / step) * step);
  const divisions = Math.max(4, Math.ceil((max - low) / step));
  const bottom = height - 29;
  return {
    bottom,
    y: v => bottom - (v - low) * (bottom - 28) / (divisions * step),
    ticks: Array.from({length: divisions + 1}, (_, i) => low + i * step),
  };
}

export function paint(el, report, id) {
  const points = report.points;
  const w = Math.round(el.clientWidth), h = Math.round(el.clientHeight);
  if (w < 130 || h < 92) return;
  const {bottom, y, ticks} = scale(points, h);
  const compact = w < 420;
  const tick = v => {
    if (v >= 1000000) return Number((v / 1000000).toFixed(2)) + 'M';
    if (v >= 1000 && compact) return Number((v / 1000).toFixed(2)) + 'k';
    return fmt(v);
  };
  const tickLabels = ticks.map(tick);
  const unique = new Set(tickLabels).size === ticks.length;
  const labels = unique ? tickLabels : ticks.map(v => String(v));
  const left = Math.max(...labels.map(label => label.length)) * 7.5 + 14;
  const right = w - (compact ? 20 : 40);
  const start = points[0].year, end = points.at(-1).year;
  const dx = (right - left) / Math.max(1, end - start);
  const x = p => points.length === 1 ? (left + right) / 2 : left + (p.year - start) * dx;
  const title = loc(metrics[report.target].title);
  const desc = p => `${p.year}, ${count(p)}, ${kind(p)}`;
  const curve = 'var(--curve)', amber = 'var(--amber)';
  let svg = `<svg viewBox="0 0 ${w} ${h}" role="group" aria-label="${title}">
    <defs><linearGradient id="fill${id}" x1="0" y1="0" x2="0" y2="1">
    <stop stop-color="${curve}" stop-opacity=".17"/>
    <stop offset="1" stop-color="${curve}" stop-opacity=".005"/></linearGradient></defs>`;
  ticks.forEach((v, i) => {
    svg += `<path d="M${left} ${y(v)} H${right}" stroke="var(--line)" stroke-dasharray="3 4"/>
      <text x="${left - 8}" y="${y(v) + 4}" text-anchor="end">${labels[i]}</text>`;
  });

  // Leave missing years unconnected. Only a real forecast gets a dashed segment.
  points.forEach((p, i) => {
    const prev = points[i - 1];
    if (!prev || p.year !== prev.year + 1) return;
    const path = `M${x(prev)} ${y(prev.value)} L${x(p)} ${y(p.value)}`;
    const predicted = p.kind === 'forecast';
    svg += `<path d="${path} V${bottom} H${x(prev)}Z" fill="${predicted ? amber : 'url(#fill' + id + ')'}" opacity="${predicted ? '.08' : '1'}"/>
      <path d="${path}" fill="none" stroke="${predicted ? amber : curve}" stroke-width="2.7"
        stroke-linecap="round" stroke-dasharray="${predicted ? '6 6' : 'none'}"/>`;
  });
  let lastLabel = -Infinity;
  const peak = Math.max(...points.filter(p => p.kind === 'actual').map(p => p.value));
  const lastX = x(points.at(-1));
  points.forEach((p, i) => {
    const px = x(p), py = y(p.value), forecast = p.kind === 'forecast';
    const color = forecast ? amber : curve, last = i === points.length - 1;
    if (last || (px - lastLabel > 39 && lastX - px > 39)) {
      svg += `<text x="${px}" y="${h - 6}" text-anchor="middle" class="${forecast ? 'axis-estimate' : ''}">${p.year}</text>`;
      lastLabel = px;
    }
    if (last || (report.comparison && i === points.length - 2)) {
      svg += `<circle cx="${px}" cy="${py}" r="10" fill="${color}" opacity=".14"/>`;
    }
    svg += `<circle cx="${px}" cy="${py}" r="${last ? 5 : 3.8}" fill="${last ? color : 'var(--white)'}"
      stroke="${last ? 'var(--white)' : color}" stroke-width="2"/>`;
    if (last || (!compact && p.value === peak && lastX - px > 95 && dx > 88)) {
      svg += `<text x="${Math.min(px, w - 42)}" y="${py - 14}" text-anchor="middle"
        class="label-value ${forecast ? 'axis-estimate' : ''}">${count(p)}</text>`;
    }
  });
  points.forEach((p, i) => {
    const near = i ? (x(points[i-1]) + x(p)) / 2 : left - 10;
    const far = points[i+1] ? (x(p) + x(points[i+1])) / 2 : right + 10;
    svg += `<rect class="plot-point" data-i="${i}" role="button" tabindex="0"
      aria-label="${desc(p)}" x="${near}" y="0" width="${far - near}" height="${h}"/>`;
  });
  el.innerHTML = svg + '</svg><div class="hoverbox" hidden></div>';
  const tip = el.querySelector('.hoverbox');
  for (const node of el.querySelectorAll('[data-i]')) {
    const p = points[Number(node.dataset.i)];
    const show = () => {
      tip.hidden = false;
      tip.dir = t('rtl','ltr');
      tip.innerHTML = `${p.year} · ${kind(p)}<strong>${number(count(p))}</strong>`;
      tip.style.left = Math.max(0, Math.min(w - tip.offsetWidth, x(p) - tip.offsetWidth / 2)) + 'px';
      const yy = y(p.value);
      tip.style.top = (yy > tip.offsetHeight + 12 ? yy - tip.offsetHeight - 12 :
        Math.min(h - tip.offsetHeight, yy + 12)) + 'px';
    };
    node.onpointerenter = node.onfocus = node.onclick = show;
    node.onblur = () => { tip.hidden = true; };
    node.onkeydown = e => {
      if (['Enter',' '].includes(e.key)) { e.preventDefault(); show(); }
      if (e.key === 'Escape') tip.hidden = true;
    };
  }
  el.onpointerleave = () => { tip.hidden = true; };
}
