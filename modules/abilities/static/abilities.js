import {mountLocalRuntime} from '/common/portal/static/js/local-runtime.mjs';
import {requestJSON, loadConnections, connectionModels} from '/common/portal/static/js/common.js';
import {runAbilityBatch, summarizeAbilityResults, validateAbilitySettings, supportedConnections, displayMetric} from './abilities-core.mjs';

const root = document.querySelector('#abilities-page');
const el = name => root.querySelector(`#abilities-${name}`);
const api = (path, method = 'GET', value) => requestJSON(`/modules/abilities/api/${path}`, {
  method, ...(value === undefined ? {} : {body: JSON.stringify(value)}),
});
const labels = {pending: '等待', running: '执行中', correct: '正确', incorrect: '错误', ungraded: '无法判分', timeout: '超时', grading_error: '判题失败', error: '调用失败', not_run: '未执行'};
const modes = {api: 'API', codex: 'Codex', dsh: 'DeepSeek Harness'};
const local = mountLocalRuntime(el("settings"),requestJSON,{model:el("model"),models:el("models"),desktop:el("desktop")});
let preferences;
let mode = 'api';
let records = [];
let running = false;
let stop = false;
let contextId = null;
let disposed = false;
let selectionVersion = 0;
let modeVersion = 0;
let preferencesReady = false;
let factories = [];
let factoryId = '';
let fields = [];
let question = null;
let questionVersion = 0;

function releasePreview(id) {
  if (!id) return;
  return fetch(`/modules/abilities/api/questions/${encodeURIComponent(id)}`, {method: 'DELETE', keepalive: true}).catch(() => {});
}

function factoryOptions() {
  return Object.fromEntries(fields.map(({descriptor, input}) => [descriptor.name,
    descriptor.type === 'integer' ? (input.value === '' ? null : Number(input.value)) : input.value]));
}

function rememberFactory() {
  if (preferences && factoryId) preferences.factory_options[factoryId] = factoryOptions();
}

function updateFieldVisibility() {
  const values = factoryOptions();
  fields.forEach(({descriptor, input, label}) => {
    label.hidden = !Object.entries(descriptor.visible_when || {}).every(([key, value]) => values[key] === value);
    input.disabled = label.hidden;
  });
}

function renderFactory() {
  fields = [];
  el('parameters').replaceChildren();
  const selected = factories.find(factory => factory.id === factoryId);
  const values = preferences.factory_options[factoryId] || {};
  for (const descriptor of selected?.parameters || []) {
    const label = document.createElement('label');
    label.className = 'field';
    const title = document.createElement('span');
    title.textContent = descriptor.label;
    const input = document.createElement(descriptor.type === 'select' ? 'select' : 'input');
    input.id = `abilities-param-${descriptor.name}`;
    if (descriptor.type === 'select') {
      input.replaceChildren(...descriptor.options.map(option => new Option(option.label, option.value)));
    } else {
      input.type = 'number'; input.step = '1';
      input.min = descriptor.min; input.max = descriptor.max;
      input.required = descriptor.required === true;
    }
    input.value = values[descriptor.name] ?? descriptor.default ?? '';
    input.addEventListener('change', () => {
      if (running || disposed) return;
      rememberFactory(); updateFieldVisibility();
      return refreshQuestion();
    });
    label.append(title, input);
    fields.push({descriptor, input, label});
    el('parameters').append(label);
  }
  updateFieldVisibility();
}

function questionMetadata(value) {
  const factory = factories.find(item => item.id === value.factory_id);
  const parameters = Object.entries(value.parameters || {}).map(([key, entry]) => {
    const descriptor = factory?.parameters.find(item => item.name === key);
    const label = descriptor?.label || key;
    const shown = descriptor?.options?.find(option => option.value === entry)?.label ?? displayMetric(entry);
    return `${label}：${shown}`;
  });
  return [value.title, value.version ? `版本 ${value.version}` : '', ...parameters].filter(Boolean).join(' · ');
}

