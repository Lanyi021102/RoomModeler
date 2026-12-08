'use strict';

const id = (name) => document.getElementById(name);
const send = (action, value = {}) => window.webkit?.messageHandlers.room.postMessage({action, ...value});
const stages = ['photos', 'model', 'quality', 'materials', 'godot'];
const captions = {
  analyzing: '正在读取照片并识别构件', building: '正在搭建房间和家具',
  rendering: '正在保存模型和生成渲染图', refining: '正在细化材质', importing: '正在生成 Godot 关卡',
  exporting: '正在打包模型文件', checking: '正在对照原图检查初模', correcting: '正在重建需要修正的构件',
};
let state;
let viewer;
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');

function reveal(element) {
  for (const animation of element.getAnimations()) animation.cancel();
  if (document.hidden || reducedMotion.matches || !element.getClientRects().length) return;
  element.animate([{opacity:.76, transform:'translateY(4px)'}, {opacity:1, transform:'none'}],
    {duration:230, easing:'cubic-bezier(.22,.8,.24,1)'});
}
function selectStage(stage, completed = false) {
  const n = stages.indexOf(stage);
  document.querySelectorAll('[data-stage]').forEach((node, index) => {
    node.classList.toggle('active', index === n);
    node.classList.toggle('done', index < n || completed && index === n);
    if (index === n) node.setAttribute('aria-current', 'step');
    else node.removeAttribute('aria-current');
  });
}

function setStatus(text, warning = false) {
  id('status').textContent = text;
  id('status').classList.toggle('error', warning);
  if (text) id('actions').hidden = false;
}

function fillGroups(groups, items) {
  const list = id('group-list');
  const open = new Map([...list.querySelectorAll('details')].map((detail)=>[detail.dataset.tree, detail.open]));
  list.replaceChildren();
  state.outliner = RoomViewer.buildOutliner(groups, items);
  const {sections, nodes} = state.outliner;
  if (!nodes.has(state.selected)) state.selected = null;
  const visibleCount = sections.reduce((count, {children})=>count+children.length, 0);
  id('count').textContent = `${visibleCount} 项`;

  function treeRow(node) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'tree-row';
    button.dataset.treeRow = node.key;
    const label = document.createElement('span');
    label.textContent = node.label;
    button.append(label);
    const select = () => selectEntry(node.key);
    if (!node.children.length) {
      button.addEventListener('click', select);
      return button;
    }
    const branch = document.createElement('details');
    branch.className = 'tree-branch';
    branch.dataset.tree = node.key;
    branch.open = open.get(node.key) ?? false;
    const summary = document.createElement('summary');
    const count = document.createElement('span');
    count.className = 'tree-count';
    count.textContent = node.children.length;
    button.append(count);
    button.addEventListener('click', (event)=>{ event.preventDefault(); branch.open = true; select(); });
    const children = document.createElement('div');
    children.className = 'tree-children';
    children.replaceChildren(...node.children.map(treeRow));
    summary.append(button);
    branch.append(summary, children);
    return branch;
  }
  for (const {key, title, children} of sections) {
    const details = document.createElement('details');
    details.className = 'tree-category';
    details.dataset.tree = `category:${key}`;
    details.open = open.get(details.dataset.tree) ?? title === '家具';
    const summary = document.createElement('summary');
    summary.textContent = `${title} (${children.length})`;
    details.append(summary, ...children.map(treeRow));
    list.append(details);
  }
  showSelection();
}

function showSelection() {
  const entry = state.outliner?.nodes.get(state.selected);
  id('inspector').hidden = !entry;
  id('selection').hidden = !entry;
  id('clear-selection').hidden = !entry;
  for (const button of id('group-list').querySelectorAll('[data-tree-row]')) {
    button.setAttribute('aria-pressed', String(button.dataset.treeRow === entry?.key));
  }
  if (entry) {
    id('selection-name').textContent = entry.label;
    id('selection-category').textContent = entry.category;
  }
  return entry;
}

function inspection(details) {
  const partMessage = id('part-message');
  const ready = !!details?.count;
  id('selection-facts').hidden = !ready;
  partMessage.hidden = ready && details.preview;
  partMessage.textContent = ready ? '无法开启构件预览。'
    : details ? '当前版本中找不到这个构件。' : '等待三维构件载入。';
  if (!ready) return;
  id('selection-size').textContent = details.size.map((value)=>`${(value*100).toFixed(1)} cm`).join(' × ');
  id('selection-materials').textContent = details.materials.join('、') || '默认材质';
  id('selection-count').textContent = `${details.count} 个`;
}

