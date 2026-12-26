/* SplitLedger v3 — Full Splitwise Parity + Pro Motion Stack */
const CATEGORIES = ["Food", "Transport", "Hostel/Rent", "Utilities", "Shopping", "Entertainment", "Study", "Other"];
const FX_RATES = { INR: 1, USD: 84, EUR: 91, GBP: 106 };

const state = {
  users: [],
  activeUserId: 1,
  activeTab: "dashboard",
  month: new Date().toISOString().slice(0, 7),
  groups: [],
  showArchived: false,
  activeGroupId: null,
  activeGroupData: null,
  activeSplitType: "equal",
  activeCommentExpenseId: null,
  receiptTargetExpenseId: null,
  fxEnabled: localStorage.getItem("sl_fx") !== "0",
  theme: localStorage.getItem("sl_theme") || "dark",
  trendChart: null,
  categoryChart: null,
  vantaEffect: null,
  lenis: null,
};

const $ = (id) => document.getElementById(id);
const csrfToken = () => document.querySelector('meta[name="csrf-token"]')?.content || "";
const fmtINR = (paise) => {
  const neg = paise < 0;
  const val = Math.abs(paise || 0) / 100;
  return `${neg ? "-" : ""}₹${val.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const todayISO = () => new Date().toISOString().slice(0, 10);

async function api(url, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (opts.body && !(opts.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }
  if (opts.method && ["POST", "PUT", "DELETE"].includes(opts.method.toUpperCase())) {
    headers["X-CSRF-Token"] = csrfToken();
  }
  const res = await fetch(url, { ...opts, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function toast(msg, { error = false, undoFn = null } = {}) {
  const el = document.createElement("div");
  el.className = `toast${error ? " error" : ""}`;
  el.innerHTML = `<span>${esc(msg)}</span>`;
  if (undoFn) {
    const b = document.createElement("button");
    b.className = "btn btn-ghost btn-sm";
    b.textContent = "Undo";
    b.onclick = async () => {
      el.remove();
      try { await undoFn(); } catch (e) { toast(e.message, { error: true }); }
    };
    el.appendChild(b);
  }
  $("toastWrap").appendChild(el);
  setTimeout(() => el.remove(), undoFn ? 6000 : 3200);
}

/* ==================== Motion Stack (Lenis + GSAP + Vanta.NET + Spotlight) ==================== */

function initVanta() {
  if (state.vantaEffect) {
    try { state.vantaEffect.destroy(); } catch (_) {}
    state.vantaEffect = null;
  }
  if (!state.fxEnabled || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  if (!window.VANTA || !window.VANTA.NET) return;
  const isLight = state.theme === "light";
  try {
    state.vantaEffect = window.VANTA.NET({
      el: "#vanta-bg",
      mouseControls: true,
      touchControls: false,
      gyroControls: false,
      minHeight: 200,
      minWidth: 200,
      scale: 1.0,
      scaleMobile: 1.0,
      color: isLight ? 0x0284c7 : 0x38bdf8,
      backgroundColor: isLight ? 0xf4f7fb : 0x0b0f17,
      points: 8.0,
      maxDistance: 21.0,
      spacing: 19.0,
    });
    if (state.vantaEffect?.renderer?.setPixelRatio) {
      state.vantaEffect.renderer.setPixelRatio(1);
    }
    startFpsGuard();
  } catch (_) {}
}

let fpsGuardRunning = false;
function startFpsGuard() {
  if (fpsGuardRunning || !state.vantaEffect) return;
  fpsGuardRunning = true;
  let frames = 0;
  let start = performance.now();
  function tick(now) {
    if (!state.fxEnabled || !state.vantaEffect) { fpsGuardRunning = false; return; }
    frames++;
    const elapsed = now - start;
    if (elapsed >= 2200) {
      const fps = (frames * 1000) / elapsed;
      if (fps < 26) {
        state.fxEnabled = false;
        localStorage.setItem("sl_fx", "0");
        applyFxState();
        toast("Paused background 3D FX to keep scrolling smooth.");
        fpsGuardRunning = false;
        return;
      }
      frames = 0;
      start = now;
    }
    if (elapsed < 6600) requestAnimationFrame(tick);
    else fpsGuardRunning = false;
  }
  requestAnimationFrame(tick);
}

function initLenis() {
  if (!window.Lenis || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  state.lenis = new window.Lenis({ duration: 0.9, smoothWheel: true });
  if (window.gsap) {
    window.gsap.ticker.add((time) => { state.lenis?.raf(time * 1000); });
    window.gsap.ticker.lagSmoothing(0);
  } else {
    function raf(t) { state.lenis?.raf(t); requestAnimationFrame(raf); }
    requestAnimationFrame(raf);
  }
}

function animateEntrance(containerSelector) {
  if (!state.fxEnabled || !window.gsap || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const targets = document.querySelectorAll(`${containerSelector} .card`);
  if (!targets.length) return;
  window.gsap.fromTo(
    targets,
    { y: 14, opacity: 0 },
    { y: 0, opacity: 1, duration: 0.42, stagger: 0.045, ease: "power2.out", clearProps: "transform,opacity" }
  );
}

function bindSpotlight() {
  let rafId = null;
  document.addEventListener("pointermove", (e) => {
    if (!state.fxEnabled || rafId) return;
    rafId = requestAnimationFrame(() => {
      const card = e.target.closest(".spotlight");
      if (card) {
        const r = card.getBoundingClientRect();
        card.style.setProperty("--mx", `${e.clientX - r.left}px`);
        card.style.setProperty("--my", `${e.clientY - r.top}px`);
      }
      rafId = null;
    });
  }, { passive: true });
}

function applyFxState() {
  document.body.classList.toggle("fx-off", !state.fxEnabled);
  $("fxToggleBtn").classList.toggle("active", state.fxEnabled);
  initVanta();
}

function applyTheme(t) {
  state.theme = t;
  document.documentElement.setAttribute("data-theme", t);
  localStorage.setItem("sl_theme", t);
  initVanta();
}

/* ==================== Navigation & Modals ==================== */

function switchTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-view").forEach((v) => v.classList.toggle("active", v.id === `tab-${tab}`));
  if (tab === "dashboard") loadDashboard();
  if (tab === "groups") loadGroups();
  if (tab === "friends") loadFriends();
  if (tab === "settings") loadSettings();
  animateEntrance(`#tab-${tab}`);
}

