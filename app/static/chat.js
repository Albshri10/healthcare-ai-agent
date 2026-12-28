import { $, icon, mark, t, loc, escapeHTML } from './ui.js';
import { explainExample, metrics, paint, reportHTML, scenarioHTML, showSources } from './report.js';

// Start with the reference years. Each verified result can move the example
// dates for its own metric, without querying the database on page load.
const years = {total_inpatients: 2024, total_workforce: 2024};
const examples = {
  compare: {
    icon: 'people', title: ['كوادر الرعاية الأولية','Primary care workforce'],
    get question() {
      const year = years.total_workforce;
      return [`قارن عدد موظفي مراكز الرعاية الأولية التابعة لوزارة الصحة في ${year} بتوقّع ${year + 1}.`,
        `Compare staffing at Ministry of Health primary care centers in ${year} with the ${year + 1} forecast.`];
    },
  },
  hospital: {
    icon: 'bed', title: ['التنويم في المملكة','Hospital inpatients'],
    get question() {
      const year = years.total_inpatients;
      return [`كيف تغيّر عدد المنوّمين في مستشفيات المملكة بين ${year - 1} و${year}؟`,
        `How did the number of inpatients in Saudi hospitals change from ${year - 1} to ${year}?`];
    },
  },
  outlook: {
    icon: 'forecast', title: ['توقّع التنويم','Inpatient forecast'],
    get question() {
      const year = years.total_inpatients;
      return [`كم يتوقع أن يبلغ عدد المنوّمين في مستشفيات المملكة عام ${year + 1}؟`,
        `Forecast the number of inpatients in Saudi hospitals for ${year + 1}.`];
    },
  },
  change: {
    icon: 'chart', title: ['التغيّر السنوي للكوادر','Annual workforce change'],
    get question() {
      const year = years.total_workforce;
      return [`كيف تغيّر عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة في ${year} مقارنة بعام ${year - 1}؟`,
        `How did staffing at Ministry of Health primary care centers change in ${year} compared with ${year - 1}?`];
    },
  },
  clarify: {
    icon: 'chat', title: ['تأكيد الجهة والسنة','Confirm scope and year'],
    get question() {
      const year = years.total_workforce;
      return [`كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية سنة ${year}؟`,
        `How many people worked at primary healthcare centers in ${year}?`];
    },
  },
  observed: {
    icon: 'info', title: ['العدد الفعلي','Observed count'],
    get question() {
      const year = years.total_inpatients;
      return [`كم بلغ عدد المنوّمين الفعلي في مستشفيات المملكة في ${year}؟`,
        `How many inpatients were recorded in Saudi hospitals in ${year}?`];
    },
  },
};

let active = null, context = null, observation = null, inFlight = null;
let night = false;
const turns = [];
const narrow = matchMedia('(max-width:900px)');

function draw(el) {
  const index = Number(el.closest('.report').dataset.report);
  paint(el, turns[index].answer.report, index);
}
const plots = new ResizeObserver(entries => {
  for (const {target} of entries) if (target.isConnected) draw(target);
});
function watch(el) {
  if (el) { draw(el); plots.observe(el); }
}

