"use strict";

/* SplitSmart frontend: plain JavaScript, no build step.
   It talks to the same FastAPI server it is served from, so there is no CORS to configure.
   User-provided text is only ever added with textContent (see el()), never innerHTML,
   so a malicious group or expense name cannot inject HTML or scripts. */

const $ = (id) => document.getElementById(id);
const PAGE_SIZE = 10;
const TOKEN_KEY = "splitsmart_token";

const state = {
  token: localStorage.getItem(TOKEN_KEY),
  me: null,
  groups: [],
  groupId: null,
  group: null,       // {id, name, created_by, members: [{id, name, email}]}
  expenses: [],
  expenseTotal: 0,
  mode: "login",     // "login" or "register"
  editing: null,     // the expense being edited, or null when adding a new one
  tab: "overview",
  totals: {},        // last total shown per group, so the number counts up from it
  settled: {},       // was each group fully settled the last time we looked?
};

/* ---------- small helpers ---------- */

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function fill(container, ...children) {
  container.textContent = "";
  for (const child of children.flat()) if (child) container.append(child);
}

function debounce(fn, ms) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

function initials(name) {
  const parts = String(name).trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const first = parts[0][0].toUpperCase();
  return parts.length > 1 ? first + parts[parts.length - 1][0].toUpperCase() : first;
}

/* A coloured circle with the person's initials. The colour comes from the user id,
   so the same person always gets the same colour. */
function avatar(name, userId, small = false) {
  return el("span", {
    class: `avatar c${Math.abs(userId) % 8}${small ? " sm" : ""}`,
    "aria-hidden": "true",
  }, initials(name));
}

/* A friendly emoji picked from words in the description. Just for looks. */
const ICON_RULES = [
  [/movie|cinema|film|show|concert|party|game|park|club/i, "🎬"],
  [/flight|airport|airline/i, "✈️"],
  [/train|metro|railway/i, "🚆"],
  [/cab|taxi|uber|ola|bus|auto|fuel|petrol|diesel|toll|parking|ride/i, "🚕"],
  [/hotel|stay|hostel|room|rent|airbnb|resort|villa/i, "🏨"],
  [/dinner|lunch|breakfast|food|meal|restaurant|cafe|pizza|snack|drink|coffee|tea|biryani|brunch|bar/i, "🍽️"],
  [/shop|gift|cloth|mall|grocer|market|vegetable|mart/i, "🛍️"],
  [/bill|electric|wifi|internet|recharge|water|gas|subscription|netflix|phone/i, "💡"],
  [/ticket|entry|museum|trek|tour|safari/i, "🎟️"],
];

function iconFor(description) {
  const rule = ICON_RULES.find(([pattern]) => pattern.test(description));
  return rule ? rule[1] : "🧾";
}

function barLevel(amount, max) {
  return Math.max(amount > 0 ? 1 : 0, Math.round((amount / max) * 10));
}

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

function dayLabel(text) {
  const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const days = Math.round((startOfDay(new Date()) - startOfDay(parseServerDate(text))) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return formatDate(text);
}

/* Counts a number up (or down) to its new value, so changes catch the eye. */
function countUp(node, from, to) {
  const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce || from === to || typeof requestAnimationFrame !== "function") {
    node.textContent = formatPaise(to);
    return;
  }
  let started = null;
  const step = (now) => {
    if (started === null) started = now;
    const progress = Math.min(1, (now - started) / 700);
    const eased = 1 - Math.pow(1 - progress, 3);
    node.textContent = formatPaise(Math.round(from + (to - from) * eased));
    if (progress < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* Grey shimmering placeholders shown while a group loads. */
function skeletonRows(count) {
  return Array.from({ length: count }, () => el("li", { class: "skel-row", "aria-hidden": "true" },
    el("span", { class: "skel round" }),
    el("span", { class: "skel line" })));
}

function formatPaise(paise) {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  const rupees = Math.floor(abs / 100).toLocaleString("en-IN");
  return `${sign}₹${rupees}.${String(abs % 100).padStart(2, "0")}`;
}

/* "123.45" -> 12345. Done with string maths so floating point never touches money. */
function parseRupeesToPaise(text) {
  const match = /^\s*(\d+)(?:\.(\d{1,2}))?\s*$/.exec(text);
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0"));
}

function parseServerDate(text) {
  // Some databases return timestamps without a timezone; they are UTC.
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text : `${text}Z`);
}

function formatDate(text) {
  return parseServerDate(text).toLocaleDateString("en-IN", {
    day: "numeric", month: "short", year: "numeric",
  });
}

let toastTimer;
function toast(message, bad = false) {
  const box = $("toast");
  box.textContent = message;
  box.className = bad ? "toast bad" : "toast";
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 3500);
}

async function busy(button, task) {
  button.disabled = true;
  try {
    return await task();
  } finally {
    button.disabled = false;
  }
}

/* A button that needs two clicks, so a delete is never one accidental tap. */
function confirmButton(label, onConfirm) {
  const button = el("button", { class: "btn small danger", type: "button" }, label);
  let timer;
  button.addEventListener("click", async () => {
    if (button.dataset.armed) {
      clearTimeout(timer);
      await onConfirm();
      return;
    }
    button.dataset.armed = "1";
    button.textContent = "Sure?";
    timer = setTimeout(() => {
      delete button.dataset.armed;
      button.textContent = label;
    }, 3000);
  });
  return button;
}

/* ---------- API ---------- */

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function errorMessage(data, response) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => String(item.msg).replace(/^Value error, /, "")).join("; ");
  }
  return `Request failed (${response.status})`;
}