const openModal = (id) => $(id).classList.remove("hidden");
const closeModal = (id) => $(id).classList.add("hidden");
const closeAllModals = () => document.querySelectorAll(".modal").forEach((m) => m.classList.add("hidden"));

/* ==================== Users & Overall Banner ==================== */

async function loadUsers() {
  state.users = await api("/api/users");
  if (!state.users.some((u) => u.id === state.activeUserId) && state.users.length) {
    state.activeUserId = state.users[0].id;
  }
  const sel = $("activeUserSelect");
  sel.innerHTML = state.users.map((u) => `<option value="${u.id}" ${u.id === state.activeUserId ? "selected" : ""}>${esc(u.name)}</option>`).join("");
}

async function loadOverallBalances(insights = []) {
  const b = await api(`/api/overview/balances?user_id=${state.activeUserId}`);
  $("overallOwed").textContent = fmtINR(b.you_are_owed_paise);
  $("overallOwe").textContent = fmtINR(b.you_owe_paise);
  const netEl = $("overallNet");
  netEl.textContent = fmtINR(b.net_paise);
  netEl.className = `banner-val ${b.net_paise > 0 ? "positive" : b.net_paise < 0 ? "negative" : ""}`;
  $("insightsContainer").innerHTML = (insights || []).map((i) => `<span class="insight-pill">${esc(i)}</span>`).join("");
}

/* ==================== Dashboard ==================== */

async function loadDashboard() {
  const cat = $("pFilterCat").value;
  const search = $("pSearch").value.trim();
  const sort = $("pSort").value;
  const qs = new URLSearchParams({ user_id: state.activeUserId, month: state.month, category: cat, search, sort });
  const [data, incomes, recurring] = await Promise.all([
    api(`/api/personal/expenses?${qs}`),
    api(`/api/incomes?user_id=${state.activeUserId}&month=${state.month}`),
    api(`/api/recurring?user_id=${state.activeUserId}`),
  ]);

  $("exportPersonalCsvBtn").href = `/api/personal/export.csv?user_id=${state.activeUserId}&month=${state.month}`;
  $("kpiSpent").textContent = fmtINR(data.month_spent_paise);
  $("kpiIncome").textContent = fmtINR(data.month_income_paise);
  const savEl = $("kpiSavings");
  savEl.textContent = fmtINR(data.net_savings_paise);
  savEl.className = `kpi-value ${data.net_savings_paise >= 0 ? "positive" : "negative"}`;
  $("kpiEffectiveBudget").textContent = fmtINR(data.effective_budget_paise);
  $("kpiBudgetMeta").textContent = `Base Budget: ${fmtINR(data.user.monthly_budget_paise)}`;
  $("kpiRolloverMeta").textContent = data.user.budget_rollover ? `Rollover: +${fmtINR(data.rollover_paise)}` : "Rollover: Off";

  const pct = data.effective_budget_paise > 0 ? Math.min(100, Math.round((data.month_spent_paise / data.effective_budget_paise) * 100)) : 0;
  const bar = $("kpiBudgetBar");
  bar.style.width = `${pct}%`;
  bar.classList.toggle("over", data.effective_budget_paise > 0 && data.month_spent_paise > data.effective_budget_paise);

  await loadOverallBalances(data.insights);
  renderCharts(data.monthly_trend, data.category_totals);
  renderCategoryBudgets(data.category_budgets);
  renderPersonalExpenses(data.expenses);
  renderIncomes(incomes);
  renderRecurring(recurring);
}

function renderCharts(trend, cats) {
  if (!window.Chart) return;
  const textColor = state.theme === "light" ? "#334155" : "#94a3b8";
  if (state.trendChart) state.trendChart.destroy();
  state.trendChart = new window.Chart($("trendChart"), {
    type: "line",
    data: {
      labels: trend.map((t) => t.month),
      datasets: [{
        label: "Spent (₹)",
        data: trend.map((t) => t.total_paise / 100),
        borderColor: "#38bdf8",
        backgroundColor: "rgba(56,189,248,0.16)",
        fill: true,
        tension: 0.35,
      }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { ticks: { color: textColor } }, y: { ticks: { color: textColor } } } },
  });

  if (state.categoryChart) state.categoryChart.destroy();
  state.categoryChart = new window.Chart($("categoryChart"), {
    type: "doughnut",
    data: {
      labels: cats.length ? cats.map((c) => c.category) : ["No data"],
      datasets: [{
        data: cats.length ? cats.map((c) => c.total_paise / 100) : [1],
        backgroundColor: cats.length ? ["#38bdf8", "#6366f1", "#34d399", "#fbbf24", "#f87171", "#a78bfa", "#2dd4bf", "#94a3b8"] : ["rgba(148,163,184,0.2)"],
        borderWidth: 0,
      }],
    },
    options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "right", labels: { color: textColor, boxWidth: 11 } } } },
  });
}