function selectEntry(key) {
  const changed = key !== state.selected;
  state.selected = key;
  showSelection();
  if (key && changed) reveal(id('selection'));
  inspection(null);
  if (key && state.variants.size) {
    state.display = 'live';
    const view = state.view === 'source' ? state.variants.has('refined') ? 'refined' : 'base' : state.view;
    showView(view);
  }
  viewer?.select(state.outliner.nodes.get(key), !!key);
}

async function showRender(view, variant) {
  const image = id('render-image');
  const message = id('render-message');
  const cache = state.renderCache;
  const key = `${state.project}/${view}`;
  if (state.renderKey === key) return;
  state.renderKey = key;
  const isCurrent = () => state.renderCache === cache && state.renderKey === key;
  const surface = id('render-result');
  try {
    image.hidden = true;
    message.hidden = false;
    surface.classList.toggle('overview', view !== 'whitebox');
    message.classList.remove('render-fallback');
    message.textContent = view === 'whitebox' ? '正在载入 Blender 白模…' : '正在准备 Blender 轴测渲染…';
    if (!cache.has(key)) {
      let asset = view === 'whitebox' ? 'whitebox' : 'overview';
      const project = state.project;
      let buffer;
      try {
        buffer = await RoomViewer.readAsset(project, variant, asset, isCurrent);
      } catch (error) {
        if (asset !== 'overview' || !isCurrent()) throw error;
        asset = 'preview';
        buffer = await RoomViewer.readAsset(project, variant, asset, isCurrent);
      }
      if (!buffer || !isCurrent()) return;
      cache.set(key, {url:URL.createObjectURL(new Blob([buffer], {type:'image/png'})), asset});
    }
    const {url, asset} = cache.get(key);
    const fallback = asset === 'preview';
    image.src = url;
    image.alt = {overview:'Blender 轴测渲染', whitebox:'Blender 白模', preview:'Blender 照片视角渲染'}[asset];
    image.hidden = false;
    surface.classList.toggle('overview', asset === 'overview');
    message.hidden = !fallback;
    message.classList.toggle('render-fallback', fallback);
    if (fallback) message.textContent = '轴测渲染暂不可用，已显示照片视角。';
  } catch (error) {
    if (isCurrent()) message.textContent = '无法读取 Blender 渲染图。';
    console.warn('Blender rendering:', error);
  }
}

function photoButtons() {
  id('photos').replaceChildren();
  state.photos.forEach((photo, index) => {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'photo'; button.dataset.photo = index;
    const img = document.createElement('img'); img.src = photo.src; img.alt = '';
    const label = document.createElement('span'); label.textContent = photo.name;
    button.append(img, label);
    button.addEventListener('click', () => { state.photo = index; showView('source'); });
    id('photos').append(button);
  });
}

function showView(view) {
  state.view = view;
  const src = view === 'source' ? state.photos[state.photo]?.src : undefined;
  const variant = view === 'whitebox' ? 'base' : view;
  const model = state.variants.has(variant);
  const rendered = model && state.renders.has(view) && state.display === 'render';
  id('picture').hidden = !src;
  id('model').hidden = !model || rendered;
  id('model-toolbar').hidden = !model;
  id('live-tools').hidden = rendered;
  id('show-render').disabled = !state.renders.has(view);
  id('show-render').textContent = view === 'whitebox' ? 'Blender 白模' : 'Blender 轴测';
  id('show-live').textContent = view === 'whitebox' ? '实时白模' : '实时轴测';
  id('show-render').setAttribute('aria-pressed', String(rendered));
  id('show-live').setAttribute('aria-pressed', String(model && !rendered));
  id('render-result').hidden = !rendered;
  id('empty').hidden = !!src || model;
  if (src) {
    const preview = id('preview');
    if (preview.getAttribute('src') !== src) preview.src = src;
    preview.alt = '原始照片';
  }
  if (rendered) showRender(view, variant);
  else state.renderKey = null;
  if (model && !rendered) {
    try {
      viewer ??= RoomViewer.create({viewport:id('viewport'), message:id('viewer-message'),
        resetButton:id('reset-camera'), ceilingButton:id('toggle-ceiling'), wallsButton:id('toggle-walls'),
        partViewport:id('part-viewport'), onInspect:inspection, onLoad:() => reveal(id('model-toolbar'))});
      viewer.show(state.project, variant === 'base' && state.draft ? 'draft' : variant,
        view === 'whitebox', state.camera, state.items);
    } catch (error) {
      id('viewer-message').textContent = '三维视图无法启动，可以导出模型在 Blender 打开。';
      id('viewer-message').hidden = false;
      console.warn('Room model preview:', error);
    }
  }
  for (const button of document.querySelectorAll('[data-photo]')) {
    button.classList.toggle('selected', view === 'source' && Number(button.dataset.photo) === state.photo);
  }
  id('marks').replaceChildren();
  const question = state.questions[state.question];
  if (view === 'source' && question && state.photo === question.photo) {
    const ring = document.createElement('div');
    ring.className = 'ring';
    const [left, top, right, bottom] = question.box;
    Object.assign(ring.style, {left:`${left*100}%`, top:`${top*100}%`, width:`${(right-left)*100}%`, height:`${(bottom-top)*100}%`});
    id('marks').append(ring);
  }
  controls();
}