async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  let payload;
  if (form) {
    headers["Content-Type"] = "application/x-www-form-urlencoded";
    payload = new URLSearchParams(form).toString();
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(path, { method, headers, body: payload });
  } catch (error) {
    throw new ApiError("Cannot reach the server. Check your connection.", 0);
  }

  if (response.status === 401 && state.token && path !== "/auth/login") {
    logout();
    throw new ApiError("Your session expired. Please log in again.", 401);
  }
  if (response.status === 204) return { data: null, response };

  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(errorMessage(data, response), response.status);
  return { data, response };
}

/* ---------- auth ---------- */

function setMode(mode) {
  state.mode = mode;
  const registering = mode === "register";
  $("auth-title").textContent = registering ? "Create your account" : "Welcome back";
  $("auth-sub").textContent = registering
    ? "Start splitting in under a minute."
    : "Sign in to pick up right where your group left off.";
  $("name-row").hidden = !registering;
  $("auth-name").required = registering;
  $("auth-password").autocomplete = registering ? "new-password" : "current-password";
  $("auth-form").querySelector(".btn-label").textContent = registering ? "Create account" : "Sign in";
  $("auth-switch-text").textContent = registering ? "Already have an account?" : "New to SplitSmart?";
  $("auth-toggle").textContent = registering ? "Sign in" : "Create an account";
  $("auth-error").hidden = true;
}

async function login(email, password) {
  const { data } = await api("/auth/login", { method: "POST", form: { username: email, password } });
  state.token = data.access_token;
  localStorage.setItem(TOKEN_KEY, state.token);
}

async function handleAuthSubmit(event) {
  event.preventDefault();
  const email = $("auth-email").value.trim();
  const password = $("auth-password").value;
  const button = event.submitter || $("auth-form").querySelector("button[type=submit]");
  $("auth-error").hidden = true;
  await busy(button, async () => {
    try {
      if (state.mode === "register") {
        await api("/auth/register", {
          method: "POST",
          body: { name: $("auth-name").value.trim(), email, password },
        });
      }
      await login(email, password);
      $("auth-password").value = "";
      await startApp();
    } catch (error) {
      $("auth-error").textContent = error.message;
      $("auth-error").hidden = false;
    }
  });
}

function logout() {
  state.token = null;
  state.me = null;
  state.groups = [];
  state.groupId = null;
  state.group = null;
  localStorage.removeItem(TOKEN_KEY);
  showAuth();
}

function showAuth() {
  $("auth-view").hidden = false;
  $("app-view").hidden = true;
  $("topnav").hidden = true;
}

async function startApp() {
  const { data } = await api("/auth/me");
  state.me = data;
  $("whoami").textContent = data.name;
  const meAvatar = $("me-avatar");
  meAvatar.className = `avatar sm c${Math.abs(data.id) % 8}`;
  meAvatar.textContent = initials(data.name);
  $("auth-view").hidden = true;
  $("app-view").hidden = false;
  $("topnav").hidden = false;
  await loadGroups();
}

/* ---------- groups ---------- */

async function loadGroups() {
  const { data } = await api("/groups");
  state.groups = data;
  renderGroups();
  if (state.groupId && !data.some((group) => group.id === state.groupId)) {
    state.groupId = null;
  }
  if (state.groupId) await selectGroup(state.groupId);
  else showGroupView(false);
}

function renderGroups() {
  if (state.groups.length === 0) {
    fill($("group-list"), el("li", { class: "muted small" }, "No groups yet. Create your first one below."));
    return;
  }
  fill(
    $("group-list"),
    state.groups.map((group) => el("li", {},
      el("button", {
        type: "button",
        "data-initial": initials(group.name),
        "aria-current": group.id === state.groupId ? "true" : "false",
        onclick: () => selectGroup(group.id),
      }, group.name))),
  );
}

function showGroupView(show) {
  $("group-view").hidden = !show;
  $("empty-state").hidden = show;
  $("fab").hidden = !show;
}

function showTab(name) {
  state.tab = name;
  for (const button of document.querySelectorAll(".tab")) {
    button.setAttribute("aria-selected", String(button.dataset.tab === name));
  }
  for (const panel of document.querySelectorAll(".tab-panel")) {
    panel.hidden = panel.id !== `tab-${name}`;
  }
}

async function selectGroup(groupId) {
  if (groupId !== state.groupId) {
    resetFilters();
    showTab("overview");
    for (const id of ["balances", "settle", "recent", "expenses", "payments"]) {
      fill($(id), skeletonRows(id === "balances" ? 3 : 2));
    }
  }
  state.groupId = groupId;
  renderGroups();
  showGroupView(true);
  await refreshGroup();
}