function renderCategoryBudgets(items) {
  const wrap = $("categoryBudgetBars");
  if (!items.length) {
    wrap.innerHTML = `<span class="muted">No category caps set yet. Configure them in Settings.</span>`;
    return;
  }
  wrap.innerHTML = items.map((c) => {
    const pct = c.limit_paise > 0 ? Math.min(100, Math.round((c.spent_paise / c.limit_paise) * 100)) : 0;
    const over = c.spent_paise > c.limit_paise;
    return `<div class="cat-b-item">
      <div class="cat-b-top"><span>${esc(c.category)}</span><span class="${over ? "negative" : ""}">${fmtINR(c.spent_paise)} / ${fmtINR(c.limit_paise)}</span></div>
      <div class="progress-track"><div class="progress-fill ${over ? "over" : ""}" style="width:${pct}%"></div></div>
    </div>`;
  }).join("");
}

function renderPersonalExpenses(list) {
  const body = $("personalExpensesBody");
  if (!list.length) {
    body.innerHTML = `<tr><td colspan="6" class="muted" style="text-align:center;">No expenses found for this period.</td></tr>`;
    return;
  }
  body.innerHTML = list.map((e) => {
    const fxNote = e.currency && e.currency !== "INR" ? ` <span class="pill">${esc(e.currency)}</span>` : "";
    const recCell = e.receipt_filename
      ? `<a href="/api/receipts/${encodeURIComponent(e.receipt_filename)}" target="_blank" class="btn btn-ghost btn-sm">View</a>
         <button class="btn btn-danger btn-sm" onclick="removeReceipt(${e.id})">✕</button>`
      : `<button class="btn btn-ghost btn-sm" onclick="triggerReceiptUpload(${e.id})">Upload</button>`;
    return `<tr>
      <td>${esc(e.expense_date)}</td>
      <td><strong>${esc(e.title)}</strong>${fxNote}${e.notes ? `<div class="muted">${esc(e.notes)}</div>` : ""}</td>
      <td><span class="pill">${esc(e.category)}</span></td>
      <td><strong>${fmtINR(e.amount_paise)}</strong></td>
      <td class="actions-cell">${recCell}</td>
      <td class="actions-cell">
        <button class="btn btn-ghost btn-sm" onclick='openEditExpense(${JSON.stringify(e)})'>Edit</button>
        <button class="btn btn-danger btn-sm" onclick="deleteExpense(${e.id}, 'personal')">Del</button>
      </td>
    </tr>`;
  }).join("");
}

function renderIncomes(list) {
  const ul = $("incomeList");
  if (!list.length) { ul.innerHTML = `<li class="muted">No income recorded this month.</li>`; return; }
  ul.innerHTML = list.map((i) => `<li>
    <span><strong>${esc(i.title)}</strong> <span class="muted">${esc(i.income_date)}</span></span>
    <span><strong class="positive">${fmtINR(i.amount_paise)}</strong>
    <button class="btn btn-danger btn-sm" onclick="deleteIncome(${i.id})">✕</button></span>
  </li>`).join("");
}

function renderRecurring(list) {
  const ul = $("recurringList");
  if (!list.length) { ul.innerHTML = `<li class="muted">No recurring bills saved.</li>`; return; }
  ul.innerHTML = list.map((r) => `<li>
    <span><strong>${esc(r.title)}</strong> <span class="muted">Day ${r.day_of_month}</span></span>
    <span class="actions-cell"><strong>${fmtINR(r.amount_paise)}</strong>
      <button class="btn btn-secondary btn-sm" onclick="logRecurring(${r.id})">Log</button>
      <button class="btn btn-danger btn-sm" onclick="deleteRecurring(${r.id})">✕</button>
    </span>
  </li>`).join("");
}

/* ==================== Groups ==================== */

async function loadGroups() {
  state.groups = await api(`/api/groups?archived=${state.showArchived ? 1 : 0}`);
  $("groupsListTitle").textContent = state.showArchived ? "Archived Groups" : "Active Groups";
  $("toggleArchivedBtn").textContent = state.showArchived ? "Show Active" : "Show Archived";
  const wrap = $("groupsList");
  if (!state.groups.length) {
    wrap.innerHTML = `<div class="muted">No ${state.showArchived ? "archived" : "active"} groups.</div>`;
    $("groupEmptyState").classList.remove("hidden");
    $("groupDetailContent").classList.add("hidden");
    return;
  }
  wrap.innerHTML = state.groups.map((g) => `<button class="group-item-btn ${g.id === state.activeGroupId ? "active" : ""}" onclick="selectGroup(${g.id})">
    <span class="group-emoji">${esc(g.icon || "👥")}</span>
    <div><strong>${esc(g.name)}</strong><div class="muted">${g.member_count} members</div></div>
  </button>`).join("");
  if (!state.groups.some((g) => g.id === state.activeGroupId)) {
    state.activeGroupId = state.groups[0].id;
  }
  await selectGroup(state.activeGroupId);
}

