'use strict';

(() => {
  const dialog = id('library');
  const grid = id('library-grid');
  const query = id('library-query');
  const filters = [...dialog.querySelectorAll('[data-library-filter]')];
  const dateFormat = new Intl.DateTimeFormat('zh-CN', {
    year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false,
  });
  const request = (action, project) => window.webkit.messageHandlers.roomLibrary.postMessage(project ? {action, project} : {action});
  let observer, pending, opening = false, generation = 0, filter = 'all';

  function notice(text = '', mode = '') {
    id('library-notice').hidden = !text;
    id('library-notice-text').textContent = text;
    id('library-keep').hidden = id('library-proceed').hidden = mode !== 'confirm';
    id('library-reload').hidden = mode !== 'retry';
  }

  function applyFilter() {
    const term = query.value.trim().toLocaleLowerCase();
    let visible = 0;
    for (const card of grid.children) {
      card.hidden = (filter !== 'all' && card.dataset.version !== filter) || !card.dataset.title.includes(term);
      if (!card.hidden) visible++;
    }
    const total = grid.childElementCount;
    const message = id('library-message');
    message.hidden = visible > 0;
    message.textContent = total ? '没有匹配的模型' : '暂无历史模型。生成初模后会自动出现在这里。';
    id('library-count').textContent = visible === total ? total + ' 个模型' : visible + ' / ' + total + ' 个模型';
    filters.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.libraryFilter === filter)));
    id('library-scroll').scrollTop = 0;
  }

  async function loadCover(card) {
    try {
      const source = await request('cover', card.dataset.project);
      if (!card.isConnected) return;
      if (source) {
        const image = card.querySelector('img');
        image.src = source;
        image.hidden = false;
        card.querySelector('.cover-placeholder').hidden = true;
      } else card.querySelector('.cover-placeholder').textContent = '暂无渲染图';
    } catch {
      card.querySelector('.cover-placeholder').textContent = '暂无渲染图';
    }
  }

  async function openModel(card) {
    if (opening) return;
    pending = null;
    opening = true;
    dialog.setAttribute('aria-busy', 'true');
    id('close-library').disabled = true;
    notice('正在打开「' + card.querySelector('strong').textContent + '」…');
    try {
      await request('open', card.dataset.project);
      dialog.close();
    } catch (error) {
      notice(error.message || '无法打开模型。', 'retry');
    } finally {
      opening = false;
      dialog.removeAttribute('aria-busy');
      id('close-library').disabled = false;
    }
  }

  function selectCard(card) {
    if (opening) return;
    if (state.photos.length && !state.result) {
      pending = card;
      notice('打开此模型将离开当前未完成的建模任务。', 'confirm');
      id('library-keep').focus();
    } else openModel(card);
  }

  function makeCard(item) {
    const card = id('library-card-template').content.firstElementChild.cloneNode(true);
    const version = item.variants.includes('refined') ? 'refined' : 'base';
    card.dataset.project = item.id;
    card.dataset.version = version;
    card.dataset.title = item.title.toLocaleLowerCase();
    card.querySelector('strong').textContent = item.title;
    const date = new Date(item.updated);
    const time = card.querySelector('time');
    time.dateTime = date.toISOString();
    time.textContent = dateFormat.format(date);
    time.title = '模型更新时间';
    card.querySelector('.library-version').textContent = version === 'refined' ? '已细化' : '初模';
    card.querySelector('.cover-placeholder').textContent = '载入预览…';
    card.addEventListener('click', () => selectCard(card));
    return card;
  }

  async function list() {
    const token = ++generation;
    observer?.disconnect();
    pending = null;
    notice();
    grid.replaceChildren();
    id('library-count').textContent = '';
    id('library-tools').hidden = true;
    id('library-message').hidden = false;
    id('library-message').textContent = '正在读取模型…';
    try {
      const items = await request('list');
      if (!dialog.open || token !== generation) return;
      const cards = items.map(makeCard);
      grid.replaceChildren(...cards);
      id('library-tools').hidden = !items.length;
      applyFilter();
      observer = new IntersectionObserver(entries => {
        for (const {target, isIntersecting} of entries) {
          if (!isIntersecting || !target.isConnected) continue;
          observer.unobserve(target);
          loadCover(target);
        }
      }, {root:id('library-scroll'), rootMargin:'100px'});
      cards.forEach(card => observer.observe(card));
      if (items.length) query.focus();
    } catch (error) {
      if (token !== generation || !dialog.open) return;
      id('library-message').hidden = true;
      notice(error.message || '无法读取模型库。', 'retry');
    }
  }

  id('open-library').addEventListener('click', () => {
    query.value = '';
    filter = 'all';
    dialog.showModal();
    list();
  });
  id('close-library').addEventListener('click', () => dialog.close());
  dialog.addEventListener('cancel', event => { if (opening) event.preventDefault(); });
  dialog.addEventListener('close', () => {
    generation++;
    observer?.disconnect();
    grid.replaceChildren();
    pending = null;
  });
  query.addEventListener('input', () => { if (!opening) { pending = null; notice(); applyFilter(); } });
  filters.forEach(button => button.addEventListener('click', () => {
    if (opening) return;
    pending = null;
    notice();
    filter = button.dataset.libraryFilter;
    applyFilter();
  }));
  id('library-reload').addEventListener('click', list);
  id('library-keep').addEventListener('click', () => { pending?.focus(); pending = null; notice(); });
  id('library-proceed').addEventListener('click', () => { if (pending) openModel(pending); });
})();