function label(id, text) {
  $(id).setAttribute('aria-label', text);
  $(id).title = text;
}
function navState() {
  const open = narrow.matches ? $('workspace').classList.contains('open-rail')
    : !$('workspace').classList.contains('compact');
  $('toggleRail').setAttribute('aria-expanded', String(open));
  $('shade').hidden = !narrow.matches || !open;
  $('rail').inert = !open;
  document.querySelector('main').inert = narrow.matches && open;
}
function closeRail() {
  $('workspace').classList.remove('open-rail');
  navState();
}
function setTheme() {
  document.documentElement.dataset.appearance = night ? 'dark' : 'light';
  $('theme').innerHTML = icon(night ? 'sun' : 'moon');
  label('theme', night ? t('الوضع الفاتح','Light mode') : t('الوضع الداكن','Dark mode'));
}
function nav() {
  const last = turns.at(-1)?.answer;
  $('rail').setAttribute('aria-label', t('الأسئلة','Questions'));
  $('newChat').innerHTML = icon('add') + t('محادثة جديدة','New chat');
  $('examplesLabel').textContent = t('أسئلة مقترحة','Suggested questions');
  $('examples').innerHTML = Object.entries(examples).map(([id, item]) =>
    `<button type="button" class="example" data-ask="${id}" aria-current="${id === active}"
      title="${loc(item.question)}" ${inFlight ? 'disabled' : ''}>${icon(item.icon)}<span>${loc(item.title)}</span></button>`
  ).join('');
  $('sources').innerHTML = icon('source') + `<span>${t('مصادر البيانات','Data sources')}
    <small>${t('التنويم وكوادر الرعاية الأولية','Hospital and staffing data')}</small></span>`;
  $('topTitle').textContent = active ? loc(examples[active].title)
    : last?.report ? loc(metrics[last.report.target].title)
    : turns.length ? t('تحليل البيانات الصحية','Healthcare analytics') : t('محادثة جديدة','New chat');
  $('modeLabel').textContent = t('محلي','Local');
  $('language').innerHTML = icon('globe') + t('English','العربية');
  $('language').lang = t('en','ar');
  label('language', t('Switch to English','التبديل إلى العربية'));
  $('toggleRail').innerHTML = icon(narrow.matches ? 'lines' : 'sidebar');
  $('toggleRail').style.transform = t('', 'scaleX(-1)');
  label('toggleRail', t('عرض قائمة الأسئلة أو إخفاؤها','Toggle questions'));
  $('closeRail').innerHTML = icon('close');
  label('closeRail', t('إغلاق القائمة','Close menu'));
  label('shade', t('إغلاق القائمة','Close menu'));
  $('closeSources').innerHTML = icon('close');
  label('closeSources', t('إغلاق','Close'));
  $('send').innerHTML = icon('send');
  label('send', t('إرسال','Send'));
  $('send').disabled = $('ideas').disabled = Boolean(inFlight);
  $('question').placeholder = context ? t('اكتب ردّك أو صحّح السنة…','Reply or correct the year…')
    : t('اكتب سؤالك هنا…','Ask a question…');
  $('question').setAttribute('aria-label', t('سؤالك','Your question'));
  $('ideas').innerHTML = icon('bulb');
  label('ideas', t('استعرض أمثلة للأسئلة','Browse sample questions'));
  $('disclosure').textContent = t('اسأل بالعربية أو الإنجليزية عن بيانات سنوية مجمّعة. تجنّب إدخال بيانات شخصية.',
    'Ask in Arabic or English about annual totals. Keep personal information out of the chat.');
  setTheme();
  navState();
}

function welcome() {
  const cards = ['compare','hospital','outlook','clarify'].map(key =>
    `<button type="button" class="choice" data-ask="${key}">${icon(examples[key].icon)}
      <span>${loc(examples[key].question)}</span></button>`);
  return `<div class="welcome">${mark}
    <h1>${t('وش تبي تعرف عن البيانات الصحية؟','What would you like to explore?')}</h1>
    <p>${t('اكتب سؤالك عن التنويم أو كوادر الرعاية الأولية، أو اختر سؤالًا للبدء.',
      'Ask about hospital inpatients or primary care staff, or choose a question to start.')}</p>
    <div class="choices">${cards.join('')}</div></div>`;
}

function quickReplies(followUp) {
  const options = [];
  if (followUp.confirm) {
    options.push(t('إيه بالضبط', 'Yes, exactly'));
    if (followUp.year > 1000) {
      const year = followUp.year - 1;
      options.push(t(`إيه بس أقصد ${year}`, `Yes, but I meant ${year}`));
    }
  }
  options.push(t('إلغاء','Cancel'));
  return `<div class="quickrow">${options.map(v =>
    `<button type="button" class="quick" data-reply>${escapeHTML(v)}</button>`).join('')}</div>`;
}