function memberName(userId) {
  const member = state.group && state.group.members.find((m) => m.id === userId);
  return member ? member.name : `User ${userId}`;
}

const FILTER_FIELDS = ["f-payer", "f-min", "f-max", "f-from", "f-to", "f-currency", "f-split"];

/* The filters the user has set, as URL parameters. Empty fields are left out. */
function filterParams() {
  const params = new URLSearchParams();
  if ($("f-payer").value) params.set("paid_by", $("f-payer").value);
  const min = parseRupeesToPaise($("f-min").value);
  if (min !== null) params.set("min_amount_paise", min);
  const max = parseRupeesToPaise($("f-max").value);
  if (max !== null) params.set("max_amount_paise", max);
  if ($("f-from").value) params.set("date_from", $("f-from").value);
  if ($("f-to").value) params.set("date_to", $("f-to").value);
  if ($("f-currency").value) params.set("currency", $("f-currency").value);
  if ($("f-split").value) params.set("split_type", $("f-split").value);
  return params;
}

function updateFilterBadge() {
  const count = [...filterParams().keys()].length;
  $("filter-count").textContent = String(count);
  $("filter-count").hidden = count === 0;
}

function resetFilters() {
  for (const id of FILTER_FIELDS) $(id).value = "";
  $("search").value = "";
  updateFilterBadge();
}

function fillPayerFilter() {
  const chosen = $("f-payer").value;
  fill(
    $("f-payer"),
    el("option", { value: "" }, "Anyone"),
    state.group.members.map((member) => el("option", { value: member.id }, member.name)),
  );
  $("f-payer").value = state.group.members.some((m) => String(m.id) === chosen) ? chosen : "";
}

function expenseQuery(skip) {
  const params = filterParams();
  params.set("limit", PAGE_SIZE);
  params.set("skip", skip);
  params.set("sort", $("sort").value);
  const text = $("search").value.trim();
  if (text) params.set("q", text);
  return params.toString();
}

async function refreshGroup() {
  const groupId = state.groupId;
  try {
    const [group, stats, balances, settle, payments, recent, week] = await Promise.all([
      api(`/groups/${groupId}`),
      api(`/groups/${groupId}/stats`),
      api(`/groups/${groupId}/balances`),
      api(`/groups/${groupId}/settle`),
      api(`/groups/${groupId}/payments?limit=20`),
      api(`/groups/${groupId}/expenses?limit=5`),
      api(`/groups/${groupId}/expenses?limit=100`),
    ]);
    if (groupId !== state.groupId) return;  // the user already switched to another group
    state.group = group.data;
    $("group-title").textContent = group.data.name;
    $("greeting-text").textContent = `${greeting()}, ${state.me.name.split(" ")[0]} 👋`;
    $("greeting-sub").textContent = `Here is where ${group.data.name} stands today.`;
    renderMembers();
    renderHeroMembers();
    renderDangerZone();
    fillPayerFilter();
    renderStats(stats.data);
    renderMeSummary(balances.data, settle.data);
    renderSpending(stats.data);
    renderTimeline(week.data);
    renderBalances(balances.data);
    renderSettle(settle.data);
    renderPayments(payments.data);
    renderRecent(recent.data);
    $("tab-expense-count").textContent = String(stats.data.expense_count);
    $("tab-expense-count").hidden = stats.data.expense_count === 0;
    await loadExpenses(true);
  } catch (error) {
    toast(error.message, true);
  }
}

/* Only the person who created a group may delete it. */
function renderDangerZone() {
  const isCreator = state.group.created_by === state.me.id;
  $("danger-zone").hidden = !isCreator;
  fill($("delete-group-slot"), isCreator ? confirmButton("Delete this group", deleteGroup) : null);
}

async function deleteGroup() {
  try {
    await api(`/groups/${state.groupId}`, { method: "DELETE" });
    toast("Group deleted");
    state.groupId = null;
    state.group = null;
    await loadGroups();
  } catch (error) {
    toast(error.message, true);
  }
}

async function copyInvite() {
  const message = `Hey! I'm splitting "${state.group.name}" on SplitSmart. Sign up here and I'll add you: ${window.location.origin}/app/`;
  try {
    await navigator.clipboard.writeText(message);
    toast("Invite message copied");
  } catch (error) {
    toast(`Could not copy automatically. Here it is: ${message}`, true);
  }
}