function controls() {
  const ready = state.result;
  const reviewing = state.questions.length > 0;
  const hasPhotos = state.photos.length > 0;
  id('sidebar').hidden = !hasPhotos && !ready;
  id('photo-panel').hidden = !hasPhotos && !ready;
  id('scale-info').hidden = !id('caption').textContent;
  id('picture').classList.toggle('scanning', state.busy && ['analyzing', 'checking'].includes(state.stage));
  id('stages').classList.toggle('working', state.busy);
  id('views').hidden = !hasPhotos && !ready;
  id('stages').hidden = !hasPhotos && !ready;
  id('actions').hidden = !hasPhotos && !ready && !id('status').textContent;
  id('empty').disabled = state.busy;
  id('groups').hidden = id('group-list').children.length === 0;
  id('cancel').hidden = !state.busy || state.stage === 'exporting';
  id('pick').disabled = state.busy;
  id('settings').disabled = state.busy;
  id('reset').disabled = state.busy;
  id('open-library').disabled = state.busy;
  id('activity').hidden = !state.busy;
  id('generate').hidden = ready || !hasPhotos;
  id('generate').disabled = state.busy || !state.photos.length || reviewing && state.photos.length <= state.reviewCount;
  id('generate').textContent = reviewing ? '补图后继续' : '生成初模';
  id('review').hidden = !reviewing || state.busy;
  id('pick').hidden = reviewing;
  id('open-result').hidden = !ready;
  id('import').hidden = !ready;
  id('export').hidden = !ready;
  id('refine').hidden = !ready || state.variants.has('refined');
  id('refine').disabled = state.busy;
  id('import').disabled = state.busy;
  id('export').disabled = state.busy;
  for (const tab of document.querySelectorAll('[data-view]')) {
    const name = tab.dataset.view;
    tab.disabled = name === 'source' ? !state.photos.length : !state.variants.has(name === 'whitebox' ? 'base' : name);
    tab.setAttribute('aria-pressed', String(state.view === name));
  }
  for (const tab of document.querySelectorAll('[data-precision]')) {
    tab.disabled = state.busy || ready;
    tab.setAttribute('aria-pressed', String(tab.dataset.precision === state.precision));
  }
}

function init() {
  viewer?.clear();
  state?.renderCache.forEach(({url})=>URL.revokeObjectURL(url));
  state = {photos:[], variants:new Set(), renders:new Set(), renderCache:new Map(), selected:null, items:[],
    display:'live', project:'', draft:false, camera:null, view:'source', photo:0, precision:'standard',
    questions:[], question:0, busy:false, stage:'', result:false};
  id('title').textContent = '场景预览';
  id('caption').textContent = '';
  id('scale-info').open = false;
  selectStage('photos'); setStatus('');
  id('group-list').replaceChildren(); fillGroups({}, []); showQuality('', []); photoButtons(); showView('source');
}

function showQuality(status, notes) {
  id('quality').hidden = !status && !notes.length;
  id('quality-status').textContent = status;
  id('quality-log').replaceChildren(...notes.map((note) => {
    const bullet = document.createElement('li');
    bullet.textContent = note;
    return bullet;
  }));
}

function questionAt(index) {
  state.question = index;
  const question = state.questions[index];
  id('review-reason').textContent = question.reason;
  id('review-shot').textContent = question.shot;
  id('review-next').hidden = state.questions.length < 2;
  state.photo = question.photo;
  showView('source');
}