function failure(code) {
  switch (code) {
    case 'local_model':
      return t('تعذّر الاتصال بالنموذج المحلي. تأكد من تشغيل خادم LM Studio وتحميل Qwen ثم أعد المحاولة.',
        'The local model is unavailable. Start the LM Studio server, load Qwen and try again.');
    case 'data_source':
      return t('تعذّر الوصول إلى مصدر البيانات. تحقّق من تشغيل Ubuntu واتصال قاعدة البيانات.',
        'The data source is unavailable. Check Ubuntu and the database connection.');
    case 'expired_context':
      return t('انتهت صلاحية سؤال التوضيح. أعد كتابة سؤالك كاملًا.',
        'This clarification has expired. Please ask the full question again.');
    case 'invalid_input':
      return t('اكتب سؤالًا من ١ إلى ٦٠٠ حرف.', 'Enter a question of 1 to 600 characters.');
    case 'timeout':
      return t('استغرق الطلب وقتًا طويلًا. تحقّق من الخدمات المحلية ثم أعد السؤال.',
        'The request timed out. Check the local services and ask again.');
    case 'offline':
      return t('تعذّر الوصول إلى تطبيق المحادثة. تأكد من تشغيل خادم التطبيق المحلي.',
        'Cannot reach the chat application. Check that the local web server is running.');
    default:
      return t('تعذّرت معالجة الطلب. أعد المحاولة بسؤال كامل.',
        'The request could not be completed. Please try a full question.');
  }
}

function answerHTML(turn, index) {
  const a = turn.answer;
  if (!a) return `<p class="explanation progress">${t('جاري تحليل سؤالك…','Analyzing your question…')}</p>`;
  const latest = index === turns.length - 1;
  const language = a.language === 'ar' ? 'ar' : 'en';
  const dir = language === 'ar' ? 'rtl' : 'ltr';
  const inUI = a.error && (!a.text || a.error === 'local_model' || a.error === 'data_source');
  let text = inUI ? failure(a.error) : a.text;
  // The evidence card already shows the same sources. Keep the agent's
  // qualification and forecast limitations visible in the original language.
  if (a.report) text = text.replace(/\n(?:البيانات من |Data from )[^\n]+$/, '');
  const languageAttrs = inUI ? '' : `lang="${language}" dir="${dir}"`;
  let html = `<p class="explanation ${a.error ? 'failure' : ''}" ${languageAttrs}>${escapeHTML(text)}</p>`;
  if (a.report) html += reportHTML(turn, index);
  if (a.status === 'scenario' && a.scenario) html += scenarioHTML(a.scenario);
  if (latest && a.follow_up && context) html += quickReplies(a.follow_up);
  if (latest && observation) {
    const follow = [];
    if (['observed', 'explained'].includes(a.status)) {
      follow.push(t('وش سبب التغيّر؟', 'What caused the change?'));
    }
    if (['observed', 'explained', 'explained_change'].includes(a.status)) {
      follow.push(t('وش تنصح أراجع؟', 'What should I review?'));
    }
    const draft = (direction, label) =>
      `<button type="button" class="quick" data-scenario="${direction}">${label}</button>`;
    html += `<div class="quickrow">${follow.map(label =>
      `<button type="button" class="quick" data-reply>${escapeHTML(label)}</button>`).join('')}
      ${draft('up', t('ماذا لو زاد العدد؟', 'What if it increased?'))}
      ${draft('down', t('ماذا لو انخفض؟', 'What if it decreased?'))}</div>`;
  }
  if (latest && a.error) {
    html += `<div class="quickrow"><button type="button" class="quick" data-edit>
      ${t('تعديل السؤال','Edit question')}</button></div>`;
  }
  return html;
}