async function selectGroup(id) {
  state.activeGroupId = id;
  document.querySelectorAll(".group-item-btn").forEach((b) => b.classList.toggle("active", b.getAttribute("onclick") === `selectGroup(${id})`));
  const d = await api(`/api/groups/${id}`);
  state.activeGroupData = d;
  $("groupEmptyState").classList.add("hidden");
  $("groupDetailContent").classList.remove("hidden");

  $("gIcon").textContent = d.group.icon || "👥";
  $("gName").textContent = d.group.name;
  $("gDesc").textContent = d.group.description || "";
  $("gTotalSpend").textContent = fmtINR(d.total_spend_paise);
  $("simplifyDebtsToggle").checked = Boolean(d.group.simplify_debts);
  $("archiveGroupBtn").textContent = d.group.archived ? "Unarchive" : "Archive";
  $("exportGroupCsvBtn").href = `/api/groups/${id}/export.csv`;
  $("gMembersPills").innerHTML = d.members.map((m) => `<span class="pill">${esc(m.name)}</span>`).join("");

  $("gBalancesList").innerHTML = d.member_balances.map((b) => `<div class="bal-row">
    <span><strong>${esc(b.name)}</strong><div class="muted">Paid ${fmtINR(b.paid_paise)} · Share ${fmtINR(b.share_paise)}</div></span>
    <strong class="${b.net_paise > 0 ? "positive" : b.net_paise < 0 ? "negative" : ""}">${b.net_paise >= 0 ? "+" : ""}${fmtINR(b.net_paise)}</strong>
  </div>`).join("");

  const tWrap = $("gTransfersList");
  if (!d.transfers.length) {
    tWrap.innerHTML = `<div class="muted">All settled up! 🎉</div>`;
  } else {
    tWrap.innerHTML = d.transfers.map((t) => `<div class="transfer-row">
      <span><strong>${esc(t.from_name)}</strong> → <strong>${esc(t.to_name)}</strong>: <strong>${fmtINR(t.amount_paise)}</strong></span>
      <span class="actions-cell">
        ${t.to_upi_id ? `<button class="btn btn-ghost btn-sm" onclick='openUpiModal(${JSON.stringify(t)})'>UPI QR</button>` : ""}
        <button class="btn btn-primary btn-sm" onclick="settleTransfer(${t.from_user_id}, ${t.to_user_id}, ${t.amount_paise})">Settle</button>
      </span>
    </div>`).join("");
  }

  $("gExpensesBody").innerHTML = d.expenses.length ? d.expenses.map((e) => {
    const payerLabel = e.payers?.length > 1 ? `${e.payers.length} payers` : esc(e.paid_by_name);
    return `<tr>
      <td>${esc(e.expense_date)}</td>
      <td><strong>${esc(e.title)}</strong>${e.currency && e.currency !== "INR" ? ` <span class="pill">${esc(e.currency)}</span>` : ""}</td>
      <td>${payerLabel}</td>
      <td><span class="pill">${esc(e.split_type)}</span></td>
      <td><strong>${fmtINR(e.amount_paise)}</strong></td>
      <td class="actions-cell">
        <button class="btn btn-ghost btn-sm" onclick="openComments(${e.id}, '${esc(e.title).replace(/'/g, "")}')">💬 ${e.comment_count || 0}</button>
        ${e.receipt_filename ? `<a href="/api/receipts/${encodeURIComponent(e.receipt_filename)}" target="_blank" class="btn btn-ghost btn-sm">📎</a>` : `<button class="btn btn-ghost btn-sm" onclick="triggerReceiptUpload(${e.id})">📎+</button>`}
        <button class="btn btn-danger btn-sm" onclick="deleteExpense(${e.id}, 'group')">Del</button>
      </td>
    </tr>`;
  }).join("") : `<tr><td colspan="6" class="muted" style="text-align:center;">No bills yet.</td></tr>`;

  $("gSettlementsList").innerHTML = d.settlements.length ? d.settlements.map((s) => `<li>
    <span>${esc(s.from_name)} paid ${esc(s.to_name)} <strong>${fmtINR(s.amount_paise)}</strong></span>
    <button class="btn btn-danger btn-sm" onclick="deleteSettlement(${s.id})">Undo</button>
  </li>`).join("") : `<li class="muted">No settlements yet.</li>`;

  $("gAuditList").innerHTML = d.audit.length ? d.audit.map((a) => `<li>
    <span><strong>${esc(a.user_name)}</strong>: ${esc(a.details)}</span>
    <span class="muted">${esc((a.created_at || "").slice(0, 10))}</span>
  </li>`).join("") : `<li class="muted">No activity yet.</li>`;

  await loadOverallBalances();
}

/* ==================== Friends 1-on-1 ==================== */

async function loadFriends() {
  const others = state.users.filter((u) => u.id !== state.activeUserId);
  $("fFriendSelect").innerHTML = others.map((u) => `<option value="${u.id}">Friend: ${esc(u.name)}</option>`).join("");
  $("fPaidBySelect").innerHTML = state.users.map((u) => `<option value="${u.id}" ${u.id === state.activeUserId ? "selected" : ""}>Paid by: ${esc(u.name)}</option>`).join("");
  const rows = await api(`/api/friends/expenses?user_id=${state.activeUserId}`);
  const ul = $("friendExpensesList");
  ul.innerHTML = rows.length ? rows.map((r) => `<li>
    <span><strong>${esc(r.title)}</strong> <span class="muted">(${esc(r.paid_by_name)} paid · with ${esc(r.friend_name)} · ${esc(r.expense_date)})</span></span>
    <span class="actions-cell"><strong>${fmtINR(r.amount_paise)}</strong>
      <button class="btn btn-danger btn-sm" onclick="deleteExpense(${r.id}, 'friend')">✕</button>
    </span>
  </li>`).join("") : `<li class="muted">No 1-on-1 friend splits yet.</li>`;
}

/* ==================== Settings ==================== */