window.roomEvent = ({type, value}) => {
  switch (type) {
    case 'reset': init(); break;
    case 'photos':
      state.photos = value.items;
      state.photo = state.photos.length - 1;
      photoButtons(); showView('source');
      setStatus('');
      break;
    case 'progress':
      state.busy = true; state.stage = value.stage;
      if (value.stage === 'building' || value.stage === 'analyzing') state.questions = [];
      if (!['exporting','rendering'].includes(value.stage)) {
        const stage = {importing:'godot', refining:'materials', checking:'quality', correcting:'quality'}[value.stage] || 'model';
        selectStage(stage);
      }
      setStatus(captions[value.stage] || '正在处理');
      break;
    case 'analysis': {
      id('title').textContent = value.scene.title;
      id('caption').textContent = value.scene.scale_note;
      state.items = value.scene.items;
      fillGroups({}, state.items);
      break;
    }
    case 'review':
      state.busy = false; state.questions = value.questions; state.reviewCount = state.photos.length;
      questionAt(0); setStatus(''); break;
    case 'geometry':
      state.project = value.project;
      state.draft = value.draft;
      state.camera = value.camera;
      state.variants.add('base');
      showView('whitebox');
      viewer?.select(state.outliner.nodes.get(state.selected));
      setStatus('三维白模已生成'); break;
    case 'result':
      state.result = true; state.busy = false; state.questions = [];
      state.project = value.project;
      state.draft = false;
      state.camera = value.camera;
      state.variants = new Set(value.variants);
      state.renders = new Set(value.renders);
      state.items = value.items || [];
      state.precision = value.precision || state.precision;
      const refined = value.variant === 'refined';
      id('title').textContent = value.manifest.title;
      id('caption').textContent = value.manifest.scale_note;
      fillGroups(value.manifest.groups, state.items);
      showQuality(value.reviewStatus, value.manifest.quality_log || []);
      selectStage(refined ? 'materials' : value.reviewStatus ? 'quality' : 'model', true);
      showView(value.variant);
      viewer?.select(state.outliner.nodes.get(state.selected));
      setStatus(value.reopened ? '已打开历史模型' : refined ? '材质细化完成' : '三维初模已生成');
      break;
    case 'imported':
      state.busy = false; selectStage('godot', true);
      setStatus(`已导入 ${value.path.split('/').pop()}`); break;
    case 'exported':
      state.busy = false; setStatus(`已导出 ${value.name}`); break;
    case 'error':
      state.busy = false; setStatus(value.message, true);
      if (id('preferences').open) { id('dialog-error').hidden = false; id('dialog-error').textContent = value.message; }
      break;
    case 'settings':
      id('blender-path').textContent = value.blender || '未找到 Blender';
      id('godot-path').textContent = value.godot || '未设置';
      id('project-path').textContent = value.project || '导入时选择';
      if (!id('preferences').open) id('preferences').showModal();
      break;
    case 'codexStatus':
      id('codex-login-status').textContent = value.message;
      id('codex-login').disabled = !value.available || !!value.loggingIn;
      break;
  }
  controls();
};

for (const [element, action] of Object.entries({
  empty:'pickPhotos', pick:'pickPhotos', supplement:'pickPhotos', reset:'reset',
  settings:'settings', estimate:'continueEstimated', refine:'refine', import:'import', export:'export',
  'open-result':'openResult', cancel:'cancel', 'pick-project':'pickProject', 'pick-blender':'pickBlender', 'pick-godot':'pickGodot',
  'codex-login':'codexLogin',
})) {
  id(element).addEventListener('click', () => send(action));
}
id('generate').addEventListener('click', () => send('generate', {precision:state.precision}));
id('preview').addEventListener('load', () => reveal(id('picture')));
id('render-image').addEventListener('load', () => reveal(id('render-image')));
id('clear-selection').addEventListener('click', ()=>selectEntry(null));
id('show-live').addEventListener('click', ()=>{ state.display = 'live'; showView(state.view); });
id('show-render').addEventListener('click', ()=>{ state.display = 'render'; showView(state.view); });
id('review-next').addEventListener('click', () => questionAt((state.question+1) % state.questions.length));
id('close-settings').addEventListener('click', () => { id('preferences').close(); id('dialog-error').hidden = true; });
document.querySelectorAll('[data-precision]').forEach((button) => button.addEventListener('click', () => {
  state.precision = button.dataset.precision; controls();
}));
document.querySelectorAll('[data-view]').forEach((button) => button.addEventListener('click', () => {
  const view = button.dataset.view;
  showView(view);
  if (view !== 'source') send('useVariant', {variant:view === 'whitebox' ? 'base' : view});
}));

for (const panel of [id('pick'),id('canvas')]) {
  panel.addEventListener('dragover', (event) => { event.preventDefault(); if (!state.busy) panel.classList.add('dragging'); });
  panel.addEventListener('dragleave', () => panel.classList.remove('dragging'));
  panel.addEventListener('drop', async (event) => {
    event.preventDefault(); panel.classList.remove('dragging');
    if (state.busy) return;
    const files = [...event.dataTransfer.files].filter((file) => /\.(heic|heif|jpg|jpeg|png|webp)$/i.test(file.name) && file.size <= 40*1024*1024).slice(0,12);
    for (const file of files) {
      const string = await new Promise((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(',')[1]);
        reader.onerror = () => resolve(null);
        reader.readAsDataURL(file);
      });
      if (string) send('drop', {files:[{name:file.name,data:string}]});
    }
    if (!files.length) setStatus('请选择可读的图片文件。', true);
  });
}

init();
