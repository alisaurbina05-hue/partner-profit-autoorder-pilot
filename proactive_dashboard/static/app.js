"use strict";

const issueNames = {
  offline: "Нет связи более 10 минут",
  confirmed_offline: "KiT подтвердил отсутствие связи",
  power: "Отключено питание",
  payment: "Ошибка оплаты",
  bus: "Нет обмена по шине",
};
const statusNames = { online: "На связи", attention: "Проблема", unknown: "Нет данных" };
const state = { overview: null, filter: "all", search: "", selectedId: null, loading: false,
  view: "overview", history: null, incidents: null, historyError: "", historyFilter: "all", historySearch: "",
  period: "30", eventsNeedsCheck: false };
const byId = (id) => document.getElementById(id);

function moscowTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("ru-RU", { timeZone: "Europe/Moscow", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }).format(date);
}

function ageLabel(minutes) {
  if (minutes < 60) return `${minutes} мин назад`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} ч ${minutes % 60} мин назад`;
  return `${Math.floor(minutes / 1440)} дн ${Math.floor(minutes % 1440 / 60)} ч назад`;
}

function durationLabel(start, end = new Date()) {
  if (!start) return "Начало неизвестно";
  const from = new Date(start);
  const to = new Date(end);
  if (Number.isNaN(from.getTime()) || Number.isNaN(to.getTime()) || to < from) return "Длительность неизвестна";
  return ageLabel(Math.floor((to - from) / 60000)).replace(" назад", "");
}

function inPeriod(value) {
  if (state.period === "all") return true;
  const date = new Date(value);
  return !Number.isNaN(date.getTime()) && date >= new Date(Date.now() - Number(state.period) * 86400000);
}

function element(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value !== undefined) node.textContent = value;
  return node;
}

function setError(message) {
  const box = byId("error");
  box.textContent = message || "";
  box.hidden = !message;
}

function renderCounts() {
  const data = state.overview;
  if (!data) return;
  for (const key of ["total", "online", "attention", "unknown", "offline"]) {
    byId(`count-${key}`).textContent = String(data.counts[key]);
  }
  byId("updated").textContent = moscowTime(data.updated_at);
  byId("monitor-updated").textContent = `Монитор: ${moscowTime(data.monitor_checked_at)}`;
  byId("state-coverage").textContent = data.source === "monitor"
    ? `Резервный монитор: ${data.counts.total} аппаратов с сохранённым состоянием`
    : `Строк состояния KiT: ${data.counts.states}/${data.counts.total}`;
  byId("total-caption").textContent = data.source === "monitor" ? "из сохранённых; полный состав неизвестен" : "в компании";
  byId("export").disabled = false;
  byId("count-partners").textContent = String(data.partners?.filter((partner) => partner.monitoring_enabled).length || 0);
  const activeIssues = data.machines.reduce((count, machine) => count + machine.issues.length, 0);
  byId("overview-events").textContent = activeIssues
    ? `Активных ошибок: ${activeIssues}` : "Активных ошибок нет";
  byId("freshness").textContent = data.source === "monitor"
    ? `Резервный снимок монитора от ${moscowTime(data.updated_at)}. ${data.coverage_note || "Полный состав станций недоступен без KiT."}`
    : `KiT: проверено ${moscowTime(data.updated_at)} · ${data.counts.total} аппаратов · `
      + `${data.counts.missing_state} без строки состояния · ${data.counts.invalid_ping} без корректного отклика`;
}

function renderPartners() {
  const data = state.overview;
  if (!data) return;
  const partners = data.partners || [];
  byId("partner-count-label").textContent = `${partners.length} ${partners.length === 1 ? "ПАРТНЁР" : "ПАРТНЁРОВ"}`;
  const recent = (state.history || []).filter((event) => inPeriod(event.recorded_at));
  const sent = recent.filter((event) => event.action === "sent").length;
  const resolved = recent.filter((event) => event.action === "resolved").length;
  const activeIssues = data.machines.reduce((count, machine) => count + machine.issues.length, 0);
  const overview = byId("overview-partners");
  const list = byId("partners-list");
  overview.replaceChildren();
  list.replaceChildren();
  for (const partner of partners) {
    const isCurrent = partner.id === data.company?.id;
    const countText = isCurrent
      ? `${data.counts.total} аппаратов · ${data.counts.attention} требуют внимания`
      : "Источник данных ещё не подключён";
    const row = element("div", "overview-row");
    const title = element("div");
    title.append(element("strong", "", partner.name));
    title.append(element("small", "", `${partner.source} ID ${partner.id} · ${partner.monitoring_enabled ? "подключена" : "отключена"}`));
    row.append(title, element("span", "", countText));
    if (isCurrent) {
      const button = element("button", "secondary", "Станции →");
      button.type = "button";
      button.addEventListener("click", () => setView("stations"));
      row.append(button);
    }
    overview.append(row);
    const card = element("article", "partner-card");
    card.append(element("h3", "", partner.name));
    card.append(element("p", "", `${partner.source} ID ${partner.id} · доступ: локальный просмотр`));
    const stats = element("div", "partner-stats");
    for (const [label, value] of [["Аппаратов", isCurrent ? data.counts.total : "—"],
      ["Активных ошибок", isCurrent ? activeIssues : "—"],
      ["Уведомлений", isCurrent && state.history ? sent : "—"],
      ["Восстановлений", isCurrent && state.history ? resolved : "—"]]) {
      const stat = element("div");
      stat.append(element("strong", "", String(value)), element("span", "", label));
      stats.append(stat);
    }
    card.append(stats);
    list.append(card);
  }
}

function filteredMachines() {
  if (!state.overview) return [];
  return state.overview.machines.filter((machine) => {
    const matchesStatus = state.filter === "all" || machine.status === state.filter;
    const search = state.search.trim().toLocaleLowerCase("ru-RU");
    const matchesSearch = !search || `${machine.name} ${machine.id}`.toLocaleLowerCase("ru-RU").includes(search);
    return matchesStatus && matchesSearch;
  });
}

function renderTable() {
  const body = byId("stations");
  body.replaceChildren();
  const machines = filteredMachines();
  byId("shown").textContent = state.overview ? `Показано ${machines.length} из ${state.overview.machines.length}` : "Ожидание данных";
  if (!machines.length) {
    const tr = element("tr");
    const td = element("td", "empty", state.overview ? "Станции по этому запросу не найдены" : "Получаем данные KiT…");
    td.colSpan = 4;
    tr.append(td);
    body.append(tr);
    return;
  }
  for (const machine of machines) {
    const tr = element("tr", machine.id === state.selectedId ? "active" : "");
    tr.addEventListener("click", () => selectMachine(machine.id));
    const nameCell = element("td");
    nameCell.append(element("div", "station-name", machine.name));
    nameCell.append(element("div", "station-id", `№ ${machine.id}`));
    tr.append(nameCell);
    const statusCell = element("td");
    statusCell.append(element("span", `badge ${machine.status}`, statusNames[machine.status]));
    tr.append(statusCell);
    tr.append(element("td", "", moscowTime(machine.last_ping)));
    tr.append(element("td", "", machine.notification));
    body.append(tr);
  }
}

function renderDetails() {
  const box = byId("details");
  box.replaceChildren();
  const machine = state.overview?.machines.find((item) => item.id === state.selectedId);
  if (!machine) {
    box.className = "detail-empty";
    box.textContent = "Выберите станцию в таблице, чтобы увидеть её состояние.";
    return;
  }
  box.className = "";
  box.append(element("h3", "detail-name", machine.name));
  box.append(element("div", "detail-id", `Автомат № ${machine.id}`));
  const status = element("div", "detail-status");
  status.append(element("span", `badge ${machine.status}`, statusNames[machine.status]));
  box.append(status);
  const ping = machine.last_ping
    ? `${moscowTime(machine.last_ping)} · ${ageLabel(machine.minutes_since_ping)}`
    : machine.unknown_reason;
  const fields = [
    ["ПОСЛЕДНИЙ ОТКЛИК", ping],
    ["НАЧАЛО ПРОБЛЕМЫ", machine.issues.length
      ? (machine.issue_started_at ? `${moscowTime(machine.issue_started_at)} · ${durationLabel(machine.issue_started_at)}` : "Не зафиксировано")
      : "—"],
    ["УВЕДОМЛЕНИЕ", machine.notification],
  ];
  for (const [label, value] of fields) {
    const section = element("div", "detail-section");
    section.append(element("div", "label", label));
    section.append(element("div", "value", value));
    box.append(section);
  }
  const issues = element("div", "detail-section");
  issues.append(element("div", "label", "АКТИВНЫЕ ПРОБЛЕМЫ"));
  if (machine.issues.length) {
    machine.issues.forEach((issue) => issues.append(element("div", "issue", issueNames[issue] || issue)));
  } else {
    const message = machine.status === "unknown" ? "Нет данных для проверки" : "Ошибок не обнаружено";
    issues.append(element("div", "no-issue", message));
  }
  box.append(issues);
  box.append(element("div", "detail-note", "Отсутствие данных KiT не означает неисправность аппарата."));
}

function selectMachine(id) {
  state.selectedId = id;
  setView("stations");
  renderTable();
  renderDetails();
}

const viewText = {
  overview: ["Обзор сети", "Подключения и текущее состояние станций"],
  partners: ["Партнёры", "Подключённые компании в проактивном мониторинге"],
  events: ["События", "Текущие ошибки, требующие внимания"],
  stations: ["Станции", "Состояние аппаратов и отправленные уведомления"],
  history: ["История", "Журнал инцидентов мониторинга"],
  settings: ["Настройки правил", "Действующие условия отправки уведомлений"],
};

function setView(view) {
  if (!viewText[view]) return;
  state.view = view;
  byId("page-title").textContent = viewText[view][0];
  byId("page-subtitle").textContent = viewText[view][1];
  document.querySelectorAll("[data-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== view;
  });
  document.querySelectorAll(".nav[data-view]").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === view);
  });
}

function renderEvents() {
  const list = byId("events-list");
  list.replaceChildren();
  const all = state.overview?.machines.filter((item) => item.status === "attention") || [];
  const machines = all.filter((item) => !state.eventsNeedsCheck || item.needs_check);
  byId("events-count").textContent = state.overview
    ? `Показано ${machines.length} из ${all.length} · без подтверждённой отправки: ${all.filter((item) => item.needs_check).length}`
    : "Ожидание данных";
  if (!machines.length) {
    list.append(element("p", "panel-copy", state.overview
      ? (all.length ? "Все активные проблемы уже получили уведомление." : "Активных проблем нет.")
      : "Получаем данные…"));
    return;
  }
  for (const machine of machines) {
    const row = element("button", "event-row");
    row.type = "button";
    row.append(element("strong", "", machine.name));
    row.append(element("span", "", machine.issues.map((issue) => issueNames[issue] || issue).join(" · ")));
    const since = machine.issue_started_at
      ? `${moscowTime(machine.issue_started_at)} · ${durationLabel(machine.issue_started_at)}`
      : "время начала неизвестно";
    row.append(element("small", "", `№ ${machine.id} · ${since} · ${machine.notification}`));
    row.addEventListener("click", () => selectMachine(machine.id));
    list.append(row);
  }
}

function render() {
  renderCounts();
  renderPartners();
  renderTable();
  renderDetails();
  renderEvents();
  renderHistory();
}

function filteredHistory() {
  if (!state.incidents) return [];
  const search = state.historySearch.trim().toLocaleLowerCase("ru-RU");
  return state.incidents.filter((incident) => {
    const machine = state.overview?.machines.find((item) => item.id === incident.machine_id);
    const name = machine?.name || `Автомат № ${incident.machine_id}`;
    const matchesStatus = state.historyFilter === "all"
      || (state.historyFilter === "open" && !incident.resolved_at)
      || (state.historyFilter === "resolved" && !!incident.resolved_at)
      || (state.historyFilter === "notified" && !!incident.notified_at);
    return matchesStatus && (!search || `${name} ${incident.machine_id}`.toLocaleLowerCase("ru-RU").includes(search));
  });
}

function renderHistory() {
  const list = byId("history-list");
  list.replaceChildren();
  byId("export-history").disabled = !state.incidents?.length;
  if (state.historyError) {
    list.append(element("p", "panel-copy", state.historyError));
    return;
  }
  if (!state.incidents) {
    list.append(element("p", "panel-copy", "Загружаем журнал…"));
    return;
  }
  const events = filteredHistory();
  byId("history-shown").textContent = `Показано ${events.length} из ${state.incidents.length} инцидентов`;
  if (!events.length) {
    const message = state.incidents.length
      ? "По этим фильтрам инцидентов нет."
      : "Записей пока нет. Журнал начнёт пополняться при новых сбоях, уведомлениях и восстановлениях.";
    list.append(element("p", "panel-copy", message));
    return;
  }
  for (const incident of events) {
    const machine = state.overview?.machines.find((item) => item.id === incident.machine_id);
    const row = element(machine ? "button" : "div", `history-row ${incident.resolved_at ? "resolved" : "detected"}`);
    if (machine) {
      row.type = "button";
      row.addEventListener("click", () => selectMachine(incident.machine_id));
    }
    row.append(element("span", "history-time", moscowTime(incident.first_recorded_at)));
    const description = element("span", "history-description");
    description.append(element("strong", "", issueNames[incident.issue] || incident.issue));
    const timeline = [incident.started_at ? `Начало ${moscowTime(incident.started_at)}` : "Начало неизвестно",
      incident.notified_at ? `уведомлено ${moscowTime(incident.notified_at)}` : "уведомление не записано",
      incident.resolved_at ? `восстановлено ${moscowTime(incident.resolved_at)}` : "активно"];
    description.append(element("small", "", timeline.join(" · ")));
    if (incident.started_at && incident.resolved_at) {
      description.append(element("small", "", `Длительность: ${durationLabel(incident.started_at, incident.resolved_at)}`));
    }
    row.append(description);
    row.append(element("span", "history-machine", machine?.name || `Автомат № ${incident.machine_id}`));
    list.append(row);
  }
}

async function loadHistory() {
  try {
    const response = await fetch("/api/history", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok || !Array.isArray(data.events) || !Array.isArray(data.incidents)) throw new Error("history unavailable");
    state.history = data.events;
    state.incidents = data.incidents;
    state.historyError = "";
  } catch (_error) {
    state.history = null;
    state.incidents = null;
    state.historyError = "Не удалось загрузить локальный журнал. Повторите обновление.";
  }
  renderHistory();
  renderPartners();
}

async function loadOverview(force = false) {
  if (state.loading) return;
  state.loading = true;
  byId("refresh").disabled = true;
  byId("connection").textContent = "Обновляем данные";
  try {
    const response = await fetch(`/api/overview${force ? "?refresh=1" : ""}`, { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) {
      if (data.last_success) state.overview = data.last_success;
      const fallbackNote = data.last_success?.source === "monitor"
        ? " Показаны данные локального монитора на момент его последней проверки."
        : data.last_success ? " Показаны данные последнего успешного обновления." : "";
      setError(`${data.error || "Ошибка KiT"}${fallbackNote}`);
      byId("connection").classList.add("stale");
      byId("connection").textContent = data.last_success ? "Резервные данные" : "Данные недоступны";
      if (!data.last_success) byId("freshness").textContent = "KiT и локальный монитор сейчас не предоставили данные.";
    } else {
      state.overview = data;
      setError("");
      byId("connection").classList.remove("stale");
      byId("connection").textContent = "● Данные актуальны";
    }
    if (state.overview && !state.selectedId) {
      state.selectedId = state.overview.machines.find((machine) => machine.status === "attention")?.id || state.overview.machines[0]?.id || null;
    }
    render();
  } catch (_error) {
    setError("Не удалось связаться с локальным дашбордом. Повторите обновление.");
    byId("connection").classList.add("stale");
    byId("connection").textContent = "Нет связи с дашбордом";
    byId("freshness").textContent = "Источник данных недоступен.";
  } finally {
    state.loading = false;
    byId("refresh").disabled = false;
  }
}

function csvCell(value) {
  let valueText = String(value ?? "");
  if (/^\s*[=+\-@]/.test(valueText)) valueText = `'${valueText}`;
  return `"${valueText.replaceAll('"', '""')}"`;
}