async function loadSettings() {
  const user = state.users.find((u) => u.id === state.activeUserId);
  if (user) {
    $("setMonthlyBudget").value = ((user.monthly_budget_paise || 0) / 100).toFixed(2);
    $("setBudgetRollover").checked = Boolean(user.budget_rollover);
  }
  const pData = await api(`/api/personal/expenses?user_id=${state.activeUserId}&month=${state.month}`);
  const capMap = Object.fromEntries((pData.category_budgets || []).map((c) => [c.category, c.limit_paise / 100]));
  $("catBudgetInputs").innerHTML = CATEGORIES.map((cat) => `<label style="display:flex;flex-direction:column;gap:0.2rem;font-size:0.8rem;color:var(--muted);">
    ${esc(cat)} (₹)<input type="number" step="0.01" min="0" data-cat-cap="${esc(cat)}" value="${capMap[cat] ?? ""}" placeholder="No cap" />
  </label>`).join("");

  $("usersTableBody").innerHTML = state.users.map((u) => `<tr>
    <td><strong>${esc(u.name)}</strong></td>
    <td>${esc(u.email)}</td>
    <td>${esc(u.upi_id || "—")}</td>
    <td class="actions-cell">
      <button class="btn btn-danger btn-sm" onclick="deleteUser(${u.id})">Delete</button>
    </td>
  </tr>`).join("");

  const me = await api("/api/auth/me");
  if (me.authenticated && me.user) {
    $("authStatus").textContent = `Signed in as ${me.user.name} (${me.user.email})`;
    $("authForm").classList.add("hidden");
    $("signedInControls").classList.remove("hidden");
  } else {
    $("authStatus").textContent = "Not signed in (local mode).";
    $("authForm").classList.remove("hidden");
    $("signedInControls").classList.add("hidden");
  }
}

/* ==================== Actions & Modals ==================== */

window.selectGroup = selectGroup;

window.openEditExpense = (e) => {
  $("editExpId").value = e.id;
  $("editExpTitle").value = e.title;
  $("editExpCategory").value = e.category;
  $("editExpAmount").value = (e.amount_paise / 100).toFixed(2);
  $("editExpDate").value = e.expense_date;
  $("editExpNotes").value = e.notes || "";
  openModal("editExpenseModal");
};

window.deleteExpense = async (id, scope) => {
  try {
    const res = await api(`/api/expenses/${id}`, { method: "DELETE" });
    const d = res.deleted;
    if (scope === "dashboard" || scope === "personal") loadDashboard();
    if (scope === "group") selectGroup(state.activeGroupId);
    if (scope === "friend") { loadFriends(); loadOverallBalances(); }
    toast(`Deleted '${d.title}'`, {
      undoFn: d.group_id === null && !d.friend_id ? async () => {
        await api("/api/personal/expenses", { method: "POST", body: { user_id: d.paid_by, title: d.title, category: d.category, amount: d.amount_paise / 100, expense_date: d.expense_date, notes: d.notes } });
        loadDashboard();
      } : null,
    });
  } catch (e) { toast(e.message, { error: true }); }
};

window.deleteIncome = async (id) => {
  await api(`/api/incomes/${id}`, { method: "DELETE" });
  loadDashboard();
};

window.logRecurring = async (id) => {
  const res = await api(`/api/recurring/${id}/log`, { method: "POST" });
  toast(res.message);
  loadDashboard();
};

window.deleteRecurring = async (id) => {
  await api(`/api/recurring/${id}`, { method: "DELETE" });
  loadDashboard();
};

window.triggerReceiptUpload = (id) => {
  state.receiptTargetExpenseId = id;
  $("receiptFileInput").value = "";
  $("receiptFileInput").click();
};

window.removeReceipt = async (id) => {
  await api(`/api/expenses/${id}/receipt`, { method: "DELETE" });
  toast("Receipt removed.");
  loadDashboard();
};

window.settleTransfer = async (fromId, toId, paise) => {
  await api(`/api/groups/${state.activeGroupId}/settle`, { method: "POST", body: { from_user_id: fromId, to_user_id: toId, amount: paise / 100, note: "Settled" } });
  toast("Settlement recorded!");
  selectGroup(state.activeGroupId);
};

window.deleteSettlement = async (sid) => {
  await api(`/api/settlements/${sid}`, { method: "DELETE" });
  toast("Settlement undone.");
  selectGroup(state.activeGroupId);
};

window.deleteUser = async (id) => {
  try {
    await api(`/api/users/${id}`, { method: "DELETE" });
    await loadUsers();
    loadSettings();
    toast("User deleted.");
  } catch (e) { toast(e.message, { error: true }); }
};

window.openComments = async (expId, title) => {
  state.activeCommentExpenseId = expId;
  $("commentsTitle").textContent = `Comments: ${title}`;
  const rows = await api(`/api/expenses/${expId}/comments`);
  $("commentsList").innerHTML = rows.length ? rows.map((c) => `<li><span><strong>${esc(c.name)}</strong>: ${esc(c.body)}</span><span class="muted">${esc((c.created_at || "").slice(0, 10))}</span></li>`).join("") : `<li class="muted">No comments yet.</li>`;
  openModal("commentsModal");
};

window.openUpiModal = (t) => {
  const amt = (t.amount_paise / 100).toFixed(2);
  const uri = `upi://pay?pa=${encodeURIComponent(t.to_upi_id)}&pn=${encodeURIComponent(t.to_name)}&am=${amt}&cu=INR&tn=${encodeURIComponent("SplitLedger Settlement")}`;
  $("upiText").textContent = `${t.from_name} → ${t.to_name} (${fmtINR(t.amount_paise)})`;
  $("upiUriText").textContent = uri;
  $("upiDeepLink").href = uri;
  $("copyUpiBtn").onclick = () => { navigator.clipboard?.writeText(t.to_upi_id); toast("UPI ID copied!"); };
  // Lightweight offline SVG visual badge with direct UPI link (no external image leakage)
  $("upiQrBox").innerHTML = `<div style="padding:0.65rem 1rem;color:#0f172a;font-size:0.84rem;text-align:center;">
    <div style="font-weight:800;font-size:1rem;">UPI PAY</div>
    <div style="margin:0.25rem 0;font-family:monospace;">${esc(t.to_upi_id)}</div>
    <div style="font-weight:700;color:#0284c7;">₹${amt}</div>
  </div>`;
  openModal("upiModal");
};

