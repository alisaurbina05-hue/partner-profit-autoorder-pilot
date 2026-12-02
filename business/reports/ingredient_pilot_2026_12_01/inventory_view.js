/* Station-level ingredient ledger for the local pilot. */
(function () {
  let currentStation = data.machines[0]?.id || null;
  const search = document.getElementById('station-search');
  const list = document.getElementById('station-list');
  const detail = document.getElementById('station-detail');
  const tone = daysLeft => daysLeft <= 3 ? 'danger' : daysLeft < 7 ? 'warning' : 'healthy';
  const amount = (quantity, item) => qtyText(quantity, item.unit);
  const ratedItems = machine => orderItems.map(item => {
    const stock = orders.stock(machine.id, item);
    const daily = item.monthly ? item.monthly / 30 : (Number(machine.ingredient_counts[item.ingredient]) || 0) / data.sales_days;
    const active = daily > 0 || stock.station > 0 || stock.reserve > 0 || stock.consumed > 0;
    const left = daily > 0 ? stock.station / daily : null;
    return {item, stock, daily, left, active};
  });
  const hasReceipt = machine => orders.orders.some(order => order.machineId === machine.id && order.status === 'received') || orders.adjustments.some(entry => entry.machineId === machine.id);
  const status = (machine, entries) => {
    if (!machine.known_count) return {text:machine.sales_count ? 'Товары без названий' : 'Нет продаж', className:'unknown', days:null};
    if (!hasReceipt(machine)) return {text:'Остаток не учтён', className:'unknown', days:null};
    const daysLeft = Math.min(...entries.filter(entry => entry.daily > 0).map(entry => entry.left));
    if (!Number.isFinite(daysLeft)) return {text:'Нет расхода', className:'unknown', days:null};
    return {text:`${num(daysLeft)} дн.`, className:tone(daysLeft), days:daysLeft};
  };
  const goTo = target => {
    document.body.classList.remove('inventory-mode');
    document.querySelectorAll('.side-nav a').forEach(link => link.classList.toggle('active', link.getAttribute('href') === target));
    history.replaceState(null, '', target);
    document.querySelector(target)?.scrollIntoView({behavior:'smooth'});
  };
  const showInventory = () => {
    document.body.classList.add('inventory-mode');
    document.querySelectorAll('.side-nav a').forEach(link => link.classList.toggle('active', link.dataset.view === 'inventory'));
    history.replaceState(null, '', '#inventory');
    renderInventory();
    window.scrollTo({top:0,behavior:'smooth'});
  };

  function renderInventory() {
    const query = search.value.trim().toLocaleLowerCase('ru-RU');
    const visible = data.machines.filter(machine => `${machine.name} ${machine.number} ${machine.id}`.toLocaleLowerCase('ru-RU').includes(query));
    document.getElementById('station-count').textContent = `${visible.length} / ${data.machines.length}`;
    list.innerHTML = visible.map(machine => {
      const entries = ratedItems(machine);
      const health = status(machine, entries);
      const percentage = health.days === null ? 0 : Math.max(0, Math.min(100, health.days / 7 * 100));
      return `<button type="button" class="station-option ${machine.id === currentStation ? 'selected' : ''}" data-station="${esc(machine.id)}"><span class="station-option-top"><b>${esc(machine.name)}</b><span class="stock-badge ${health.className}">${health.text}</span></span><small>ТА №${esc(machine.number)} · ${num(machine.sales_count)} продаж</small><span class="stock-track"><i class="${health.className}" style="width:${percentage}%"></i></span></button>`;
    }).join('') || '<div class="empty-flow">Станции с таким номером нет.</div>';

    const machine = data.machines.find(candidate => candidate.id === currentStation);
    if (!machine) { detail.innerHTML = '<div class="empty-flow">Выберите станцию.</div>'; return; }
    const entries = ratedItems(machine);
    const health = status(machine, entries);
    const received = hasReceipt(machine);
    const pending = orders.pending(machine.id);
    const canOrder = machine.known_count > 0;
    const unmatched = orders.unmatchedSinceReceipt(machine.id);
    const historyComplete = entries.every(entry => entry.stock.historyComplete);
    const stockNote = !received ? 'До получения заказа исходный остаток неизвестен.'
      : !historyComplete ? 'История продаж KiT после получения неполная; остаток требует сверки.'
      : `Списано по фактическим продажам KiT после получения.${unmatched ? ` ${unmatched} продаж без рецепта не включены в расход.` : ''} Сироп и сахар оценены по месячной норме.`;
    const headline = !canOrder ? 'Нужна товарная матрица станции' : received ? `Самый короткий запас: ${health.text}` : 'Остатки появятся после получения заказа';
    const rows = entries.map(({item, stock, daily, left}) => {
      const state = !received || left === null ? 'unknown' : tone(left);
      const percentage = item.capacity ? Math.max(0, Math.min(100, stock.station / item.capacity * 100)) : 0;
      const daysText = !received ? '—' : left === null ? 'Нет расхода' : `${num(left)} дн.`;
      return `<div class="ingredient-card" data-ingredient="${esc(item.ingredient)}"><div class="ingredient-card-top"><div><b>${esc(item.label)}</b><small>На станции ${amount(stock.station,item)} из ${amount(item.capacity,item)}</small></div><span class="stock-badge ${state}">${daysText}</span></div><div class="stock-track ingredient-track"><i class="${state}" style="width:${percentage}%"></i></div><div class="ingredient-meta"><span>Израсходовано: <b>${amount(stock.consumed,item)}</b></span><span>В резерве: <b>${amount(stock.reserve,item)}</b></span><span>В сутки: <b>${amount(daily,item)}</b></span></div><details class="stock-editor"><summary>Исправить фактическую загрузку</summary><label>На станции, ${esc(item.unit)} <input type="number" min="0" max="${item.capacity}" step="any" value="${stock.station}"></label><label>В резерве, ${esc(item.unit)} <input type="number" min="0" step="any" value="${stock.reserve}"></label><button type="button" data-stock-save>Сохранить</button></details></div>`;
    }).join('');
    detail.innerHTML = `<div class="station-detail-head"><div><span class="section-kicker">СТАНЦИЯ · KiT ${esc(machine.id)}</span><h2>${esc(machine.name)}</h2><p>ТА №${esc(machine.number)} · ${num(machine.sales_count)} продаж за ${data.sales_days} дней · ${num(machine.known_count)} сопоставлено с действующими рецептурами${machine.estimated_count ? ` · ${num(machine.estimated_count)} оценочно` : ''}</p></div><button type="button" id="station-order" class="station-order-btn" ${canOrder ? '' : 'disabled'}>${pending ? 'Открыть заказ' : 'Заказать'} <span>↗</span></button></div><div class="station-summary ${health.className}"><span class="dot ${health.className}"></span><b>${headline}</b><small>${stockNote}</small></div>${rows ? `<div class="ingredient-list">${rows}</div>` : '<div class="empty-flow">KiT записал продажи этой станции как «Товар 12» и похожие номера без названия напитка. Рецепт по номеру определить нельзя; нужна товарная матрица станции.</div>'}`;
  }

  list.addEventListener('click', event => {
    const button = event.target.closest('[data-station]');
    if (!button) return;
    currentStation = button.dataset.station;
    renderInventory();
  });
  search.addEventListener('input', renderInventory);
  detail.addEventListener('click', event => {
    const save = event.target.closest('[data-stock-save]');
    if (save) {
      const card = save.closest('[data-ingredient]');
      const inputs = card.querySelectorAll('.stock-editor input');
      const item = orderItems.find(candidate => candidate.ingredient === card.dataset.ingredient);
      if (orders.setStock(currentStation, card.dataset.ingredient, inputs[0].value, inputs[1].value, undefined, item?.capacity)) {
        renderInventory(); renderOrders();
      } else { inputs[0].reportValidity(); }
      return;
    }
    if (!event.target.closest('#station-order')) return;
    const machine = data.machines.find(candidate => candidate.id === currentStation);
    if (!machine || !machine.known_count) return;
    const alreadyPending = orders.pending(machine.id);
    if (!alreadyPending) {
      const created = orders.create([machine], orderItems, days, data.sales_days);
      document.getElementById('flow-message').textContent = created.length ? `Заказ для «${machine.name}» создан. После фактического получения нажмите «Получить» в карточке заказа.` : 'Новые позиции для заказа не требуются.';
    }
    selected = machine.id;
    machineEl.value = machine.id;
    render();
    renderOrders();
    renderInventory();
    goTo(alreadyPending ? '#orders' : '#order');
  });
  document.querySelectorAll('.side-nav a').forEach(link => link.addEventListener('click', event => {
    event.preventDefault();
    const target = link.getAttribute('href');
    if (link.dataset.view === 'inventory') showInventory();
    else goTo(target);
  }));
  document.getElementById('place-order').addEventListener('click', renderInventory);
  document.getElementById('order-cards').addEventListener('click', event => {
    const button = event.target.closest('[data-receive]');
    if (!button) return;
    const order = orders.orders.find(candidate => candidate.id === button.dataset.receive);
    if (order?.status === 'received') {
      currentStation = order.machineId;
      showInventory();
    }
  });
  window.renderInventory = renderInventory;
  renderInventory();
  if (location.hash === '#inventory') {
    document.body.classList.add('inventory-mode');
    document.querySelectorAll('.side-nav a').forEach(link => link.classList.toggle('active', link.dataset.view === 'inventory'));
  }
})();