function exportCsv() {
  if (!state.overview) return;
  const rows = [["Номер", "Станция", "Состояние", "Проблемы", "Последний отклик", "Уведомление"]];
  for (const machine of filteredMachines()) {
    rows.push([
      machine.id, machine.name, statusNames[machine.status],
      machine.issues.map((issue) => issueNames[issue] || issue).join("; "),
      moscowTime(machine.last_ping), machine.notification,
    ]);
  }
  const csv = rows.map((row) => row.map(csvCell).join(";")).join("\r\n");
  const blob = new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = element("a");
  link.href = url;
  link.download = "proactive-stations.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportHistoryCsv() {
  if (!state.incidents?.length) return;
  const rows = [["Номер станции", "Станция", "Проблема", "Начало", "Уведомление", "Восстановление", "Длительность"]];
  for (const incident of filteredHistory()) {
    const machine = state.overview?.machines.find((item) => item.id === incident.machine_id);
    rows.push([incident.machine_id, machine?.name || `Автомат № ${incident.machine_id}`,
      issueNames[incident.issue], incident.started_at ? moscowTime(incident.started_at) : "Неизвестно",
      moscowTime(incident.notified_at), moscowTime(incident.resolved_at),
      incident.started_at && incident.resolved_at ? durationLabel(incident.started_at, incident.resolved_at) : "Неизвестно"]);
  }
  const csv = rows.map((row) => row.map(csvCell).join(";")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
  const link = element("a");
  link.href = url;
  link.download = "proactive-history.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId("refresh").addEventListener("click", () => { loadOverview(true); loadHistory(); });
document.querySelectorAll(".nav[data-view]").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.view));
});
document.querySelectorAll(".open-view").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.target));
});
byId("export").addEventListener("click", exportCsv);
byId("export-history").addEventListener("click", exportHistoryCsv);
byId("period-filter").addEventListener("change", (event) => {
  state.period = event.target.value;
  renderPartners();
});
byId("events-needs-check").addEventListener("change", (event) => {
  state.eventsNeedsCheck = event.target.checked;
  renderEvents();
});
byId("history-search").addEventListener("input", (event) => {
  state.historySearch = event.target.value;
  renderHistory();
});
byId("history-filter").addEventListener("change", (event) => {
  state.historyFilter = event.target.value;
  renderHistory();
});
byId("search").addEventListener("input", (event) => {
  state.search = event.target.value;
  renderTable();
});
document.querySelectorAll(".filter").forEach((button) => button.addEventListener("click", () => {
  state.filter = button.dataset.filter;
  document.querySelectorAll(".filter").forEach((item) => item.classList.toggle("selected", item === button));
  renderTable();
}));
setView("overview");
loadOverview();
loadHistory();
setInterval(() => { loadOverview(); loadHistory(); }, 300000);