function turnHTML(turn, index) {
  const credit = turn.answer?.generated
    ? `<span>${t('صاغه Qwen','Written by Qwen')}</span>` : '';
  return `<section class="turn">
    <div class="ask" dir="auto">${escapeHTML(turn.input)}</div>
    <div class="answer">${mark}<div class="answer-text">
      <div class="agent-name">${t('مساعد التحليل','Analytics assistant')}${credit}</div>
      ${answerHTML(turn, index)}
    </div></div></section>`;
}

function refresh(scroll = false) {
  hidePicker();
  plots.disconnect();
  nav();
  const last = turns.at(-1)?.answer;
  const ids = last?.report && !inFlight
    ? (last.report.target === 'total_workforce' ? ['change','outlook','hospital'] : ['outlook','change','compare'])
    : [];
  $('suggestions').innerHTML = ids.filter(key => key !== active).map(key =>
    `<button type="button" data-ask="${key}" title="${loc(examples[key].question)}">
      ${icon(examples[key].icon)}${loc(examples[key].title)}</button>`).join('');
  $('messages').innerHTML = turns.length ? turns.map(turnHTML).join('') : welcome();
  document.querySelectorAll('.plot').forEach(watch);
  const thread = $('thread');
  if (scroll && turns.length) {
    const block = $('messages').lastElementChild;
    const top = block.getBoundingClientRect().top - thread.getBoundingClientRect().top + thread.scrollTop;
    thread.scrollTop = block.offsetHeight > thread.clientHeight - 28 ? top - 12 : thread.scrollHeight;
  } else if (!turns.length) thread.scrollTop = 0;
}

function post(path, body, signal) {
  return fetch('/api/' + path, {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify(body), cache: 'no-store', signal,
  });
}

async function ask(input, example = null) {
  if (inFlight) return;
  const question = input.trim();
  if (!question) { $('question').focus(); return; }
  if (question === '/reset') { reset(); return; }
  const controller = new AbortController();
  const turn = {input: question, view:'plot', answer:null};
  // Only send the server's single-use handle, never chart values or old text.
  const body = {question, context, reference: observation};
  context = observation = null;
  active = example;
  inFlight = controller;
  turns.push(turn);
  if (example === null) $('question').value = '';
  closeRail();
  refresh(true);
  const timeout = setTimeout(() => controller.abort(), 90000);
  try {
    const response = await post('chat', body, controller.signal);
    const data = await response.json();
    if (inFlight !== controller) return;
    if (response.ok && typeof data.text === 'string') {
      if (data.report?.history_end_year) {
        years[data.report.target] = data.report.history_end_year;
      }
      if (data.status === 'explained') {
        // Only consecutive definitions can carry the previous card forward.
        const previous = turns.at(-2);
        turn.reference = previous?.answer?.report ?? previous?.reference;
        const illustration = explainExample(data.topic, data.language, turn.reference);
        if (illustration) data.text += '\n' + illustration;
      }
      context = data.context;
      observation = data.reference ?? null;
      turn.answer = data;
    } else {
      turn.answer = {error:data.error || 'internal', text:data.text, language:data.language};
    }
  } catch {
    turn.answer = {error: controller.signal.aborted ? 'timeout' : 'offline'};
  } finally {
    clearTimeout(timeout);
    if (inFlight === controller) {
      inFlight = null;
      refresh(true);
    }
  }
}

function reset() {
  const previous = context ?? observation;
  inFlight?.abort();
  inFlight = context = observation = active = null;
  turns.length = 0;
  $('question').value = '';
  closeRail();
  refresh();
  $('question').focus();
  // Discard the handle locally even if the server went away. It also expires.
  if (previous) post('reset', {context:previous}).catch(() => {});
}