/* Bars for the last seven days, drawn with SVG. Tap or hover a bar to see its amount. */
function renderTimeline(expenses) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(today);
    date.setDate(today.getDate() - (6 - index));
    return { date, key: date.toDateString(), total: 0 };
  });
  const byKey = new Map(days.map((day) => [day.key, day]));
  for (const expense of expenses) {
    const when = parseServerDate(expense.created_at);
    const day = byKey.get(new Date(when.getFullYear(), when.getMonth(), when.getDate()).toDateString());
    if (day) day.total += expense.amount_paise;
  }

  const weekTotal = days.reduce((sum, day) => sum + day.total, 0);
  if (weekTotal === 0) {
    fill($("timeline"), el("p", { class: "muted small" }, "No spending in the last 7 days."));
    return;
  }

  const max = Math.max(...days.map((day) => day.total));
  const bars = days.flatMap((day, index) => {
    const x = 14 + index * 38;
    const height = day.total === 0 ? 3 : Math.max(6, Math.round((day.total / max) * 78));
    const label = day.date.toLocaleDateString("en-IN", { weekday: "short" });
    const classes = ["tbar", index === 6 ? "today" : "", day.total === 0 ? "empty" : ""].join(" ").trim();
    return [
      svgEl("rect", { class: classes, x, y: 100 - height, width: 26, height, rx: 8 },
        svgEl("title", {}, `${label}: ${formatPaise(day.total)}`)),
      day.total > 0
        ? svgEl("text", { class: "tval", x: x + 13, y: 100 - height - 5, "text-anchor": "middle" },
          `₹${Math.round(day.total / 100).toLocaleString("en-IN")}`)
        : null,
      svgEl("text", { class: "tlabel", x: x + 13, y: 118, "text-anchor": "middle" }, label),
    ];
  });

  const chart = svgEl("svg", { class: "timeline-svg", viewBox: "0 0 280 126", role: "img",
    "aria-label": "Spending per day for the last seven days" }, bars);
  fill(
    $("timeline"),
    el("div", { class: "timeline-total" }, el("strong", {}, formatPaise(weekTotal)), " in the last 7 days"),
    chart,
  );
}

/* A short burst of confetti, for the moment a group becomes fully settled. */
function burstConfetti() {
  const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) return;
  const box = el("div", { class: "confetti", "aria-hidden": "true" },
    Array.from({ length: 18 }, (_, index) => el("i", { class: `piece p${index % 6}` })));
  document.body.append(box);
  setTimeout(() => box.remove(), 2800);
}

function trackSettled(steps) {
  const settledNow = steps.length === 0 && (state.totals[state.groupId] ?? 0) > 0;
  const before = state.settled[state.groupId];
  state.settled[state.groupId] = settledNow;
  if (settledNow && before === false) burstConfetti();
}

function scrollToSettle() {
  showTab("overview");
  const card = $("settle-card");
  if (card.scrollIntoView) card.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* Overlapping avatars of everyone in the group. */
function renderHeroMembers() {
  const members = state.group.members;
  const shown = members.slice(0, 5);
  fill(
    $("hero-members"),
    shown.map((member) => avatar(member.name, member.id, true)),
    members.length > shown.length ? el("span", { class: "avatar sm more" }, `+${members.length - shown.length}`) : null,
  );
}

/* The most useful thing on the page: what do *I* owe, or what am I owed? */
function renderMeSummary(balances, steps) {
  // A brand-new group: invite the user to add the first expense instead of showing zeros.
  if ((state.totals[state.groupId] ?? 0) === 0) {
    fill(
      $("me-summary"),
      el("div", { class: "summary-card cta" },
        el("span", { class: "summary-icon", "aria-hidden": "true" }, "🧾"),
        el("div", { class: "summary-text" },
          el("div", { class: "summary-title" }, "No expenses yet"),
          el("div", { class: "item-sub" }, "Add your first expense and SplitSmart does the maths.")),
        el("div", { class: "summary-actions" },
          el("button", { class: "btn primary", type: "button", onclick: () => openExpenseDialog() }, "Add the first expense"))),
    );
    return;
  }

  const mine = balances.find((row) => row.user_id === state.me.id);
  const net = mine ? mine.balance_paise : 0;
  let kind = "zero";
  let title = "You're all settled up";
  let detail = "Nothing to pay or collect right now.";
  let emoji = "✅";
  if (net > 0) {
    kind = "pos";
    title = "You are owed";
    emoji = "💰";
    detail = steps.filter((step) => step.to_user_id === state.me.id)
      .map((step) => `${step.from_name} ${formatPaise(step.amount_paise)}`).join("  ·  ");
  } else if (net < 0) {
    kind = "neg";
    title = "You owe";
    emoji = "💸";
    detail = steps.filter((step) => step.from_user_id === state.me.id)
      .map((step) => `Pay ${step.to_name} ${formatPaise(step.amount_paise)}`).join("  ·  ");
  }
  fill(
    $("me-summary"),
    el("div", { class: `summary-card ${kind}` },
      el("span", { class: "summary-icon", "aria-hidden": "true" }, emoji),
      el("div", { class: "summary-text" },
        el("div", { class: "summary-title" }, title),
        net === 0 ? null : el("div", { class: "summary-amount" }, formatPaise(Math.abs(net))),
        el("div", { class: "item-sub" }, detail)),
      el("div", { class: "summary-actions" },
        net < 0 ? el("button", { class: "btn primary", type: "button", onclick: scrollToSettle }, "See who to pay") : null,
        el("button", { class: net < 0 ? "btn" : "btn primary", type: "button", onclick: () => openExpenseDialog() }, "+ Add expense"))),
  );
}

function renderMembers() {
  fill(
    $("members"),
    state.group.members.map((member) => el("li", {},
      el("div", { class: "lead" },
        avatar(member.name, member.id),
        el("div", { class: "item-main" },
          el("div", { class: "item-title" }, member.name),
          el("div", { class: "item-sub" }, member.email))),
      member.id === state.group.created_by ? el("span", { class: "chip" }, "creator") : null)),
  );
}

function heroStat(label, value, hint, big = false) {
  return el("div", { class: big ? "hero-stat big" : "hero-stat" },
    el("div", { class: "label" }, label),
    el("div", { class: "value" }, value),
    hint ? el("div", { class: "hint" }, hint) : null);
}

function renderStats(stats) {
  const biggest = stats.largest_expense;
  const total = stats.total_spent_paise;
  const from = state.totals[state.groupId] ?? 0;
  state.totals[state.groupId] = total;
  fill(
    $("stats"),
    heroStat("Total spent", formatPaise(from), null, true),
    heroStat("Expenses", String(stats.expense_count)),
    heroStat("Members", String(state.group.members.length)),
    heroStat("Biggest", biggest ? formatPaise(biggest.amount_paise) : "–", biggest ? biggest.description : "No expenses yet"),
  );
  countUp($("stats").querySelector(".hero-stat.big .value"), from, total);
}

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  for (const child of children.flat()) if (child) node.append(child);
  return node;
}

