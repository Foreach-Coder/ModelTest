import {mountLocalRuntime} from '/common/portal/static/js/local-runtime.mjs';
import {requestJSON, loadConnections, connectionModels, inspectConnection} from '/common/portal/static/js/common.js';
import {runDubiasAutomatic, renderDubiasResult, renderDubiasFailure} from './dubias-core.mjs';

const root = document.querySelector('#dubias');
const $ = id => root.querySelector(`#${id}`);
const base = '/modules/dubias/api';
const local=mountLocalRuntime($('automatic'),requestJSON,{model:$('model'),models:$('model-list'),desktop:$('desktop')});
let prefs = null;
let mode = 'manual';
let busy = false;
let alive = true;
let context = null;
let challenges = [];
let bank = null;
let connections = [];

function request(url, body, method) {
  return requestJSON(url, {
    method: method || (body === undefined ? 'GET' : 'POST'),
    headers: {'Content-Type': 'application/json'},
    ...(body === undefined ? {} : {body: JSON.stringify(body)}),
  });
}

function showError(error) {
  $('error').textContent = error.message || String(error);
  if (error.errors?.length) {
    $('error').textContent = '';
    $('result').innerHTML = renderDubiasFailure(error);
    $('result').hidden = false;
  }
}

function setBusy(value) {
  busy = value;
  root.querySelectorAll('button,input,select,textarea').forEach(element => {
    element.disabled = value;
  });
}

async function perform(action, reportError = showError) {
  if (busy) return;
  setBusy(true);
  try {
    await action();
  } catch (error) {
    reportError(error);
  } finally {
    setBusy(false);
  }
}

function configuration() {
  return {
    ...(mode==='api'?{connection_id:$('connection').value}:{path:local.path}),
    model: mode === 'dsh' ? '' : $('model').value.trim(),
    reasoning_effort: mode === 'dsh' ? '' : $('effort').value.trim(),
    concurrency: Number($('concurrency').value),
    retries: mode === 'api' ? 0 : Number($('retries').value),
    timeout: Number($('timeout').value),
    stream: mode === 'api' && $('stream').value === 'true',
  };
}

function requirePreferences() {
  if (!prefs) throw Error('配置读取失败，请修复配置后刷新页面');
}

async function writePreferences(next) {
  // A failed initial read must never authorize replacing the original file.
  requirePreferences();
  await request(`${base}/preferences`, next, 'PUT');
  prefs = next;
}

async function savePreferences() {
  requirePreferences();
  const next = {...prefs, selected_mode: mode, modes: {...prefs.modes}};
  if (mode !== 'manual') next.modes[mode] = configuration();
  await writePreferences(next);
}

function showConnectionDefaults() {
  const connection = connections.find(item => item.id === $('connection').value);
  $('model').placeholder = connection?.defaults.model || '使用连接默认值';
  $('effort').placeholder = connection?.defaults.reasoning_effort || '使用连接默认值';
}

function createChallenge(challenge, index) {
  const box = document.createElement('section');
  box.className = 'challenge';
  const head = document.createElement('div');
  head.className = 'challenge-head';
  const title = document.createElement('h3');
  title.textContent = `挑战 ${index + 1} · ${challenge.expected_count} 个数字`;
  const copy = document.createElement('button');
  copy.className = 'button';
  copy.textContent = '复制';
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(challenge.prompt);
      copy.textContent = '已复制';
    } catch (error) {
      showError(error);
    }
  };
  head.append(title, copy);
  const prompt = document.createElement('pre');
  prompt.textContent = challenge.prompt;
  const answer = document.createElement('textarea');
  answer.maxLength = 200000;
  answer.placeholder = '粘贴模型回答';
  answer.setAttribute('aria-label', `挑战 ${index + 1} 回答`);
  box.append(head, prompt, answer);
  return box;
}

async function generateChallenges() {
  const data = await request(`${base}/challenges`);
  challenges = data.challenges;
  $('challenges').replaceChildren(...challenges.map(createChallenge));
  $('result').hidden = true;
}