function hidePicker() {
  $('picker').hidden = true;
  $('ideas').setAttribute('aria-expanded', 'false');
}
function showPicker() {
  $('picker').innerHTML = `<p>${t('اختر سؤالًا لتعديله قبل الإرسال','Choose a question to edit before sending')}</p>` +
    Object.entries(examples).map(([key, item]) =>
      `<button class="option" type="button" data-edit="${key}">${icon(item.icon)}
        <span>${loc(item.question)}</span></button>`).join('');
  $('picker').hidden = false;
  $('ideas').setAttribute('aria-expanded', 'true');
}

$('language').onclick = () => {
  const root = document.documentElement;
  root.dir = t('ltr','rtl');
  root.lang = t('en','ar');
  refresh(true);
};
$('theme').onclick = () => { night = !night; setTheme(); };
$('newChat').onclick = reset;
$('toggleRail').onclick = () => {
  $('workspace').classList.toggle(narrow.matches ? 'open-rail' : 'compact');
  navState();
  if (narrow.matches) $('closeRail').focus();
};
narrow.addEventListener('change', () => { closeRail(); nav(); });
$('shade').onclick = $('closeRail').onclick = () => { closeRail(); $('toggleRail').focus(); };
$('sources').onclick = () => showSources(turns);
$('closeSources').onclick = () => $('sourceDialog').close();
$('sourceDialog').onclick = e => { if (e.target === $('sourceDialog')) $('sourceDialog').close(); };
$('ideas').onclick = () => { if ($('picker').hidden) showPicker(); else hidePicker(); };
$('question').oninput = hidePicker;
$('question').onkeydown = e => {
  if (e.key === 'ArrowDown' && !$('picker').hidden) {
    e.preventDefault();
    $('picker').querySelector('button')?.focus();
  }
};
$('composer').onsubmit = e => { e.preventDefault(); ask($('question').value); };
document.addEventListener('click', e => {
  const button = e.target.closest('button');
  if (!e.target.closest('#composer')) hidePicker();
  if (!button) return;
  const data = button.dataset;
  if (data.ask) ask(loc(examples[data.ask].question), data.ask);
  else if ('reply' in data) ask(button.textContent);
  else if (data.scenario && observation && !inFlight) {
    const input = $('question');
    input.value = data.scenario === 'up'
      ? t('ماذا لو زاد العدد 5%؟', 'What if it increased by 5%?')
      : t('ماذا لو انخفض العدد 5%؟', 'What if it decreased by 5%?');
    const start = input.value.indexOf('5');
    input.focus();
    input.setSelectionRange(start, start + 1);
  } else if ('edit' in data) {
    $('question').value = data.edit ? loc(examples[data.edit].question) : turns.at(-1).input;
    hidePicker();
    $('question').focus();
  } else if (data.source) showSources(turns, Number(data.source));
  else if (data.view) {
    const figure = button.closest('.report');
    const index = Number(figure.dataset.report);
    if (turns[index].view === data.view) return;
    turns[index].view = data.view;
    const y = figure.getBoundingClientRect().top;
    const plot = figure.querySelector('.plot');
    if (plot) plots.unobserve(plot);
    const temp = document.createElement('template');
    temp.innerHTML = reportHTML(turns[index], index);
    const next = temp.content.firstElementChild;
    figure.replaceWith(next);
    watch(next.querySelector('.plot'));
    $('thread').scrollTop += next.getBoundingClientRect().top - y;
    next.querySelector('[aria-pressed=true]').focus({preventScroll:true});
  }
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape' || $('sourceDialog').open) return;
  if (!$('picker').hidden) { hidePicker(); $('question').focus(); }
  else if ($('workspace').classList.contains('open-rail')) { closeRail(); $('toggleRail').focus(); }
});
$('waves').innerHTML = Array.from({length:23}, (_, i) =>
  `<path d="M -8 ${75+2.9*i} C 66 ${87+3.3*i}, 91 ${5+2*i}, 168 ${56+3.3*i}
    S 263 ${112-4.8*i}, 308 ${57-2.2*i}" fill="none" stroke="currentColor"
    stroke-opacity="${0.10+0.009*i}" stroke-width=".8"/>`).join('');
refresh();