/* A donut chart drawn with SVG circles. The circle's circumference is about 100, so the
   length of each coloured arc equals that person's percentage. No chart library needed. */
function renderSpending(stats) {
  const total = stats.total_spent_paise;
  const payers = stats.members.filter((member) => member.paid_paise > 0);
  if (total === 0 || payers.length === 0) {
    fill($("spending"), el("p", { class: "muted small" }, "Add an expense to see who paid for what."));
    return;
  }

  let used = 0;
  const arcs = payers.map((member) => {
    const percent = (member.paid_paise / total) * 100;
    const arc = svgEl("circle", {
      class: `slice c${member.user_id % 8}`,
      cx: 21, cy: 21, r: 15.915,
      "stroke-dasharray": `${percent.toFixed(3)} ${(100 - percent).toFixed(3)}`,
      "stroke-dashoffset": (-used).toFixed(3),
    });
    used += percent;
    return arc;
  });

  fill(
    $("spending"),
    el("div", { class: "donut-wrap" },
      el("div", { class: "donut" },
        svgEl("svg", { viewBox: "0 0 42 42", "aria-hidden": "true" },
          svgEl("circle", { class: "track", cx: 21, cy: 21, r: 15.915 }), arcs),
        el("div", { class: "donut-center" },
          el("span", { class: "label" }, "Total"),
          el("span", { class: "value" }, formatPaise(total)))),
      el("ul", { class: "legend" },
        payers.map((member) => el("li", {},
          el("span", { class: `dot c${member.user_id % 8}` }),
          el("span", { class: "who" }, member.name),
          el("span", { class: "what" },
            `${formatPaise(member.paid_paise)} · ${Math.round((member.paid_paise / total) * 100)}%`))))),
    renderPaidVsShare(stats),
  );
}

/* For each person: what they paid next to what their fair share was. */
function renderPaidVsShare(stats) {
  const max = Math.max(1, ...stats.members.flatMap((member) => [member.paid_paise, member.share_paise]));
  return el("div", { class: "paid-share" },
    el("h4", {}, "Paid vs fair share"),
    stats.members.map((member) => el("div", { class: "ps-row" },
      el("div", { class: "ps-name" }, member.name),
      el("div", { class: "bar" }, el("span", { class: `paid w${barLevel(member.paid_paise, max)}` })),
      el("div", { class: "bar" }, el("span", { class: `share w${barLevel(member.share_paise, max)}` })),
      el("div", { class: "item-sub" }, `Paid ${formatPaise(member.paid_paise)} · Share ${formatPaise(member.share_paise)}`))),
    el("div", { class: "ps-legend" },
      el("span", {}, el("i", { class: "swatch paid" }), "Paid"),
      el("span", {}, el("i", { class: "swatch share" }), "Fair share")));
}

function renderBalances(balances) {
  const max = Math.max(1, ...balances.map((row) => Math.abs(row.balance_paise)));
  fill(
    $("balances"),
    balances.map((row) => {
      const kind = row.balance_paise > 0 ? "pos" : row.balance_paise < 0 ? "neg" : "zero";
      const words = row.balance_paise > 0 ? "gets back" : row.balance_paise < 0 ? "owes" : "settled up";
      const level = barLevel(Math.abs(row.balance_paise), max);
      return el("li", {},
        el("div", { class: "lead" },
          avatar(row.name, row.user_id),
          el("div", { class: "item-main" },
            el("div", { class: "item-title" }, row.name),
            el("div", { class: "item-sub" }, words),
            kind === "zero" ? null : el("div", { class: "bar" }, el("span", { class: `${kind} w${level}` })))),
        el("span", { class: `pill ${kind}` }, formatPaise(Math.abs(row.balance_paise))));
    }),
  );
}