function updateTimeoutLabel() {
  $('timeout-label').textContent = mode === 'api'
    ? ($('stream').value === 'true' ? '首字节超时（秒）' : '响应超时（秒）')
    : '每次超时（秒）';
}

async function switchMode(next) {
  mode = next;
  local.dispose();
  root.querySelectorAll('[data-mode]').forEach(button => {
    button.setAttribute('aria-pressed', String(button.dataset.mode === mode));
  });
  $('manual').hidden = mode !== 'manual';
  $('automatic').hidden = mode === 'manual';
  $('result').hidden = true;
  $('error').textContent = '';
  $('progress').textContent = '';
  $('connection-status').textContent = '';
  if (mode === 'manual') {
    if (!challenges.length) await generateChallenges();
    return;
  }
  const saved = prefs.modes[mode] || {};
  const efforts=mode==='codex'?['low','medium','high','xhigh']:['','none','minimal','low','medium','high','xhigh'];
  $('effort').replaceChildren(...efforts.map(value=>new Option(value || '连接默认',value)));
  $('model-list').hidden=true;
  const fields = [
    ['model', 'model', ''], ['effort', 'reasoning_effort', mode==='codex'?'low':''],
    ['concurrency', 'concurrency', mode === 'dsh' ? 1 : 3],
    ['retries', 'retries', 1], ['timeout', 'timeout', mode === 'dsh' ? 600 : 120],
    ['stream', 'stream', false],
  ];
  for (const [id, key, fallback] of fields) $(id).value = String(saved[key] ?? fallback);
  $('model-field').hidden = mode === 'dsh';
  $('effort-field').hidden = mode === 'dsh';
  $('desktop').hidden = mode !== 'dsh';
  $('retries-field').hidden = mode === 'api';
  $('stream-field').hidden = mode !== 'api';
  updateTimeoutLabel();
  $('api-connections').hidden=mode!=='api';
  await local.select(mode,saved.path || '',saved.model || '');
  if(mode==='api') {connections = await loadConnections($('connection'), {selected: saved.connection_id || '', type: mode}); showConnectionDefaults();}
}

async function refreshModels() {
  if(mode==='codex') return local.refresh();
  const {models} = await connectionModels($('connection').value);
  $('model-list').hidden=false;
  $('model-list').replaceChildren(new Option('选择模型',''),...models.map(model => {
    const option = document.createElement('option');
    option.value = model.id;
    option.label = model.label;
    return option;
  }));
}

async function inspectSelectedConnection() {
  const status = await inspectConnection($('connection').value);
  $('connection-status').textContent = status.available === false ? '连接不可用' : '连接检查完成';
  const details = document.createElement('details');
  const summary = document.createElement('summary');
  const pre = document.createElement('pre');
  summary.textContent = '检查详情';
  pre.textContent = JSON.stringify(status, null, 2);
  details.append(summary, pre);
  $('connection-status').append(details);
}

function collectManualOutputs() {
  const outputs = [...$('challenges').querySelectorAll('textarea')].map((answer, index) => ({
    text: answer.value, expected_count: challenges[index].expected_count,
  })).filter(answer => answer.text.trim());
  if (!outputs.length) throw Error('请粘贴至少一份回答');
  if (outputs.some(answer => answer.text.length > 200000 || answer.expected_count < 1 || answer.expected_count > 10000)) {
    throw Error('回答长度或数字数量超出范围');
  }
  return outputs;
}

function showProgress(progress) {
  const labels = {pending: '等待', working: '进行中', done: '完成', invalid: '无效', error: '调用失败'};
  const completed = progress.states.filter(state => ['done', 'invalid', 'error'].includes(state)).length;
  const states = progress.states.map((state, index) => `挑战 ${index + 1}：${labels[state]}`).join(' · ');
  $('progress').textContent = `已完成 ${completed}/3 · 有效回答 ${progress.outputs.length}/3 · ${states}`;
}