/* ==================== Add Group Bill Helpers ==================== */

function openAddBillModal() {
  if (!state.activeGroupData) return;
  const members = state.activeGroupData.members;
  $("bDate").value = todayISO();
  $("bPaidBy").innerHTML = members.map((m) => `<option value="${m.id}" ${m.id === state.activeUserId ? "selected" : ""}>${esc(m.name)}</option>`).join("");
  $("multiPayerInputs").innerHTML = members.map((m) => `<div class="split-row-box"><span>${esc(m.name)}</span><input type="number" step="0.01" min="0" data-payer-id="${m.id}" placeholder="0.00" /></div>`).join("");
  $("multiPayerToggle").checked = false;
  $("multiPayerInputs").classList.add("hidden");
  $("bPaidBy").classList.remove("hidden");
  $("itemizedRows").innerHTML = "";
  setSplitType("equal");
  openModal("addBillModal");
}

function setSplitType(type) {
  state.activeSplitType = type;
  document.querySelectorAll(".split-tab").forEach((b) => b.classList.toggle("active", b.dataset.split === type));
  const members = state.activeGroupData?.members || [];
  if (type === "itemized") {
    $("splitParticipantsWrap").classList.add("hidden");
    $("itemizedWrap").classList.remove("hidden");
    if (!$("itemizedRows").children.length) addItemizedRow();
    return;
  }
  $("itemizedWrap").classList.add("hidden");
  $("splitParticipantsWrap").classList.remove("hidden");
  const placeholders = { exact: "₹", percentage: "%", shares: "1", adjustment: "±₹" };
  $("splitParticipantsWrap").innerHTML = members.map((m) => `<div class="split-row-box">
    <label style="display:inline-flex;align-items:center;gap:0.35rem;">
      <input type="checkbox" class="split-check" value="${m.id}" checked /> ${esc(m.name)}
    </label>
    ${type === "equal" ? "" : `<input type="number" step="0.01" data-split-val="${m.id}" placeholder="${placeholders[type]}" value="${type === "shares" ? "1" : ""}" />`}
  </div>`).join("");
}

function addItemizedRow() {
  const members = state.activeGroupData?.members || [];
  const div = document.createElement("div");
  div.className = "item-row";
  div.innerHTML = `<div class="item-row-top">
      <input type="text" class="item-name" placeholder="Item (e.g. Pizza)" required />
      <input type="number" class="item-amt" step="0.01" min="0" placeholder="₹" required />
      <button type="button" class="btn btn-danger btn-sm" onclick="this.closest('.item-row').remove()">✕</button>
    </div>
    <div class="checkbox-grid">${members.map((m) => `<label><input type="checkbox" class="item-assign" value="${m.id}" checked /> ${esc(m.name)}</label>`).join("")}</div>`;
  $("itemizedRows").appendChild(div);
}

/* ==================== Split Calculator ==================== */

function updateCalc() {
  const sub = parseFloat($("calcSubtotal").value) || 0;
  const ppl = Math.max(1, parseInt($("calcPeople").value, 10) || 1);
  const tax = parseFloat($("calcTax").value) || 0;
  const tip = parseFloat($("calcTip").value) || 0;
  const total = sub * (1 + (tax + tip) / 100);
  $("calcTotal").textContent = fmtINR(Math.round(total * 100));
  $("calcPerPerson").textContent = fmtINR(Math.round((total / ppl) * 100));
}

/* ==================== Event Wiring ==================== */