function renderSettle(steps) {
  trackSettled(steps);
  if (steps.length === 0) {
    fill($("settle"), el("li", { class: "settled" },
      el("div", { class: "big-emoji" }, "🎉"),
      el("strong", {}, "Everyone is settled up")));
    return;
  }
  fill(
    $("settle"),
    steps.map((step) => el("li", {},
      el("div", { class: "lead" },
        avatar(step.from_name, step.from_user_id, true),
        el("span", { class: "arrow", "aria-hidden": "true" }, "→"),
        avatar(step.to_name, step.to_user_id, true),
        el("div", { class: "item-main" },
          el("div", { class: "item-title" }, `${step.from_name} pays ${step.to_name}`),
          el("div", { class: "item-sub" }, formatPaise(step.amount_paise)))),
      step.from_user_id === state.me.id
        ? el("button", {
          class: "btn small primary",
          type: "button",
          onclick: (event) => recordPayment(event.currentTarget, step),
        }, "Mark as paid")
        : el("span", { class: "pill plain" }, formatPaise(step.amount_paise)))),
  );
}

async function recordPayment(button, step) {
  await busy(button, async () => {
    try {
      await api(`/groups/${state.groupId}/payments`, {
        method: "POST",
        body: { to_user_id: step.to_user_id, amount_paise: step.amount_paise },
      });
      toast(`Recorded ${formatPaise(step.amount_paise)} paid to ${step.to_name}`);
      await refreshGroup();
    } catch (error) {
      toast(error.message, true);
    }
  });
}

function renderPayments(payments) {
  if (payments.length === 0) {
    fill($("payments"), el("li", {}, el("span", { class: "muted small" }, "No payments recorded yet. When someone pays back, it shows up here.")));
    return;
  }
  fill(
    $("payments"),
    payments.map((payment) => {
      const canUndo = [payment.from_user_id, state.group.created_by].includes(state.me.id);
      return el("li", {},
        el("div", { class: "lead" },
          el("span", { class: "icon pay", "aria-hidden": "true" }, "💸"),
          el("div", { class: "item-main" },
            el("div", { class: "item-title" },
              `${memberName(payment.from_user_id)} paid ${memberName(payment.to_user_id)}`),
            el("div", { class: "item-sub" }, formatDate(payment.created_at)))),
        el("div", { class: "row" },
          el("span", { class: "amount-text" }, formatPaise(payment.amount_paise)),
          canUndo ? confirmButton("Undo", () => undoPayment(payment.id)) : null));
    }),
  );
}

async function undoPayment(paymentId) {
  try {
    await api(`/groups/${state.groupId}/payments/${paymentId}`, { method: "DELETE" });
    toast("Payment removed");
    await refreshGroup();
  } catch (error) {
    toast(error.message, true);
  }
}

/* ---------- expenses ---------- */

async function loadExpenses(reset) {
  const groupId = state.groupId;
  const skip = reset ? 0 : state.expenses.length;
  try {
    const { data, response } = await api(`/groups/${groupId}/expenses?${expenseQuery(skip)}`);
    if (groupId !== state.groupId) return;
    state.expenses = reset ? data : state.expenses.concat(data);
    state.expenseTotal = Number(response.headers.get("X-Total-Count") || state.expenses.length);
    renderExpenses();
  } catch (error) {
    toast(error.message, true);
  }
}

function expenseRow(expense, withActions) {
  const canChange = withActions && [expense.paid_by, state.group.created_by].includes(state.me.id);
  const foreign = expense.currency !== "INR" && expense.original_amount_minor != null;
  return el("li", { class: "expense" },
    el("div", { class: "lead" },
      el("span", { class: "icon", "aria-hidden": "true" }, iconFor(expense.description)),
      el("div", { class: "item-main" },
        el("div", { class: "item-title" }, expense.description),
        el("div", { class: "item-sub" },
          `Paid by ${memberName(expense.paid_by)} · ${formatDate(expense.created_at)}`),
        el("div", { class: "chips" },
          el("span", { class: "chip" }, `${expense.split_type} split`),
          foreign
            ? el("span", { class: "chip warm" },
              `${expense.currency} ${(expense.original_amount_minor / 100).toFixed(2)} at ₹${Number(expense.exchange_rate).toFixed(2)}`)
            : null))),
    el("div", { class: "row" },
      el("span", { class: "amount-text" }, formatPaise(expense.amount_paise)),
      canChange
        ? el("button", { class: "btn small", type: "button", onclick: () => openExpenseDialog(expense) }, "Edit")
        : null,
      canChange ? confirmButton("Delete", () => deleteExpense(expense.id)) : null));
}

function renderRecent(expenses) {
  if (expenses.length === 0) {
    fill($("recent"), el("li", {}, el("span", { class: "muted small" }, "Nothing here yet. Add the first expense to get going.")));
    return;
  }
  fill($("recent"), expenses.map((expense) => expenseRow(expense, false)));
}

