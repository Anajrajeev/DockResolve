(() => {
  const state = { view: "overview", order: null, cases: [], filter: "all", transcript: "", draft: null, key: null, timer: null, recognition: null };
  const $ = (id) => document.getElementById(id);
  const formatDate = (iso) => iso ? new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso)) : "—";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const statusText = s => ({ awaiting_review: "Awaiting review", reviewed: "Reviewed", rejected: "Rejected" }[s] || s);
  const money = n => n == null ? "—" : `₹${Number(n).toFixed(2)}`;
  const notify = (message) => { const t = $("toast"); t.textContent = message; t.classList.add("show"); clearTimeout(state.timer); state.timer = setTimeout(() => t.classList.remove("show"), 2600); };

  async function api(url, options = {}) {
    const response = await fetch(url, { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) } });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || `Request failed (${response.status})`);
    return body;
  }
  const post = (url, body) => api(url, { method: "POST", body: JSON.stringify(body) });

  function setView(view) {
    state.view = view;
    document.querySelectorAll(".view").forEach(el => el.classList.toggle("active", el.id === `${view}View`));
    document.querySelectorAll(".nav-item").forEach(el => el.classList.toggle("active", el.dataset.view === view));
    $("crumbTitle").textContent = ({ overview: "Overview", receive: "Receive goods", cases: "Exception cases" })[view];
    if (view === "overview" || view === "cases") refreshDashboard();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  async function refreshDashboard() {
    try {
      const data = await api("/api/dashboard"); state.cases = data.cases;
      $("sourcePill").classList.remove("live");
      $("sourcePill").innerHTML = `<i></i> Sample environment`;
      $("dataSourceTitle").textContent = "Sample purchase orders";
      $("dataSourceText").textContent = "Fictional demonstration data, stored locally.";
      $("siteLabel").textContent = "BLR · Receiving";
      $("metricFiled").textContent = data.metrics.filed;
      $("metricPending").textContent = data.metrics.pending;
      $("metricReceipts").textContent = data.metrics.receipts;
      $("metricCost").textContent = money(data.metrics.perReceiptCost);
      $("navPending").textContent = data.metrics.pending;
      renderCaseRows("recentCases", data.cases.slice(0, 6)); renderAllCases();
    } catch { notify("Could not load the local workspace."); }
  }
  function renderCaseRows(id, cases) {
    $(id).innerHTML = cases.map(c => `<tr><td><button class="case-link" data-case="${esc(c.id)}">${esc(c.id)}</button></td><td><span class="order-id">${esc(c.order_id)}</span></td><td>${esc(c.site)}</td><td>${esc(c.receiver)}</td><td><span class="status-badge status-${esc(c.status.replace("_", "-"))}">${esc(statusText(c.status))}</span></td><td>${formatDate(c.created_at)}</td><td><button class="row-open" data-case="${esc(c.id)}" aria-label="Open case">↗</button></td></tr>`).join("");
  }
  function renderAllCases() {
    const list = state.filter === "all" ? state.cases : state.cases.filter(c => c.status === state.filter);
    renderCaseRows("allCases", list);
    $("emptyCases").classList.toggle("hidden", state.cases.length > 0);
    $("emptyAll").classList.toggle("hidden", list.length > 0);
    $("caseTableSubtitle").textContent = `${state.cases.length} case${state.cases.length === 1 ? "" : "s"} across this site.`;
  }
  function setStep(num) {
    document.querySelectorAll(".step").forEach((el, i) => { el.classList.toggle("active", i + 1 === num); el.classList.toggle("complete", i + 1 < num); });
  }
  function showPanel(id) { ["orderPanel", "countPanel", "confirmPanel", "successPanel"].forEach(x => $(x).classList.toggle("hidden", x !== id)); }
  function beginReceipt() {
    state.order = null; state.draft = null; state.transcript = ""; state.key = null;
    $("orderInput").value = ""; $("orderError").classList.add("hidden"); showPanel("orderPanel"); setStep(1); setView("receive"); loadSampleOrders();
  }
  async function loadSampleOrders() {
    try { const { orders, source } = await api("/api/orders");
      $("sampleOrders").classList.toggle("hidden", source !== "sample");
      $("sampleOrders").innerHTML = `<span class="small-label">${source === "sample" ? "AVAILABLE IN SAMPLE ENVIRONMENT" : "SANDBOX ORDER NUMBER"}</span>${source === "sample" ? `<div class="order-shortcuts">${orders.map(o => `<button class="order-shortcut" data-order="${esc(o.id)}">${esc(o.id)} · ${esc(o.supplier)}</button>`).join("")}</div>` : ""}`;
    } catch { }
  }
  async function fetchOrder(id) {
    $("orderError").classList.add("hidden");
    try {
      const { order } = await api(`/api/orders/${encodeURIComponent(id.trim())}`);
      state.order = order; state.transcript = ""; $("siteLabel").textContent = `${order.site} · Receiving`; renderOrder(); showPanel("countPanel"); setStep(2);
    } catch (e) { $("orderError").textContent = e.message; $("orderError").classList.remove("hidden"); }
  }
  function renderOrder() {
    const order = state.order;
    $("orderSummary").innerHTML = `<strong>${esc(order.id)}</strong><span>·</span><span>${esc(order.supplier)}</span><span>·</span><span>${esc(order.site)}</span>`;
    $("countRows").innerHTML = order.items.map(item => `<div class="count-row" data-sku="${esc(item.sku)}"><div class="item-name"><strong>${esc(item.description)}</strong><span>${esc(item.sku)} · ${esc(item.unit)}</span></div><span class="expected-count">${Number(item.expected).toLocaleString("en-IN")} ${esc(item.unit)}</span><input class="quantity-input received-input" aria-label="Received ${esc(item.sku)}" type="number" min="0" step="any" placeholder="Count" data-expected="${Number(item.expected)}" data-unit="${esc(item.unit)}"><span class="variance none">—</span></div>`).join("");
    document.querySelectorAll(".received-input").forEach(el => el.addEventListener("input", updateVariances));
    $("transcriptLine").classList.toggle("hidden", !state.transcript); $("transcriptText").textContent = state.transcript;
  }
  function updateVariances() {
    document.querySelectorAll(".count-row").forEach(row => {
      const input = row.querySelector("input"), out = row.querySelector(".variance");
      if (input.value === "") { out.textContent = "—"; out.className = "variance none"; return; }
      const delta = Number(input.dataset.expected) - Number(input.value);
      if (!delta) { out.textContent = "Match"; out.className = "variance none"; }
      else { out.textContent = `${delta > 0 ? "−" : "+"}${Math.abs(delta)} ${input.dataset.unit}`; out.className = `variance ${delta > 0 ? "short" : "over"}`; }
    });
  }
  function collectReceived() { return Object.fromEntries([...document.querySelectorAll(".count-row input")].filter(x => x.value !== "").map(x => [x.closest(".count-row").dataset.sku, Number(x.value)])); }
  async function reviewReceipt() {
    $("countError").classList.add("hidden");
    try {
      const received = collectReceived();
      const { draft } = await post("/api/drafts", { orderId: state.order.id, received, receiver: "Anaj Rajeev", note: $("receiptNote").value });
      state.draft = draft; state.key = crypto.randomUUID().replaceAll("-", ""); renderDraft(); showPanel("confirmPanel"); setStep(3); $("confirmCheck").checked = false; $("fileCase").disabled = true;
    } catch (e) { $("countError").textContent = e.message; $("countError").classList.remove("hidden"); }
  }
  function renderDraft() {
    const draft = state.draft;
    $("draftSummary").innerHTML = `<div class="draft-card"><div class="draft-top"><strong>${esc(draft.order_id)} <span>· ${esc(draft.site)}</span></strong><span>${draft.items.length} discrepant line${draft.items.length === 1 ? "" : "s"}</span></div><div class="draft-lines">${draft.items.map(i => `<div class="draft-line"><span>${esc(i.sku)}</span><span>${i.expected} expected</span><span>${i.received} received</span><span class="variance ${i.expected > i.received ? "short" : "over"}">${i.expected > i.received ? "−" : "+"}${Math.abs(i.expected - i.received)} ${esc(i.unit)}</span></div>`).join("")}</div>${draft.note ? `<div class="draft-note">Note: ${esc(draft.note)}</div>` : ""}</div>`;
  }
  async function fileCase() {
    $("fileError").classList.add("hidden"); $("fileCase").disabled = true;
    try {
      const { case: c, replayed } = await post("/api/drafts/confirm", { draftId: state.draft.id, idempotencyKey: state.key, actor: "Anaj Rajeev" });
      $("successTitle").textContent = replayed ? "This case was already filed." : "Exception sent for review.";
      $("successReceipt").innerHTML = `<div class="receipt-head"><span>${esc(c.id)}</span><span>${esc(c.order_id)}</span></div>${c.items.map(i => `<div class="receipt-item"><span>${esc(i.sku)}</span><span>${i.expected} expected · ${i.received} received · ${i.variance > 0 ? "−" : "+"}${Math.abs(i.variance)} ${esc(i.unit)}</span></div>`).join("")}<div class="receipt-item"><span>Status</span><strong>${esc(statusText(c.status))}</strong></div>`;
      showPanel("successPanel"); await refreshDashboard(); speak(`Case ${c.id} filed for supervisor review.`);
    } catch (e) { $("fileError").textContent = e.message; $("fileError").classList.remove("hidden"); $("fileCase").disabled = false; }
  }
  async function showCase(id) {
    try {
      const { case: c } = await api(`/api/cases/${encodeURIComponent(id)}`);
      $("detailContent").innerHTML = `<div class="section-label">EXCEPTION CASE</div><h2>${esc(c.id)}</h2><div class="detail-meta">${esc(c.order_id)} · ${esc(c.site)} · Received by ${esc(c.receiver)} · ${formatDate(c.created_at)}</div><table class="detail-items"><thead><tr><th>SKU</th><th>EXPECTED</th><th>RECEIVED</th><th>VARIANCE</th></tr></thead><tbody>${c.items.map(i => `<tr><td>${esc(i.sku)}</td><td>${i.expected} ${esc(i.unit)}</td><td>${i.received} ${esc(i.unit)}</td><td class="variance ${i.variance > 0 ? "short" : "over"}">${i.variance > 0 ? "−" : "+"}${Math.abs(i.variance)} ${esc(i.unit)}</td></tr>`).join("")}</tbody></table>${c.note ? `<p class="detail-meta">Receiver note: ${esc(c.note)}</p>` : ""}<div class="detail-actions">${c.status === "awaiting_review" ? `<button class="button button-secondary" data-review="rejected" data-id="${esc(c.id)}">Reject</button><button class="button button-primary" data-review="reviewed" data-id="${esc(c.id)}">Mark reviewed</button>` : `<span class="status-badge status-${esc(c.status.replace("_", "-"))}">${esc(statusText(c.status))}</span>`}</div>`;
      $("detailDialog").showModal();
    } catch (e) { notify(e.message); }
  }
  function startVoice() {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) { notify("Voice recognition is unavailable here. Enter quantities in the table."); return; }
    if (state.recognition) { state.recognition.stop(); return; }
    const recognition = new Recognition(); state.recognition = recognition;
    recognition.lang = "hi-IN"; recognition.continuous = false; recognition.interimResults = true;
    recognition.onstart = () => { $("voiceButton").classList.add("recording"); $("voiceTitle").textContent = "Listening…"; $("liveBadge").classList.add("active"); $("liveBadge").textContent = "LIVE"; };
    recognition.onresult = event => {
      const transcript = [...event.results].map(x => x[0].transcript).join(" "); state.transcript = transcript;
      $("transcriptLine").classList.remove("hidden"); $("transcriptText").textContent = transcript;
      if (event.results[event.results.length - 1].isFinal) applyVoice(transcript);
    };
    recognition.onerror = event => notify(event.error === "not-allowed" ? "Allow microphone access to use voice input." : "Voice capture stopped. You can enter counts manually.");
    recognition.onend = () => { state.recognition = null; $("voiceButton").classList.remove("recording"); $("voiceTitle").textContent = "Talk through the delivery"; $("liveBadge").classList.remove("active"); $("liveBadge").textContent = "VOICE"; };
    recognition.start();
  }
  async function applyVoice(transcript) {
    try {
      const result = await post("/api/voice/parse", { transcript, orderId: state.order.id });
      if (result.order.id !== state.order.id) { notify(`Voice heard ${result.order.id}. Load that order to continue.`); return; }
      for (const [sku, qty] of Object.entries(result.received)) {
        const input = [...document.querySelectorAll(".count-row")].find(r => r.dataset.sku.toLowerCase() === sku.toLowerCase())?.querySelector("input");
        if (input) input.value = qty;
      }
      updateVariances(); notify(Object.keys(result.received).length ? "Counts added. Review every line before filing." : "Could not match a count. Enter quantities manually.");
    } catch (e) { notify(e.message); }
  }
  function speak(text) { if ("speechSynthesis" in window) { window.speechSynthesis.cancel(); const utter = new SpeechSynthesisUtterance(text); utter.lang = "en-IN"; window.speechSynthesis.speak(utter); } }

  document.addEventListener("click", async event => {
    const view = event.target.closest("[data-view]"); if (view) { setView(view.dataset.view); return; }
    const go = event.target.closest("[data-go]"); if (go) { setView(go.dataset.go); return; }
    const shortcut = event.target.closest("[data-order]"); if (shortcut) { $("orderInput").value = shortcut.dataset.order; fetchOrder(shortcut.dataset.order); return; }
    const caseButton = event.target.closest("[data-case]"); if (caseButton) { showCase(caseButton.dataset.case); return; }
    const review = event.target.closest("[data-review]"); if (review) {
      try { await post("/api/cases/review", { caseId: review.dataset.id, decision: review.dataset.review, actor: "Anaj Rajeev" }); $("detailDialog").close(); notify(review.dataset.review === "reviewed" ? "Case marked as reviewed." : "Case rejected."); await refreshDashboard(); } catch (e) { notify(e.message); } return;
    }
    const filter = event.target.closest("[data-filter]"); if (filter) { state.filter = filter.dataset.filter; document.querySelectorAll(".filter-tab").forEach(x => x.classList.toggle("active", x === filter)); renderAllCases(); }
  });
  $("startReceipt").addEventListener("click", beginReceipt); $("emptyStart").addEventListener("click", beginReceipt);
  $("searchOrder").addEventListener("click", () => fetchOrder($("orderInput").value)); $("loadOrder").addEventListener("click", () => fetchOrder($("orderInput").value));
  $("orderInput").addEventListener("keydown", e => { if (e.key === "Enter") fetchOrder(e.currentTarget.value); });
  $("backToOrder").addEventListener("click", () => { showPanel("orderPanel"); setStep(1); });
  $("cancelCount").addEventListener("click", () => { showPanel("orderPanel"); setStep(1); });
  $("reviewReceipt").addEventListener("click", reviewReceipt); $("editDraft").addEventListener("click", () => { showPanel("countPanel"); setStep(2); });
  $("fileCase").addEventListener("click", fileCase); $("confirmCheck").addEventListener("change", e => { $("fileCase").disabled = !e.target.checked; });
  $("voiceButton").addEventListener("click", startVoice); $("clearTranscript").addEventListener("click", () => { state.transcript = ""; $("transcriptLine").classList.add("hidden"); });
  $("newReceipt").addEventListener("click", beginReceipt); $("helpButton").addEventListener("click", () => $("aboutDialog").showModal()); $("aboutFooter").addEventListener("click", () => $("aboutDialog").showModal()); $("settingsClose").addEventListener("click", () => $("aboutDialog").close());
  const day = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long" }).format(new Date()); $("todayLabel").textContent = day.toUpperCase();
  refreshDashboard(); loadSampleOrders();
})();