function bindEvents() {
  document.querySelectorAll(".nav-btn").forEach((b) => b.onclick = () => switchTab(b.dataset.tab));
  document.querySelectorAll("[data-close]").forEach((b) => b.onclick = () => closeModal(b.dataset.close));
  document.querySelectorAll(".modal").forEach((m) => m.onclick = (e) => { if (e.target === m) m.classList.add("hidden"); });

  $("activeUserSelect").onchange = (e) => { state.activeUserId = parseInt(e.target.value, 10); switchTab(state.activeTab); };
  $("monthPicker").onchange = (e) => { state.month = e.target.value; loadDashboard(); };
  $("pFilterCat").onchange = loadDashboard;
  $("pSort").onchange = loadDashboard;
  let searchTimer;
  $("pSearch").oninput = () => { clearTimeout(searchTimer); searchTimer = setTimeout(loadDashboard, 180); };

  $("pCurrency").onchange = () => {
    const c = $("pCurrency").value;
    $("pFxHint").textContent = c === "INR" ? "" : `Converts at ~₹${FX_RATES[c]} per ${c}`;
  };

  $("personalExpenseForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/personal/expenses", {
        method: "POST",
        body: {
          user_id: state.activeUserId,
          title: $("pTitle").value,
          category: $("pCategory").value,
          currency: $("pCurrency").value,
          amount: $("pAmount").value,
          expense_date: $("pDate").value,
          notes: $("pNotes").value,
        },
      });
      e.target.reset();
      $("pDate").value = todayISO();
      $("pFxHint").textContent = "";
      toast("Expense added!");
      loadDashboard();
    } catch (err) { toast(err.message, { error: true }); }
  };

  $("incomeForm").onsubmit = async (e) => {
    e.preventDefault();
    await api("/api/incomes", { method: "POST", body: { user_id: state.activeUserId, title: $("incTitle").value, amount: $("incAmount").value, income_date: $("incDate").value } });
    e.target.reset();
    $("incDate").value = todayISO();
    toast("Income added!");
    loadDashboard();
  };

  $("recurringForm").onsubmit = async (e) => {
    e.preventDefault();
    await api("/api/recurring", { method: "POST", body: { user_id: state.activeUserId, title: $("recTitle").value, category: $("recCategory").value, amount: $("recAmount").value, day_of_month: $("recDay").value } });
    e.target.reset();
    toast("Recurring bill saved!");
    loadDashboard();
  };

  $("receiptFileInput").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f || !state.receiptTargetExpenseId) return;
    const fd = new FormData();
    fd.append("file", f);
    try {
      await api(`/api/expenses/${state.receiptTargetExpenseId}/receipt`, { method: "POST", body: fd });
      toast("Receipt uploaded!");
      if (state.activeTab === "dashboard") loadDashboard();
      if (state.activeTab === "groups") selectGroup(state.activeGroupId);
    } catch (err) { toast(err.message, { error: true }); }
  };

  $("editExpenseForm").onsubmit = async (e) => {
    e.preventDefault();
    await api(`/api/expenses/${$("editExpId").value}`, {
      method: "PUT",
      body: { title: $("editExpTitle").value, category: $("editExpCategory").value, amount: $("editExpAmount").value, expense_date: $("editExpDate").value, notes: $("editExpNotes").value },
    });
    closeModal("editExpenseModal");
    toast("Updated!");
    loadDashboard();
  };

  // Groups
  $("toggleArchivedBtn").onclick = () => { state.showArchived = !state.showArchived; loadGroups(); };
  $("openCreateGroupBtn").onclick = () => {
    $("cgMembersCheckboxes").innerHTML = state.users.map((u) => `<label><input type="checkbox" value="${u.id}" ${u.id === state.activeUserId ? "checked" : ""} /> ${esc(u.name)}</label>`).join("");
    openModal("createGroupModal");
  };
  $("createGroupForm").onsubmit = async (e) => {
    e.preventDefault();
    const member_ids = [...document.querySelectorAll("#cgMembersCheckboxes input:checked")].map((i) => parseInt(i.value, 10));
    try {
      const res = await api("/api/groups", { method: "POST", body: { name: $("cgName").value, icon: $("cgIcon").value, description: $("cgDesc").value, created_by: state.activeUserId, member_ids, simplify_debts: $("cgSimplify").checked } });
      closeModal("createGroupModal");
      state.showArchived = false;
      state.activeGroupId = res.id;
      toast("Group created!");
      loadGroups();
    } catch (err) { toast(err.message, { error: true }); }
  };

  $("simplifyDebtsToggle").onchange = async (e) => {
    await api(`/api/groups/${state.activeGroupId}`, { method: "PUT", body: { simplify_debts: e.target.checked } });
    selectGroup(state.activeGroupId);
  };
  $("archiveGroupBtn").onclick = async () => {
    const next = !state.activeGroupData.group.archived;
    await api(`/api/groups/${state.activeGroupId}`, { method: "PUT", body: { archived: next } });
    toast(next ? "Group archived." : "Group restored.");
    loadGroups();
  };
  $("deleteGroupBtn").onclick = async () => {
    if (!confirm("Delete this group and all its bills?")) return;
    await api(`/api/groups/${state.activeGroupId}`, { method: "DELETE" });
    state.activeGroupId = null;
    toast("Group deleted.");
    loadGroups();
  };

  $("openAddBillBtn").onclick = openAddBillModal;
  $("multiPayerToggle").onchange = (e) => {
    $("multiPayerInputs").classList.toggle("hidden", !e.target.checked);
    $("bPaidBy").classList.toggle("hidden", e.target.checked);
  };
  document.querySelectorAll(".split-tab").forEach((b) => b.onclick = () => setSplitType(b.dataset.split));
  $("addItemRowBtn").onclick = addItemizedRow;

  $("addBillForm").onsubmit = async (e) => {
    e.preventDefault();
    const payload = {
      title: $("bTitle").value,
      category: $("bCategory").value,
      currency: $("bCurrency").value,
      amount: $("bAmount").value,
      expense_date: $("bDate").value,
      notes: $("bNotes").value,
      split_type: state.activeSplitType,
    };
    if ($("multiPayerToggle").checked) {
      payload.payers = [...document.querySelectorAll("[data-payer-id]")]
        .filter((i) => parseFloat(i.value) > 0)
        .map((i) => ({ user_id: parseInt(i.dataset.payerId, 10), amount: i.value }));
    } else {
      payload.paid_by = parseInt($("bPaidBy").value, 10);
    }
    if (state.activeSplitType === "itemized") {
      payload.items = [...document.querySelectorAll(".item-row")].map((row) => ({
        name: row.querySelector(".item-name").value,
        amount: row.querySelector(".item-amt").value,
        assigned_user_ids: [...row.querySelectorAll(".item-assign:checked")].map((c) => parseInt(c.value, 10)),
      }));
    } else {
      payload.participants = [...document.querySelectorAll(".split-check:checked")].map((c) => {
        const valInput = document.querySelector(`[data-split-val="${c.value}"]`);
        return { user_id: parseInt(c.value, 10), value: valInput ? valInput.value : 0 };
      });
    }
    try {
      await api(`/api/groups/${state.activeGroupId}/expenses`, { method: "POST", body: payload });
      closeModal("addBillModal");
      toast("Bill added!");
      selectGroup(state.activeGroupId);
    } catch (err) { toast(err.message, { error: true }); }
  };

  $("addCommentForm").onsubmit = async (e) => {
    e.preventDefault();
    await api(`/api/expenses/${state.activeCommentExpenseId}/comments`, { method: "POST", body: { user_id: state.activeUserId, body: $("commentBodyInput").value } });
    $("commentBodyInput").value = "";
    openComments(state.activeCommentExpenseId, $("commentsTitle").textContent.replace("Comments: ", ""));
    selectGroup(state.activeGroupId);
  };

  // Friends
  $("friendExpenseForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/friends/expenses", {
        method: "POST",
        body: {
          paid_by: parseInt($("fPaidBySelect").value, 10),
          friend_id: parseInt($("fFriendSelect").value, 10),
          title: $("fTitle").value,
          category: $("fCategory").value,
          amount: $("fAmount").value,
          expense_date: $("fDate").value,
          notes: $("fNotes").value,
        },
      });
      e.target.reset();
      $("fDate").value = todayISO();
      toast("1-on-1 split added!");
      loadFriends();
      loadOverallBalances();
    } catch (err) { toast(err.message, { error: true }); }
  };

  // Settings
  $("budgetForm").onsubmit = async (e) => {
    e.preventDefault();
    await api(`/api/users/${state.activeUserId}/budget`, { method: "PUT", body: { monthly_budget: $("setMonthlyBudget").value, budget_rollover: $("setBudgetRollover").checked } });
    await loadUsers();
    toast("Budget saved!");
  };
  $("catBudgetsForm").onsubmit = async (e) => {
    e.preventDefault();
    const budgets = {};
    document.querySelectorAll("[data-cat-cap]").forEach((i) => { budgets[i.dataset.catCap] = i.value; });
    await api(`/api/users/${state.activeUserId}/category-budgets`, { method: "PUT", body: { budgets } });
    toast("Category caps saved!");
  };
  $("addUserForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/users", { method: "POST", body: { name: $("newUserName").value, email: $("newUserEmail").value, upi_id: $("newUserUpi").value } });
      e.target.reset();
      await loadUsers();
      loadSettings();
      toast("Person added!");
    } catch (err) { toast(err.message, { error: true }); }
  };
  $("loginBtn").onclick = async () => {
    try { await api("/api/auth/login", { method: "POST", body: { email: $("authEmail").value, password: $("authPassword").value } }); toast("Signed in!"); loadSettings(); }
    catch (err) { toast(err.message, { error: true }); }
  };
  $("registerBtn").onclick = async () => {
    try { await api("/api/auth/register", { method: "POST", body: { name: $("authName").value, email: $("authEmail").value, password: $("authPassword").value } }); await loadUsers(); toast("Registered & signed in!"); loadSettings(); }
    catch (err) { toast(err.message, { error: true }); }
  };
  $("changePasswordForm").onsubmit = async (e) => {
    e.preventDefault();
    try { await api("/api/auth/password", { method: "PUT", body: { new_password: $("newPasswordInput").value } }); e.target.reset(); toast("Password updated!"); }
    catch (err) { toast(err.message, { error: true }); }
  };
  $("logoutBtn").onclick = async () => { await api("/api/auth/logout", { method: "POST" }); toast("Signed out."); loadSettings(); };
  $("restoreFileInput").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const json = JSON.parse(await f.text());
      await api("/api/restore", { method: "POST", body: json });
      toast("Backup restored!");
      await loadUsers();
      switchTab(state.activeTab);
    } catch (err) { toast(err.message, { error: true }); }
  };

  // Header controls
  $("calcOpenBtn").onclick = () => { updateCalc(); openModal("calcModal"); };
  ["calcSubtotal", "calcPeople", "calcTax", "calcTip"].forEach((id) => $(id).oninput = updateCalc);
  $("printBtn").onclick = () => window.print();
  $("fxToggleBtn").onclick = () => {
    state.fxEnabled = !state.fxEnabled;
    localStorage.setItem("sl_fx", state.fxEnabled ? "1" : "0");
    applyFxState();
  };
  $("themeToggleBtn").onclick = () => applyTheme(state.theme === "dark" ? "light" : "dark");

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeAllModals(); return; }
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
    const k = e.key.toLowerCase();
    if (k === "d") switchTab("dashboard");
    else if (k === "g") switchTab("groups");
    else if (k === "f") switchTab("friends");
    else if (k === "s") switchTab("settings");
    else if (k === "c") { updateCalc(); openModal("calcModal"); }
    else if (k === "n") { e.preventDefault(); switchTab("dashboard"); $("pTitle").focus(); }
    else if (e.key === "/") { e.preventDefault(); switchTab("dashboard"); $("pSearch").focus(); }
  });

  // Pause Vanta on hidden tab
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && state.vantaEffect) {
      try { state.vantaEffect.destroy(); } catch (_) {}
      state.vantaEffect = null;
    } else if (!document.hidden && state.fxEnabled && !state.vantaEffect) {
      initVanta();
    }
  });
}

/* ==================== Boot ==================== */

(async function init() {
  $("monthPicker").value = state.month;
  $("pDate").value = todayISO();
  $("incDate").value = todayISO();
  $("fDate").value = todayISO();
  document.documentElement.setAttribute("data-theme", state.theme);
  document.body.classList.toggle("fx-off", !state.fxEnabled);
  $("fxToggleBtn").classList.toggle("active", state.fxEnabled);

  bindEvents();
  bindSpotlight();
  initLenis();
  initVanta();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/static/sw.js").catch(() => {});
  }

  await loadUsers();
  await loadDashboard();
  animateEntrance("#tab-dashboard");
})();