function renderExpenses() {
  if (state.expenses.length === 0) {
    fill($("expenses"), el("li", {}, el("span", { class: "muted small" }, "No expenses found")));
  } else {
    const byDate = ["newest", "oldest"].includes($("sort").value);
    let lastLabel = null;
    const rows = [];
    for (const expense of state.expenses) {
      const label = dayLabel(expense.created_at);
      if (byDate && label !== lastLabel) {
        rows.push(el("li", { class: "date-head" }, label));
        lastLabel = label;
      }
      rows.push(expenseRow(expense, true));
    }
    fill($("expenses"), rows);
  }
  $("expense-count").textContent = `Showing ${state.expenses.length} of ${state.expenseTotal}`;
  $("load-more").hidden = state.expenses.length >= state.expenseTotal;
}

async function deleteExpense(expenseId) {
  try {
    await api(`/groups/${state.groupId}/expenses/${expenseId}`, { method: "DELETE" });
    toast("Expense deleted");
    await refreshGroup();
  } catch (error) {
    toast(error.message, true);
  }
}

/* ---------- add-expense dialog ---------- */

function openDialog(dialog) {
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.setAttribute("open", "");
}

function closeDialog(dialog) {
  if (typeof dialog.close === "function") dialog.close();
  else dialog.removeAttribute("open");
}

function buildPeopleRows() {
  fill(
    $("exp-people"),
    el("legend", {}, "Who shares it?"),
    state.group.members.map((member) => el("div", { class: "person-row" },
      el("label", {},
        el("input", { type: "checkbox", checked: true, "data-user": member.id }),
        avatar(member.name, member.id, true),
        member.name),
      el("input", { class: "amount", inputmode: "decimal", "data-amount-for": member.id, hidden: true }))),
  );
  updateSplitMode();
}

function updateSplitMode() {
  const split = $("exp-split").value;
  const foreign = $("exp-currency").value !== "INR";
  const exactOption = $("exp-split").querySelector("option[value=exact]");
  exactOption.disabled = foreign;
  if (foreign && split === "exact") $("exp-split").value = "equal";

  const mode = $("exp-split").value;
  for (const input of $("exp-people").querySelectorAll("input.amount")) {
    input.hidden = mode === "equal";
    input.placeholder = mode === "exact" ? "₹ amount" : "% share";
  }
}

function ensureCurrencyOption(code) {
  const select = $("exp-currency");
  if (![...select.options].some((option) => option.textContent === code)) {
    select.append(el("option", {}, code));
  }
}

/* Fill the form with an existing expense so it can be changed. */
function prefillExpense(expense) {
  const foreign = expense.currency !== "INR" && expense.original_amount_minor != null;
  const shares = new Map(expense.splits.map((split) => [split.user_id, split.share_paise]));

  $("exp-description").value = expense.description;
  if (foreign) ensureCurrencyOption(expense.currency);
  $("exp-currency").value = foreign ? expense.currency : "INR";
  $("exp-amount").value = ((foreign ? expense.original_amount_minor : expense.amount_paise) / 100).toFixed(2);
  $("exp-split").value = expense.split_type;
  updateSplitMode();

  for (const box of $("exp-people").querySelectorAll("input[type=checkbox]")) {
    const userId = Number(box.dataset.user);
    box.checked = shares.has(userId);
    const input = $("exp-people").querySelector(`input[data-amount-for="${userId}"]`);
    if (!shares.has(userId)) continue;
    if (expense.split_type === "exact") input.value = (shares.get(userId) / 100).toFixed(2);
    if (expense.split_type === "percentage") {
      input.value = ((shares.get(userId) / expense.amount_paise) * 100).toFixed(2);
    }
  }

  const notes = [];
  if (expense.split_type === "percentage") {
    notes.push("Percentages are worked out from the saved amounts, so check they add up to 100.");
  }
  if (foreign) notes.push("The amount is converted again at today's exchange rate.");
  $("exp-note").textContent = notes.join(" ");
  $("exp-note").hidden = notes.length === 0;
}

function openExpenseDialog(expense = null) {
  state.editing = expense;
  $("expense-form").reset();
  $("exp-error").hidden = true;
  $("exp-note").hidden = true;
  $("dialog-title").textContent = expense ? "Edit expense" : "Add an expense";
  $("exp-submit").textContent = expense ? "Save changes" : "Save expense";
  $("quick-chips").hidden = Boolean(expense);
  fill(
    $("exp-payer"),
    state.group.members.map((member) => el("option", {
      value: member.id,
      selected: member.id === (expense ? expense.paid_by : state.me.id),
    }, member.name)),
  );
  buildPeopleRows();
  if (expense) prefillExpense(expense);
  openDialog($("expense-dialog"));
}