async function refreshQuestion() {
  if (running || disposed || !preferencesReady) return;
  const version = ++questionVersion;
  releasePreview(question?.question_id);
  question = null;
  el('question').textContent = '';
  el('question-meta').textContent = '正在选题…';
  el('start').disabled = true;
  showError(null);
  rememberFactory();
  try {
    const created = await api('questions', 'POST', {factory_id: factoryId, params: factoryOptions()});
    if (version !== questionVersion || disposed) {releasePreview(created.question_id); return;}
    question = created;
    el('question').textContent = created.prompt;
    el('question-meta').textContent = questionMetadata(created);
  } catch (error) {
    if (version === questionVersion && !disposed) {showError(error); el('question-meta').textContent = '选题失败';}
  } finally {
    if (version === questionVersion && !disposed) el('start').disabled = running || !preferencesReady || !question;
  }
}


function showError(error) {
  el('error').hidden = !error;
  el('error').querySelector('p').textContent = '操作失败';
  el('error').querySelector('pre').textContent = error?.message || String(error || '');
}

function optionsFromForm() {
  const options = {...(mode==='api'?{connection_id:el('connection').value}:{path:local.path}), rounds: Number(el('rounds').value), timeout: Number(el('timeout').value)};
  if (el('model').value.trim()) options.model = el('model').value.trim();
  if (mode !== 'dsh') {
    if (el('effort').value !== '__default') options.reasoning_effort = el('effort').value;
  }
  if (mode === 'api' && el('temperature').value !== '') options.temperature = Number(el('temperature').value);
  if (mode === 'codex') options.use_user_config = el('user-config').checked;
  return options;
}

function rememberForm() {
  if (!preferencesReady) return;
  preferences.modes[mode] = optionsFromForm();
  preferences.selected_mode = mode;
}

async function savePreferences() {
  if (!preferencesReady) throw new Error('配置未能读取，请刷新页面后重试');
  rememberForm();
  rememberFactory();
  preferences.selected_factory = factoryId;
  await api('preferences', 'PUT', {schema_version: 1, selected_factory: factoryId, factory_options: preferences.factory_options, selected_mode: mode, modes: preferences.modes});
}

async function updateConnection() {
  ++selectionVersion;
  const record = records.find(item => item.id === el('connection').value);
  el('model').placeholder = record?.defaults.model || '请选择模型';
  el('models').replaceChildren();
  el('models').hidden = true;
  el('effort-field').hidden = mode === 'dsh' || record?.config.protocol === 'messages';

}

async function refreshConnections(selected = el('connection').value) {
  const version = ++selectionVersion;
  const temporarySelect = document.createElement('select');
  const loaded = await loadConnections(temporarySelect, {type: mode, selected});
  if (version !== selectionVersion || disposed) return;
  records = supportedConnections(loaded);
  el('connection').replaceChildren(new Option('选择连接', ''), ...records.map(record => new Option(record.name, record.id)));
  el('connection').value = records.some(record => record.id === selected) ? selected : '';
  await updateConnection();
}