async function startTest() {
  $('error').textContent = '';
  $('result').hidden = true;
  await savePreferences();
  const result = mode === 'manual'
    ? await request(`${base}/analyze`, {outputs: collectManualOutputs()})
    : await runDubiasAutomatic({
      configuration: configuration(), transport: mode, request,
      isActive: () => alive, onContext: id => { context = id; }, onProgress: showProgress,
    });
  $('result').innerHTML = renderDubiasResult(result);
  $('result').hidden = false;
}

function renderBank() {
  if (!bank) return;
  const query = $('search').value.toLowerCase();
  const family = $('family').value;
  const rows = bank.models.filter(model => (!family || model.family === family)
    && [model.id, model.name, model.family, model.family_name].some(value => value.toLowerCase().includes(query)));
  $('bank-info').textContent = `${rows.length} 个匹配 · 共 ${bank.model_count} 个模型 · ${bank.bank_built_at || '—'}${bank.update_message ? ` · ${bank.update_message}` : ''}`;
  $('bank-rows').replaceChildren(...rows.map(model => {
    const row = document.createElement('tr');
    for (const value of [model.name, model.id, model.family_name]) {
      const cell = document.createElement('td');
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  }));
}

async function loadBank(update = false) {
  const previousInfo = $('bank-info').textContent;
  $('bank-info').textContent = update ? '更新中…' : '加载中…';
  $('bank-error').textContent = '';
  $('bank-details').hidden = true;
  $('bank-details').open = false;
  try {
    bank = await request(`${base}/bank${update ? '/update' : ''}`, update ? {} : undefined);
    const family = $('family').value;
    const families = new Map(bank.models.map(model => [model.family, model.family_name]));
    $('family').replaceChildren(new Option('全部家族', ''), ...Array.from(families, ([id, name]) => new Option(name, id)));
    $('family').value = family;
    renderBank();
  } catch (error) {
    $('bank-info').textContent = previousInfo;
    $('bank-error').textContent = update ? '更新失败' : '无法加载指纹库';
    $('bank-details').hidden = false;
    $('bank-details').querySelector('pre').textContent = error.message;
  }
}

async function showTab(button) {
  const isBank = button.dataset.tab === 'bank';
  root.querySelectorAll('[data-tab]').forEach(item => item.setAttribute('aria-pressed', String(item === button)));
  $('test-panel').hidden = isBank;
  $('bank-panel').hidden = !isBank;
  $('result').hidden = true;
  if (isBank && !bank) await loadBank();
}

async function saveSource() {
  requirePreferences();
  await writePreferences({...prefs, source: $('source').value.trim()});
  $('bank-error').textContent = '';
}

root.querySelectorAll('[data-mode]').forEach(button => {
  button.onclick = () => perform(async () => {
    await savePreferences();
    await switchMode(button.dataset.mode);
    await savePreferences();
  });
});
root.querySelectorAll('[data-tab]').forEach(button => {
  button.onclick = () => perform(() => showTab(button));
});
$('connection').onchange = showConnectionDefaults;
$('stream').onchange = updateTimeoutLabel;
$('models').onclick = () => perform(refreshModels);
$('inspect').onclick = () => perform(inspectSelectedConnection);
$('regenerate').onclick = () => perform(generateChallenges);
$('start').onclick = () => perform(startTest);
$('refresh-bank').onclick = () => perform(() => loadBank());
$('update-bank').onclick = () => perform(() => loadBank(true));
$('search').oninput = renderBank;
$('family').onchange = renderBank;
$('save-source').onclick = () => perform(saveSource, error => { $('bank-error').textContent = error.message; });

window.addEventListener('pagehide', () => {
  alive = false;
  local.dispose();
  if (context) fetch(`${base}/contexts/${context}`, {method: 'DELETE', keepalive: true}).catch(() => {});
});

perform(async () => {
  prefs = await request(`${base}/preferences`);
  $('source').value = prefs.source || '';
  await switchMode(prefs.selected_mode);
});


window.addEventListener('pageshow', event => {
  // Reload a restored document instead of reviving its old asynchronous workers.
  if (event.persisted) window.location.reload();
});
