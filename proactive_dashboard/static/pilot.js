"use strict";

const $ = (id) => document.getElementById(id);
const node = (tag, className, value) => {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (value !== undefined) item.textContent = value;
  return item;
};
const fmt = (value) => {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("ru-RU", {timeZone:"Europe/Moscow",day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"}).format(date);
};

async function refresh() {
  $("refresh").disabled = true;
  $("error").hidden = true;
  try {
    const response = await fetch("/api/pilot", {cache:"no-store"});
    if (!response.ok) throw new Error("Не удалось получить данные пилота");
    const data = await response.json();
    if (!["observation_only", "live"].includes(data.mode)) throw new Error("Неизвестный режим пилота");
    $("mode-description").textContent = data.partner_delivery_enabled
      ? "Адресная отправка включена. Показаны предполагаемые и фактически отправленные сообщения."
      : "Считаем сообщения, которые система отправила бы партнёрам. Отправка партнёрам выключена.";
    $("actual-count").textContent = `Отправлено: ${data.totals.sent_24h}; отложено: ${data.totals.delivery_deferred_24h}; заблокировано: ${data.totals.delivery_blocked_24h}; результат неизвестен: ${data.totals.delivery_unknown_24h}`;
    $("partners-count").textContent = data.totals.partners;
    $("machines-count").textContent = data.totals.machines;
    $("daily-count").textContent = data.totals.would_alerts_24h;
    $("all-count").textContent = data.totals.would_alerts_all;
    const last = data.latest_poll?.checked_at;
    const stale = !last || Date.now() - new Date(last).getTime() > 30 * 60 * 1000;
    $("freshness").textContent = last
      ? `Последний опрос KiT: ${fmt(last)} · ${data.latest_poll.states}/${data.latest_poll.machines} аппаратов с состоянием${stale ? " · ДАННЫЕ УСТАРЕЛИ" : ""}`
      : "Опрос KiT ещё не выполнялся; данные пока не собраны";
    $("freshness").classList.toggle("stale", stale);

    const tbody = $("partner-rows");
    tbody.replaceChildren();
    for (const partner of data.partners) {
      const tr = node("tr");
      const types = Object.entries(partner.by_issue_24h)
        .map(([issue, count]) => `${data.issues[issue] || issue}: ${count}`).join(" · ") || "—";
      for (const value of [partner.name, partner.channel, partner.machines,
        partner.attention, partner.would_alerts_24h, partner.sent_24h,
        partner.delivery_blocked_24h, partner.would_alerts_all, types]) {
        tr.append(node("td", "", String(value)));
      }
      tbody.append(tr);
    }

    const list = $("recent-alerts");
    list.replaceChildren();
    if (!data.recent_alerts.length) list.append(node("p", "empty-log", "Новых эпизодов после начала теста пока нет."));
    const names = new Map(data.partners.map((partner) => [partner.slug, partner.name]));
    for (const alert of data.recent_alerts.slice(0, 50)) {
      const row = node("div", "recent-alert");
      row.append(node("small", "", fmt(alert.recorded_at)),
        node("strong", "", names.get(alert.partner_key) || alert.partner_key),
        node("span", "", `ТА ${alert.machine_id}`),
        node("span", "issue-name", data.issues[alert.issue] || alert.issue));
      list.append(row);
    }
  } catch (error) {
    $("error").textContent = error.message || "Ошибка загрузки";
    $("error").hidden = false;
  } finally {
    $("refresh").disabled = false;
  }
}

$("refresh").addEventListener("click", refresh);
refresh();
setInterval(refresh, 5 * 60 * 1000);