function collectExpense() {
  const description = $("exp-description").value.trim();
  const currency = $("exp-currency").value;
  const split = $("exp-split").value;
  const amountText = $("exp-amount").value.trim();
  const body = { description, split_type: split, paid_by: Number($("exp-payer").value) };

  if (!description) throw new Error("Please add a description");
  if (currency === "INR") {
    const paise = parseRupeesToPaise(amountText);
    if (!paise) throw new Error("Enter the amount like 450 or 450.50");
    body.amount_paise = paise;
  } else {
    if (!/^\d+(\.\d{1,2})?$/.test(amountText) || Number(amountText) <= 0) {
      throw new Error("Enter the amount like 10 or 10.50");
    }
    body.currency = currency;
    body.amount = amountText;
  }

  const checked = [...$("exp-people").querySelectorAll("input[type=checkbox]:checked")];
  if (checked.length === 0) throw new Error("Pick at least one person to share the expense");
  body.splits = checked.map((box) => {
    const userId = Number(box.dataset.user);
    const input = $("exp-people").querySelector(`input[data-amount-for="${userId}"]`);
    if (split === "equal") return { user_id: userId };
    if (split === "exact") {
      const paise = parseRupeesToPaise(input.value);
      if (!paise) throw new Error("Enter an amount for every selected person");
      return { user_id: userId, amount_paise: paise };
    }
    if (!/^\d+(\.\d{1,2})?$/.test(input.value.trim())) {
      throw new Error("Enter a percentage for every selected person");
    }
    return { user_id: userId, percentage: input.value.trim() };
  });
  return body;
}

async function handleExpenseSubmit(event) {
  event.preventDefault();
  const errorBox = $("exp-error");
  errorBox.hidden = true;
  const button = event.submitter || $("exp-submit");
  await busy(button, async () => {
    try {
      const body = collectExpense();
      const editing = state.editing;
      const path = `/groups/${state.groupId}/expenses${editing ? `/${editing.id}` : ""}`;
      await api(path, { method: editing ? "PUT" : "POST", body });
      closeDialog($("expense-dialog"));
      state.editing = null;
      toast(editing ? "Expense updated" : "Expense added");
      await refreshGroup();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    }
  });
}

/* ---------- other forms ---------- */

async function handleGroupSubmit(event) {
  event.preventDefault();
  const name = $("group-name").value.trim();
  const button = event.submitter || $("group-form").querySelector("button");
  await busy(button, async () => {
    try {
      const { data } = await api("/groups", { method: "POST", body: { name } });
      $("group-name").value = "";
      state.groupId = data.id;
      await loadGroups();
    } catch (error) {
      toast(error.message, true);
    }
  });
}

async function handleMemberSubmit(event) {
  event.preventDefault();
  const email = $("member-email").value.trim();
  const button = event.submitter || $("member-form").querySelector("button");
  await busy(button, async () => {
    try {
      await api(`/groups/${state.groupId}/members`, { method: "POST", body: { email } });
      $("member-email").value = "";
      toast("Member added");
      await refreshGroup();
    } catch (error) {
      toast(error.message, true);
    }
  });
}

/* ---------- start ---------- */

function bindEvents() {
  $("auth-form").addEventListener("submit", handleAuthSubmit);
  $("auth-toggle").addEventListener("click", (event) => {
    event.preventDefault();
    setMode(state.mode === "login" ? "register" : "login");
  });
  $("logout").addEventListener("click", logout);
  $("group-form").addEventListener("submit", handleGroupSubmit);
  $("member-form").addEventListener("submit", handleMemberSubmit);
  $("add-expense-btn").addEventListener("click", () => openExpenseDialog());
  $("expense-form").addEventListener("submit", handleExpenseSubmit);
  $("exp-cancel").addEventListener("click", () => closeDialog($("expense-dialog")));
  $("exp-split").addEventListener("change", updateSplitMode);
  $("exp-currency").addEventListener("change", updateSplitMode);
  $("search").addEventListener("input", debounce(() => loadExpenses(true), 300));
  $("sort").addEventListener("change", () => loadExpenses(true));
  $("load-more").addEventListener("click", () => loadExpenses(false));

  // filters panel
  $("filter-toggle").addEventListener("click", () => {
    const panel = $("filter-panel");
    panel.hidden = !panel.hidden;
    $("filter-toggle").setAttribute("aria-expanded", String(!panel.hidden));
  });
  const applyFilters = debounce(() => { updateFilterBadge(); loadExpenses(true); }, 300);
  for (const id of FILTER_FIELDS) {
    $(id).addEventListener("input", applyFilters);
    $(id).addEventListener("change", applyFilters);
  }
  $("f-clear").addEventListener("click", () => {
    for (const id of FILTER_FIELDS) $(id).value = "";
    updateFilterBadge();
    loadExpenses(true);
  });

  // tabs, "see all" link and the floating add button (phones)
  for (const button of document.querySelectorAll(".tab")) {
    button.addEventListener("click", () => showTab(button.dataset.tab));
  }
  $("see-all").addEventListener("click", () => showTab("expenses"));
  $("fab").addEventListener("click", () => openExpenseDialog());

  // quick picks in the expense dialog, and the invite button
  $("quick-chips").addEventListener("click", (event) => {
    const chip = event.target.closest("button[data-fill]");
    if (chip) {
      $("exp-description").value = chip.dataset.fill;
      $("exp-description").focus();
    }
  });
  $("copy-invite").addEventListener("click", copyInvite);

  // light / dark mode
  $("theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("splitsmart_theme", next); } catch (error) { /* private mode */ }
  });
}

async function init() {
  bindEvents();
  setMode("login");
  if (!state.token) return showAuth();
  try {
    await startApp();
  } catch (error) {
    showAuth();
  }
}

init();
