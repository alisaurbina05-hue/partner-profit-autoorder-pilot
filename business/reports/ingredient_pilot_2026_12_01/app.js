/* Local ingredient-order pilot. No network calls or checkout. */
const data = window.PILOT_DATA;
const snapshotStatus = document.getElementById('snapshot-status');
if (snapshotStatus) {
  const last = data.sales_to ? new Date(data.sales_to) : null;
  const stale = last && Date.now() - last.getTime() > 36 * 3600000;
  snapshotStatus.textContent = last && !Number.isNaN(last.getTime())
    ? `Срез KiT: ${last.toLocaleString('ru-RU', {timeZone:'Europe/Moscow', day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit'})} МСК${stale ? ' · данные устарели' : ''}`
    : 'Дата обновления KiT неизвестна';
  if (data.refresh_error) snapshotStatus.textContent += ` · ${data.refresh_error}`;
}
// Reopen a locally bundled snapshot when the user returns to the tab.
let lastTabCheck = Date.now();
if (typeof document.addEventListener === 'function' && window.location) {
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && Date.now() - lastTabCheck > 300000) window.location.reload();
    lastTabCheck = Date.now();
  });
}
if (typeof window.setInterval === 'function' && window.location) {
  window.setInterval(() => {
    if (!document.hidden && Date.now() - lastTabCheck > 3600000) window.location.reload();
  }, 900000);
}
const rub = n => new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 0}).format(n) + ' ₽';
const num = n => new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 1}).format(n);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const snackMachines = data.snack_machines || [];
document.getElementById('snack-summary').textContent = `${num(snackMachines.length)} ТА · ${num(data.snack_sales || 0)} продаж`;
document.getElementById('snack-machines').innerHTML = snackMachines.map(machine => {
  const products = Object.entries(machine.products || {}).sort((a,b) => b[1] - a[1]);
  const details = products.slice(0, 5).map(([name,count]) => `<span>${esc(name)} · ${num(count)}</span>`).join('');
  return `<article class="snack-card"><div class="snack-card-head"><div><h3>${esc(machine.name)}</h3><small>ТА №${esc(machine.number)} · KiT ${esc(machine.id)}</small></div><strong>${num(machine.sales_count)}</strong></div><div class="snack-products">${details}${products.length > 5 ? `<span>Ещё ${num(products.length - 5)} позиций</span>` : ''}${!products.length ? '<span>Продаж за период нет</span>' : ''}</div></article>`;
}).join('') || '<div class="snack-card">Снековых ТА в реестре KiT пока нет.</div>';
const pick = (category, term) => data.catalog.find(p => p.category === category && (!term || p.name.toLowerCase().includes(term.toLowerCase()))) || null;
const products = [
  {key:'coffee',label:'Кофе TAKE 80/20',icon:'☕',perCup:9,monthly:0,pack:1000,unit:'г',capacity:30000,product:pick('coffee','TAKE 80/20')},
  {key:'milk-new',label:'Молоко «новая» · цена Spesso ориентировочная',icon:'◒',perCup:0,monthly:0,pack:1000,unit:'г',capacity:30000,product:pick('cream','Spesso')},
  {key:'cocoa',label:'Горячий шоколад / мокачино',icon:'▣',perCup:4,monthly:0,pack:1000,unit:'г',capacity:15000,product:pick('cocoa','DABB')},
  {key:'raf-banana',label:'Раф-смесь · клубника-банан',icon:'✿',perCup:1.5,monthly:0,pack:1000,unit:'г',capacity:15000,product:pick('raf','Клубника-банан')},
  {key:'raf-cherry',label:'Раф-смесь · вишня-миндаль',icon:'✿',perCup:1.5,monthly:0,pack:1000,unit:'г',capacity:15000,product:pick('raf','Вишня-миндаль')},
  {key:'raf-caramel',label:'Раф-смесь · карамель',icon:'✿',perCup:0,monthly:0,pack:1000,unit:'г',capacity:15000,product:pick('raf','Карамель')},
  {key:'raf-raspberry',label:'Раф-смесь · малина',icon:'✿',perCup:0,monthly:0,pack:1000,unit:'г',capacity:15000,product:pick('raf','Малиновый пломбир')},
  {key:'raf-fig',label:'Раф-смесь · инжир',icon:'✿',perCup:0,monthly:0,pack:1000,unit:'г',capacity:15000,product:pick('raf','Инжир')},
  {key:'raf-apricot',label:'Раф-смесь · абрикос',icon:'✿',perCup:0,monthly:0,pack:1000,unit:'г',capacity:15000,product:pick('raf','Абрикос-ваниль')},
  {key:'cups',label:'Стаканы крафт · 350 мл',icon:'◫',perCup:1,monthly:0,pack:25,unit:'шт.',capacity:1000,product:pick('cups','350 мл')},
  {key:'lids',label:'Крышки 90 мм',icon:'◕',perCup:1,monthly:0,pack:100,unit:'шт.',capacity:1000,product:pick('lids','ЧЕРНАЯ')},
  {key:'stirrers',label:'Размешиватели',icon:'╱',perCup:1,monthly:0,pack:250,unit:'шт.',capacity:1000,product:pick('stirrers','250 шт.')},
  {key:'straws',label:'Трубочки',icon:'╱',perCup:1,monthly:0,pack:500,unit:'шт.',capacity:1000,product:pick('straws')},
  {key:'syrup',label:'Сироп T&W · карамель, 1 л',icon:'♧',perCup:0,monthly:3,pack:1,unit:'бут.',capacity:3,product:pick('syrup','"Карамель" 1л')},
  {key:'sugar',label:'Сахар',icon:'◇',perCup:0,monthly:5000,pack:1000,unit:'г',capacity:5000,product:pick('sugar','Сахар')}
];
let days = 7;
let selected = 'all';
const orders = new window.IngredientOrders(window.localStorage);
orders.setSalesEvents(data.sales_events || [], data.sales_history_from, data.sales_history_gap);
const stockState = {};
const stockFor = (machineId, key) => Math.max(0, Number(stockState[machineId]?.[key]) || 0);
const machineEl = document.getElementById('machine');
machineEl.innerHTML = `<option value="all">Все кофейные аппараты · ${data.machines.length}</option>` + data.machines.map(m => `<option value="${esc(m.id)}">${esc(m.name)} · №${esc(m.number)} · ${num(m.sales_count)} продаж</option>`).join('');
machineEl.addEventListener('change', () => {selected=machineEl.value;render();});
document.querySelectorAll('.segmented button').forEach(button => button.addEventListener('click', () => {
  days=Number(button.dataset.days);
  document.querySelectorAll('.segmented button').forEach(b=>b.classList.toggle('selected',b===button));
  render();
}));
function forecast(){
  const machines=selected==='all'?data.machines:data.machines.filter(m=>m.id===selected);
  const active=machines.filter(m=>m.known_count>0);
  const drinks=machines.reduce((n,m)=>n+m.sales_count,0)*days/data.sales_days;
  const known=machines.reduce((n,m)=>n+m.known_count,0)*days/data.sales_days;
  const lines=products.map(item=>{
    let need=0, packs=0, fill=0, reserve=0;
    for(const machine of machines){
      if(machine.known_count===0)continue;
      const demand=item.monthly ? item.monthly*days/30 : (machine.ingredient_counts[item.key]||0)*days/data.sales_days;
      if(demand<=0)continue;
      const machinePacks=Math.ceil(demand/item.pack);
      const ordered=machinePacks*item.pack;
      need+=demand;packs+=machinePacks;
      fill+=Math.min(ordered,item.capacity);
      reserve+=Math.max(0,ordered-item.capacity);
    }
    packs=item.key==='syrup'?packs:Math.ceil(need/item.pack);
    fill=Math.min(packs*item.pack,fill);
    reserve=Math.max(0,packs*item.pack-fill);
    return {...item,need,packs,fill,reserve,cost:item.product?packs*item.product.price_rub:null};
  });
  return {machines,active,drinks,known,lines,total:lines.reduce((s,x)=>s+(x.cost||0),0),missing:lines.filter(x=>x.packs>0&&!x.product)};
}
function formatNeed(line){return line.unit==='г' ? `${num(line.need/1000)} кг` : `${num(line.need)} ${line.unit}`;}
function formatOrder(line){return `${num(line.packs)} ${line.unit==='бут.'?'бут.':'уп.'}`;}
function render(){
  const f=forecast();
  document.getElementById('metric-machines').textContent=f.machines.length;
  const machinesCaption=document.getElementById('metric-machines').nextElementSibling;
  if(machinesCaption)machinesCaption.textContent=`${f.active.length} с продажами по рецептурам «новая»`;
  document.getElementById('metric-sales').textContent=num(Math.round(f.drinks));
  const salesCaption=document.getElementById('metric-sales').nextElementSibling;
  if(salesCaption)salesCaption.textContent='операций за выбранный период';
  document.getElementById('metric-cost').textContent=rub(f.total);
  document.getElementById('cost-caption').textContent=f.missing.length?`без ${f.missing.length} позиций без цены · ${Math.round(f.known/f.drinks*100)||0}% продаж распознано`:`по каталогу · ${Math.round(f.known/f.drinks*100)||0}% продаж распознано`;
  document.getElementById('rows').innerHTML=f.lines.filter(x=>x.packs>0).map(x=>{
    const name=x.product?`<a href="${esc(x.product.url)}" target="_blank" rel="noopener">${esc(x.label)} ↗</a>`:esc(x.label);
    const descriptor=x.product?`${esc(x.product.name)} · ${rub(x.product.price_rub)}/уп.`:'Цена в каталоге не найдена';
    return `<div class="order-row"><div class="product"><div class="product-icon">${x.icon}</div><div><b>${name}</b><small title="${esc(descriptor)}">${descriptor}</small></div></div><div class="need">${formatNeed(x)}</div><div class="qty">${formatOrder(x)}</div><div class="${x.cost===null?'missing':'sum'}">${x.cost===null?'нет цены':rub(x.cost)}</div></div>`;
  }).join('') || '<div class="order-row">Нет продаж в архивном периоде. Заказ не сформирован.</div>';
  document.getElementById('total').textContent=rub(f.total);
  const cups=f.lines.find(x=>x.key==='cups');
  document.getElementById('summary-cups').textContent=num(Math.ceil(cups.need));
  document.getElementById('first-load').textContent=`${num(cups.fill)} шт.`;
  document.getElementById('reserve').textContent=`${num(cups.reserve)} шт.`;
}
document.getElementById('download').addEventListener('click',()=>{
  const f=forecast();
  const cells=[['Пилот прогноза ингредиентов','Управляющая франшиза','KiT 384502'],['Источник продаж',data.sales_window],['Распознано продаж',f.known],['Горизонт, дней',days],['Аппараты',selected==='all'?'Все':selected],['Товар','Потребность','Упаковок','Фасовка','Сумма, ₽','Ссылка на товар']];
  f.lines.filter(x=>x.packs>0).forEach(x=>cells.push([x.label,formatNeed(x),x.packs,`${x.pack} ${x.unit}`,x.cost??'нет цены',x.product?.url??'']));
  cells.push(['Итого по ценам каталога','','','',f.total],['Примечание','Только рецептуры «новая»; нулевой остаток; нераспознанные продажи исключены; молоко оценено по цене Spesso']);
  const csv='\ufeff'+cells.map(row=>row.map(cell=>'"'+String(cell).replaceAll('"','""')+'"').join(';')).join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download=`ingredient-order-${selected}-${days}d.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
});
render();