async function selectMode(nextMode) {
  if (running || disposed) return;
  const version=++modeVersion;
  rememberForm();
  mode = nextMode;
  root.querySelectorAll('[data-mode]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.mode === mode)));
  const options = preferences?.modes[mode] || {};
  el('rounds').value = options.rounds ?? 5;
  el('timeout').value = options.timeout ?? 600;
  el('model').value = options.model ?? '';
  el('temperature').value = options.temperature ?? '';
  el('user-config').checked = options.use_user_config ?? false;
  el('model-field').hidden = false;
  el('temperature-field').hidden = mode !== 'api';
  el('user-config-field').hidden = mode !== 'codex';
  el('desktop').hidden = mode !== 'dsh';
  const efforts = mode === 'codex' ? ['low', 'medium', 'high', 'xhigh'] : ['', 'none', 'minimal', 'low', 'medium', 'high', 'xhigh'];
  el('effort').replaceChildren(...(mode==='api'?[new Option('连接默认', '__default')]:[]), ...efforts.map(effort => new Option(effort || '不设置', effort)));
  el('effort').value = options.reasoning_effort ?? '__default';
  ++selectionVersion;
  el('connection-field').hidden=el('connection-actions').hidden=mode!=='api';
  el('connection').required=mode==='api';
  el('effort-field').hidden=mode==='dsh';
  if(mode==='codex') el('effort').value=options.reasoning_effort || 'low';
  await local.select(mode,options.path || '', options.model || '');
  if(version!==modeVersion || disposed) return;
  if(mode==='api') await refreshConnections(options.connection_id || '');
}

function setRunning(value) {
  running = value;
  el('settings').disabled = value;
  el('question-settings').disabled = value;
  root.querySelectorAll('[data-mode]').forEach(button => {button.disabled = value;});
  el('start').disabled = value || !preferencesReady || !question;
  el('stop').disabled = !value;
}

function details(title, text) {
  const container = document.createElement('details');
  const summary = document.createElement('summary');
  summary.textContent = title;
  const pre = document.createElement('pre');
  pre.textContent = text;
  container.append(summary, pre);
  return container;
}

function renderProgress(snapshot) {
  const summary = summarizeAbilityResults(snapshot.results, snapshot.plannedRounds);
  el('progress').textContent = stop ? '当前轮结束后停止' : `${summary.completedRounds} / ${summary.plannedRounds}`;
  el('summary').replaceChildren();
  const metrics = [['已完成 / 计划', `${summary.completedRounds} / ${summary.plannedRounds}`], ['正确率（已判题）', summary.correctRate === null ? '—' : `${(summary.correctRate * 100).toFixed(1)}%`], ...Object.entries(summary.counts).map(([status, count]) => [labels[status], count])];
  for (const [label, value] of metrics) {
    const item = document.createElement('div');
    const name = document.createElement('span');
    name.textContent = label;
    const number = document.createElement('strong');
    number.textContent = value;
    item.append(name, number);
    el('summary').append(item);
  }
  el('rows').replaceChildren();
  for (const result of snapshot.results) {
    const row = document.createElement('tr');
    const values = [result.round, labels[result.status], result.final_answer, result.usage?.input_tokens, result.usage?.output_tokens, result.usage?.reasoning_tokens, displayMetric(result.elapsed_seconds, 2), displayMetric(result.tps, 2), result.grading_reason];
    for (const value of values) {
      const cell = document.createElement('td');
      cell.textContent = displayMetric(value);
      row.append(cell);
    }
    row.children[1].className = `state-${result.status}`;
    const answer = document.createElement('td');
    if (result.answer) answer.append(details('查看回答', result.answer));
    if (result.error) answer.append(details('错误详情', result.error));
    if (!answer.childNodes.length) answer.textContent = '—';
    row.append(answer);
    el('rows').append(row);
  }
}

root.querySelectorAll('[data-mode]').forEach(button => {
  button.addEventListener('click', () => selectMode(button.dataset.mode).catch(showError));
});
el('models').addEventListener('change', () => {
  if (el('models').value) el('model').value = el('models').value;
});
el('connection').addEventListener('change', () => updateConnection().catch(showError));
el('refresh-connections').addEventListener('click', () => refreshConnections().catch(showError));
el('refresh-models').addEventListener('click', async () => {
  showError(null);
  if(mode==='codex' || mode==='dsh') return local.refresh();
  const id = el('connection').value;
  if (!id) return showError(new Error('请选择连接'));
  const version = selectionVersion;
  el('refresh-models').disabled = true;
  try {
    const {models} = await connectionModels(id);
    if (version !== selectionVersion || disposed) return;
    el('models').replaceChildren(new Option('选择模型', ''), ...models.map(model => new Option(model.label, model.id)));
    el('models').hidden = false;
  } catch (error) {
    if(version === selectionVersion && !disposed) showError(error);
  } finally {
    el('refresh-models').disabled = false;
  }
});
el('stop').addEventListener('click', () => {
  if (!running) return;
  stop = true;
  el('stop').disabled = true;
  el('progress').textContent = '当前轮结束后停止';
});
el('form').addEventListener('submit', async event => {
  event.preventDefault();
  if (running || disposed || !preferencesReady || !question) return;
  showError(null);
  const options = optionsFromForm();
  const valid = validateAbilitySettings({rounds: options.rounds, timeoutSeconds: options.timeout});
  if (!valid.valid) return showError(new Error('轮数或超时无效'));
  if (mode==='api' && !options.connection_id) return showError(new Error('请选择连接'));
  stop = false;
  setRunning(true);
  el('progress').textContent = '准备中';
  try {
    await savePreferences();
    if (disposed || stop) return;
    const prepared = await api('contexts', 'POST', {...options, mode, question_id: question.question_id});
    contextId = prepared.context_id;
    if (disposed) return;
    el('batch-question').textContent = prepared.question.prompt;
    el('batch-meta').textContent = questionMetadata(prepared.question);
    const model = typeof prepared.summary.model === 'string' ? prepared.summary.model : [prepared.summary.model?.provider,prepared.summary.model?.model,prepared.summary.model?.reasoning_effort].filter(Boolean).join(' · ') || '跟随桌面版';
    el('batch-label').textContent = [modes[prepared.summary.mode],prepared.summary.mode==='api'?prepared.summary.connection_name:'',model].filter(Boolean).join(' · ');
    el('results').hidden = false;
    const result = await runAbilityBatch({
      rounds: options.rounds,
      probe: ({round}) => api('probe', 'POST', {context_id: contextId, round, question_id: prepared.question.question_id}),
      shouldStop: () => stop || disposed,
      onUpdate: snapshot => {if (!disposed) renderProgress(snapshot);},
    });
    if (!disposed) {
      el('progress').textContent = result.summary.counts.not_run ? '已停止' : '测试完成';
      if (result.summary.counts.error === result.summary.completedRounds && result.summary.completedRounds) {
        showError(new Error(result.results.find(item => item.error)?.error || '模型调用失败'));
        el('error').querySelector('p').textContent = '测试失败';
      }
    }
  } catch (error) {
    if (!disposed) {showError(error); el('progress').textContent = '未开始';}
  } finally {
    const key = contextId;
    contextId = null;
    if (key) await api(`contexts/${encodeURIComponent(key)}`, 'DELETE').catch(() => {});
    if (!disposed) setRunning(false);
  }
});
window.addEventListener('pageshow', event => {
  if (event.persisted) window.location.reload();
});
window.addEventListener('pagehide', () => {
  disposed = true;
  ++questionVersion;
  releasePreview(question?.question_id);
  question = null;
  local.dispose();
  stop = true;
  if (contextId) fetch(`/modules/abilities/api/contexts/${encodeURIComponent(contextId)}`, {method: 'DELETE', keepalive: true}).catch(() => {});
});

el('factory').addEventListener('change', () => {
  if (running || disposed || !preferencesReady) return;
  rememberFactory();
  factoryId = el('factory').value;
  renderFactory();
  return refreshQuestion();
});
el('refresh-question').addEventListener('click', refreshQuestion);

async function initialize() {
  try {
    const loaded = await Promise.all([api('preferences'), api('factories')]);
    if (disposed) return;
    preferences = loaded[0]; factories = loaded[1].factories;
    factoryId = preferences.selected_factory;
    el('factory').replaceChildren(...factories.map(factory => new Option(factory.name, factory.id)));
    el('factory').value = factoryId;
    renderFactory();
    mode = preferences.selected_mode;
    // Restore before persistence: unreadable preferences must never be overwritten.
    await selectMode(mode);
    if (disposed) return;
    preferencesReady = true;
    el('question-settings').disabled = false;
    await refreshQuestion();
  } catch (error) {
    preferencesReady = false;
    el('settings').disabled = true;
    el('question-settings').disabled = true;
    if (!disposed) showError(error);
  }
}
initialize();
