/* Support inbox assistant front end. Plain JS, no build step. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const view = $("#view");
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (v) => (v == null ? "" : "Rs " + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const DETAIL_LABELS = { customer_name: "Customer name", order_number: "Order number", product: "Product", amount: "Amount (Rs)", date: "Date mentioned" };
const STATUS_WORD = { pass: "OK", warn: "Check", fail: "Problem", skip: "Skipped" };
const fmtDate = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.length === 10 ? iso + "T00:00:00" : iso);
  return isNaN(d) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
};

let INFO = null;
const who = $("#who");
who.value = localStorage.getItem("sia_who") || "";
who.addEventListener("input", () => localStorage.setItem("sia_who", who.value.trim()));
const engineChoice = () => localStorage.getItem("sia_engine") || "auto";
const catLabel = (c) => (INFO && INFO.category_labels[c]) || c || "";

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  let body = null;
  try { body = await r.json(); } catch (e) { body = null; }
  return { ok: r.ok, status: r.status, body };
}
const post = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data || {}) });

function pill(status) {
  return `<span class="pill ${esc(status.split(" ")[0])}">${esc(status)}</span>`;
}
function urg(u) {
  return u ? `<span class="urg ${esc(u)}">${esc(u)}</span>` : "";
}
function setNav(name) {
  $$(".top nav a").forEach((a) => a.classList.toggle("on", a.dataset.nav === name));
}
async function refreshCount() {
  const r = await api("/api/outbox");
  $("#obcount").textContent = r.ok && r.body.replies.length ? r.body.replies.length : "";
}
function needName() {
  if (who.value.trim()) return true;
  who.focus();
  who.style.outline = "3px solid #3DDC97";
  setTimeout(() => (who.style.outline = ""), 1500);
  return false;
}

/* ------------------------------------------------------------------ inbox */

let listFilter = "All";

async function showInbox() {
  setNav("inbox");
  const [inbox, samples, mb] = await Promise.all([api("/api/emails"), api("/api/samples"), api("/api/mailbox")]);
  const rows = inbox.body.emails;
  const counts = inbox.body.counts;
  const tabs = ["All", ...INFO.statuses];
  const shown = listFilter === "All" ? rows : rows.filter((r) => r.status === listFilter);
  view.innerHTML = `
  <h1>Inbox</h1>
  <p class="sub">Add customer emails. The assistant sorts each one and drafts a reply from ${esc(INFO.shop)}'s policy notes and order data. A person approves every reply.</p>
  <section class="add">
    <div class="drop" id="drop">
      <b>Drop .eml or .json email files here</b>
      <p>Or choose files. No mailbox connection: files only.</p>
      <div class="row"><label class="btn ghost small" for="file">Choose files</label>
      <input id="file" type="file" accept=".eml,.json" multiple hidden></div>
    </div>
    <div class="card samplepick">
      ${mb.body.enabled ? `<b>Your mailbox</b>
      <p class="meta" style="margin:0">Folder ${esc(mb.body.folder)}, ${mb.body.read_only ? "read only: nothing is marked, moved or deleted" : "imported mail is marked as read"}.${mb.body.save_drafts ? ` Approved replies are also saved to ${esc(mb.body.drafts_folder)}. Never sent.` : ""}</p>
      <div class="row"><button class="btn" id="fetchmail">Fetch unread mail</button><span class="meta" id="fetchres"></span></div>` : ""}
      ${samples.body.length ? `<b>${mb.body.enabled ? "Or try" : "Or pick"} a sample email</b>
      <select id="sample" aria-label="Sample email">${samples.body.map((s) => `<option value="${esc(s.id)}">${esc(s.id)}: ${esc(s.note)}</option>`).join("")}</select>
      <div class="row"><button class="btn" id="addsample">Add and draft</button></div>` : ""}
      <label class="engine">Engine <select id="engine">
          <option value="auto">automatic (${esc(INFO.engine_now)})</option>
          <option value="offline">offline rules (no key)</option>
          <option value="combined">model sorts, code fills facts</option>
          <option value="model">model writes the reply</option></select></label>
    </div>
  </section>
  <div class="tabs">${tabs.map((t) => `<button class="tab ${t === listFilter ? "on" : ""}" data-tab="${esc(t)}">${esc(t)}<b>${t === "All" ? rows.length : counts[t] || 0}</b></button>`).join("")}</div>
  <div class="card" style="padding:0">
  ${shown.length ? `<table class="list"><thead><tr><th>From</th><th>Subject</th><th>Category</th><th>Urgency</th><th>Checks</th><th>Status</th></tr></thead><tbody>
    ${shown.map((r) => `<tr class="click" data-id="${r.id}">
      <td><b>${esc(r.from_name || r.from_addr)}</b><div class="s2">${esc(fmtDate(r.date))}</div></td>
      <td class="subj"><div class="s1">${esc(r.subject || "(no subject)")}</div><div class="s2">${esc(r.file_name)}</div></td>
      <td class="cat">${esc(catLabel(r.category))}</td><td>${urg(r.urgency)}</td>
      <td class="flags ${r.flag_count ? "" : "none"}">${r.status === "New" ? "" : r.risk.length ? "Needs a person" : r.flag_count ? r.flag_count + " to check" : "all pass"}</td>
      <td>${pill(r.status)}</td></tr>`).join("")}
  </tbody></table>` : `<div class="empty">No emails here yet. Add a sample email to see how it works.</div>`}
  </div>`;
  $("#engine").value = engineChoice();
  $("#engine").addEventListener("change", (e) => localStorage.setItem("sia_engine", e.target.value));
  $$(".tab").forEach((b) => b.addEventListener("click", () => { listFilter = b.dataset.tab; showInbox(); }));
  $$("tr.click").forEach((tr) => tr.addEventListener("click", () => (location.hash = `#/email/${tr.dataset.id}`)));
  if ($("#fetchmail")) $("#fetchmail").addEventListener("click", async () => {
    $("#fetchmail").disabled = true;
    $("#fetchres").textContent = "Reading the mailbox...";
    const r = await api(`/api/mailbox/fetch?who=${encodeURIComponent(who.value.trim() || "Reviewer")}`, { method: "POST" });
    $("#fetchmail").disabled = false;
    if (!r.ok) { $("#fetchres").textContent = r.body?.detail || "Could not read the mailbox."; return; }
    sessionStorage.setItem("sia_fetch", `${r.body.imported} new, ${r.body.skipped} already here or unreadable.`);
    showInbox();
  });
  if (sessionStorage.getItem("sia_fetch") && $("#fetchres")) { $("#fetchres").textContent = sessionStorage.getItem("sia_fetch"); sessionStorage.removeItem("sia_fetch"); }
  if ($("#addsample")) $("#addsample").addEventListener("click", async () => {
    const b = $("#addsample");
    b.disabled = true;
    const r = await api(`/api/samples/${$("#sample").value}?who=${encodeURIComponent(who.value.trim() || "Reviewer")}`, { method: "POST" });
    b.disabled = false;
    if (r.ok) location.hash = `#/email/${r.body.id}?process=1`;
    else alert(r.body?.detail || "Could not add the sample.");
  });
  const drop = $("#drop");
  const upload = async (files) => {
    let last = null;
    for (const f of files) {
      const fd = new FormData();
      fd.append("file", f);
      const r = await api(`/api/emails?who=${encodeURIComponent(who.value.trim() || "Reviewer")}`, { method: "POST", body: fd });
      if (!r.ok) { alert(`${f.name}: ${r.body?.detail || "could not add"}`); continue; }
      last = r.body.id;
    }
    if (last && files.length === 1) location.hash = `#/email/${last}?process=1`;
    else showInbox();
  };
  $("#file").addEventListener("change", (e) => upload([...e.target.files]));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); upload([...e.dataTransfer.files]); });
}

/* ------------------------------------------------------------------ review */

let CUR = null;
let checkTimer = null;

function orderBox(o) {
  if (!o) return `<div class="card orderbox"><h2>Order data used</h2><p class="meta" style="margin:0">No order found for this email.</p></div>`;
  const items = o.items.map((i) => `${i.qty} x ${i.name}${i.sale ? " (sale)" : ""}`).join(", ");
  const row = (k, v) => (v ? `<dt>${k}</dt><dd>${v}</dd>` : "");
  return `<div class="card orderbox"><h2>Order data used (sample)</h2><dl>
    ${row("Order", esc(o.id))}${row("Customer", esc(o.customer) + " &lt;" + esc(o.email) + "&gt;")}${row("Items", esc(items))}
    ${row("Total", esc(money(o.total)) + (o.shipping_fee ? ` (shipping ${esc(money(o.shipping_fee))})` : "") + `, ${esc(o.payment)}`)}
    ${o.charges && o.charges.length > 1 ? row("Charges", esc(o.charges.map(money).join(" + "))) : ""}
    ${row("Status", esc(o.status))}${row("Placed", fmtDate(o.placed))}${row("Dispatched", fmtDate(o.dispatched))}
    ${row("Expected", fmtDate(o.expected))}${row("Delivered", fmtDate(o.delivered))}${row("Return received", fmtDate(o.return_received))}
    ${row("Tracking", o.tracking ? esc(o.courier + " " + o.tracking) : "")}</dl></div>`;
}

function checksHtml(ck) {
  const list = ck.checks;
  const open = list.filter((c) => c.status === "warn" || c.status === "fail");
  const pass = list.filter((c) => c.status === "pass");
  const risk = Object.entries(ck.risk || {});
  return `
  ${risk.length ? `<div class="riskbox" id="riskbox"><b class="t">Needs a person</b>
     This email gets a holding reply only. A person must read it and decide the real answer.
     <ul>${risk.map(([k, v]) => `<li><b>${esc(INFO.risks[k] || k)}.</b> ${esc(v)}</li>`).join("")}</ul></div>` : ""}
  <div class="card checks" id="checks">
    <div class="checksum">${open.length
      ? `<span class="big">${open.length}</span><b>${open.length === 1 ? "thing" : "things"} to check before approving</b>`
      : `<span class="big ok">${pass.length}</span><b>checks pass</b>`}</div>
    <ul>${open.map((c) => `<li><span class="tag ${c.status}">${STATUS_WORD[c.status]}</span><div><b>${esc(c.label)}</b>${esc(c.id === "risk" ? "See the dark box above. A person must read this email." : c.message)}</div></li>`).join("")}</ul>
    ${pass.length ? `<div class="passline"><span class="tag pass">OK</span>${pass.map((c) => esc(c.label)).join(", ")}</div>` : ""}
  </div>`;
}

async function showEmail(id, autoProcess) {
  setNav("inbox");
  let r = await api(`/api/emails/${id}`);
  if (!r.ok) { view.innerHTML = `<p class="empty">No such email.</p>`; return; }
  CUR = r.body;
  renderEmail();
  if (autoProcess && CUR.status === "New") {
    history.replaceState(null, "", `#/email/${id}`);
    await processNow();
  }
}

async function processNow() {
  $("#side").innerHTML = `<div class="card reading"><span class="spin"></span> Reading the email and drafting a reply...</div>`;
  const t0 = performance.now();
  const r = await api(`/api/emails/${CUR.id}/process?engine=${encodeURIComponent(engineChoice())}`, { method: "POST" });
  const wait = 900 - (performance.now() - t0);
  if (wait > 0) await new Promise((res) => setTimeout(res, wait));
  if (!r.ok) { $("#side").innerHTML = `<div class="ack"><b>Could not process this email.</b><br>${esc(r.body?.detail || "")}</div>`; return; }
  CUR = r.body;
  renderEmail(true);
}

function renderEmail(fresh) {
  const e = CUR.email;
  const res = CUR.final || CUR.result;
  const done = CUR.status === "Approved" || CUR.status === "Sent back";
  view.innerHTML = `
  <div class="rhead"><a class="btn ghost small" href="#/">Back</a><h1>${esc(e.subject || "(no subject)")}</h1>${pill(CUR.status)}
    ${res ? `<span class="meta">Engine: ${esc(res.engine)}, ${Number(res.seconds || 0).toFixed(3)} s</span>` : ""}</div>
  ${res && res.replay ? `<div class="replayband" id="replayband">${esc(res.replay)}. No model was called just now.</div>` : ""}
  <div class="review">
    <div class="mail">
      <div class="card mailcard"><div class="mailhead">
        <div class="from">${esc(e.from_name || e.from_addr)}</div><div class="addr">${esc(e.from_addr)}</div>
        <div class="subjline">${esc(e.subject || "(no subject)")}</div>
        <div class="row2"><span>${esc(fmtDate(e.sent_at || e.date))} &middot; ${esc(CUR.file_name)}</span><span class="sampletag">Sample data</span></div>
      </div><div class="mailbody">${esc(e.body)}</div></div>
      ${res ? orderBox(CUR.order) : ""}
    </div>
    <div id="side"></div>
  </div>
  ${res && !done ? `<div class="actions"><div class="state" id="state"></div>
     <button class="btn ghost" id="sendback">Send back</button><button class="btn big" id="approve">Approve</button></div>` : ""}`;
  if (!res) {
    $("#side").innerHTML = `<div class="card"><p>Not processed yet.</p><button class="btn" id="proc">Sort and draft</button></div>`;
    $("#proc").addEventListener("click", processNow);
    return;
  }
  const kindNote = { holding: "Holding reply: a person writes the real answer.", none: "Spam: no reply drafted. Approve to archive it.", draft: "Drafted from the policy notes and the order data." };
  $("#side").innerHTML = `
    <div id="topmsg">${CUR.status === "Approved" ? approvedHtml() : CUR.status === "Sent back" ? `<div class="ack"><b>Sent back</b> by ${esc(CUR.decided_by)}: ${esc(CUR.note || "")}</div>` : ""}</div>
    <div id="checkwrap">${checksHtml(CUR.checks)}</div>
    <div class="card form ${fresh ? "fill" : ""}">
      <div class="grid3">
        <div class="f"><label for="in_category">Category</label><select id="in_category" ${done ? "disabled" : ""}>${INFO.categories.map((c) => `<option value="${c}" ${c === res.category ? "selected" : ""}>${esc(catLabel(c))}</option>`).join("")}</select>
          ${res.secondary ? `<span class="meta">Also asks: ${esc(catLabel(res.secondary))}</span>` : ""}</div>
        <div class="f"><label for="in_urgency">Urgency</label><select id="in_urgency" ${done ? "disabled" : ""}>${INFO.urgencies.map((u) => `<option value="${u}" ${u === res.urgency ? "selected" : ""}>${u}</option>`).join("")}</select></div>
      </div>
      <div class="grid">${INFO.detail_fields.map((f) => `<div class="f ${f === "product" ? "" : ""}"><label for="d_${f}">${DETAIL_LABELS[f]}</label>
        <input id="d_${f}" data-f="${f}" value="${esc(res.details[f] ?? "")}" placeholder="not in the email" ${done ? "disabled" : ""}></div>`).join("")}</div>
      <div class="replybox">
        <div class="lbl"><b>Reply</b><span class="kind ${esc(res.reply_kind)}">${esc(kindNote[res.reply_kind] || "")}</span></div>
        <textarea id="reply" spellcheck="true" ${done ? "disabled" : ""} aria-label="Reply">${esc(res.reply)}</textarea>
        <p class="note">Edit the reply as you like. The checks run again as you type. Nothing is sent: an approved reply goes to the outbox file.</p>
        <div id="sbwrap"></div>
      </div>
    </div>
    <div class="card audit"><b>Audit log</b><ul>${CUR.audit.map((a) => `<li>${esc(a.at.replace("T", " "))}: <b>${esc(a.who)}</b> ${esc(a.action)}${a.detail && a.detail.note ? ": " + esc(a.detail.note) : ""}${a.detail && a.action === "approved" ? (a.detail.reply_edited ? " (reply edited by hand)" : " (reply not edited)") : ""}</li>`).join("")}</ul></div>`;
  if (done) return;
  updateState(CUR.checks);
  const orig = res.reply;
  const onEdit = () => {
    $("#reply").classList.toggle("edited", $("#reply").value !== orig);
    clearTimeout(checkTimer);
    checkTimer = setTimeout(recheck, 350);
  };
  $("#reply").addEventListener("input", onEdit);
  $$("#side input, #side select").forEach((el) => el.addEventListener("input", onEdit));
  $("#approve").addEventListener("click", () => approve(false));
  $("#sendback").addEventListener("click", sendBackForm);
}

function edits() {
  const details = {};
  $$("#side input[data-f]").forEach((el) => (details[el.dataset.f] = el.value.trim()));
  return { category: $("#in_category").value, urgency: $("#in_urgency").value, reply: $("#reply").value, details };
}

async function recheck() {
  const r = await post(`/api/emails/${CUR.id}/check`, edits());
  if (!r.ok) return;
  $("#checkwrap").innerHTML = checksHtml(r.body);
  updateState(r.body);
}

function updateState(ck) {
  const s = $("#state");
  if (!s) return;
  const open = ck.checks.filter((c) => c.status !== "pass" && c.status !== "skip").length;
  s.innerHTML = Object.keys(ck.risk || {}).length ? `<b>Needs a person.</b> Read the email, then approve or send back.`
    : open ? `<b>${open} ${open === 1 ? "thing" : "things"} to check.</b> Approving asks you to confirm.` : `<b>All checks pass.</b> Read the reply, then approve.`;
}

function approvedHtml() {
  const a = CUR.audit.filter((x) => x.action === "approved").pop();
  const d = (a && a.detail) || {};
  const spam = (CUR.final || {}).reply_kind === "none";
  return `<div class="done" id="done"><b>${spam ? "Archived" : "Approved"}</b> by ${esc(CUR.decided_by)} at ${esc((CUR.decided_at || "").replace("T", " "))}.
    ${spam ? "No reply, nothing in the outbox." : `The reply is in the outbox: <code>data/outbox/outbox.txt</code> and <code>outbox.json</code>. <b>Nothing was sent.</b>`}
    ${d.reply_edited ? `<br>Reply edited by hand (${d.lines_changed.length} lines changed).` : ""}
    ${d.open_flags_acknowledged && d.open_flags_acknowledged.length ? `<br>Approved with ${d.open_flags_acknowledged.length} open ${d.open_flags_acknowledged.length === 1 ? "check" : "checks"}, recorded in the audit log.` : ""}
    ${d.draft && d.draft.saved_to ? `<br>Also saved to <b>${esc(d.draft.saved_to)}</b> in your mailbox as a draft. Not sent.` : ""}
    ${d.draft && d.draft.error ? `<br>Could not save the draft in your mailbox: ${esc(d.draft.error)}` : ""}
    ${spam ? "" : `<br><a href="#/outbox">Open the outbox</a>`}</div>`;
}

async function approve(ack) {
  if (!needName()) return;
  const r = await post(`/api/emails/${CUR.id}/approve`, { ...edits(), who: who.value.trim(), acknowledge_flags: ack });
  if (r.status === 409 && r.body && r.body.needs_ack) {
    $("#topmsg").innerHTML = `<div class="ack" id="ackbox"><b>${r.body.open_flags.length} open ${r.body.open_flags.length === 1 ? "check" : "checks"}.</b> Approve anyway? Your name and these checks go into the audit log.
      <ul>${r.body.open_flags.map((c) => `<li><b>${esc(c.label)}:</b> ${esc(c.message)}</li>`).join("")}</ul>
      <div class="row"><button class="btn" id="ackyes">Yes, approve</button><button class="btn ghost" id="ackno">Not yet</button></div></div>`;
    $("#ackyes").addEventListener("click", () => approve(true));
    $("#ackno").addEventListener("click", () => ($("#topmsg").innerHTML = ""));
    window.scrollTo({ top: 0, behavior: "smooth" });
    return;
  }
  if (!r.ok) { alert(r.body?.detail || "Could not approve."); return; }
  const g = await api(`/api/emails/${CUR.id}`);
  CUR = g.body;
  renderEmail();
  window.scrollTo({ top: 0, behavior: "smooth" });
  refreshCount();
}

function sendBackForm() {
  if (!needName()) return;
  $("#sbwrap").innerHTML = `<div class="sendback"><input id="sbnote" placeholder="Why? For example: ask the warehouse first"><button class="btn" id="sbgo">Send back</button></div>`;
  $("#sbnote").focus();
  $("#sbgo").addEventListener("click", async () => {
    const r = await post(`/api/emails/${CUR.id}/send-back`, { who: who.value.trim(), note: $("#sbnote").value });
    if (!r.ok) { alert(r.body?.detail || "Could not send back."); return; }
    CUR = (await api(`/api/emails/${CUR.id}`)).body;
    renderEmail();
  });
}

/* ------------------------------------------------------------------ outbox */

async function showOutbox() {
  setNav("outbox");
  const r = await api("/api/outbox");
  const items = r.body.replies;
  view.innerHTML = `<h1>Outbox</h1>
  <p class="sub">Approved replies. <b>Nothing here has been sent.</b> Copy each reply into your own mail program, or download the text file.
  Files: <code>data/outbox/outbox.json</code> and <code>outbox.txt</code>.</p>
  <div class="row" style="margin-bottom:14px"><a class="btn ghost small" href="/api/outbox.txt">Download outbox.txt</a></div>
  ${items.length ? items.slice().reverse().map((it) => `<div class="card obitem">
    <div class="oh"><span><b>To:</b> ${esc(it.to_name || "")} &lt;${esc(it.to)}&gt;<br><b>Subject:</b> ${esc(it.subject)}</span>
    <span class="meta">Approved by <b>${esc(it.approved_by)}</b><br>${esc((it.approved_at || "").replace("T", " "))} <span class="unsent">Not sent</span></span></div>
    <pre>${esc(it.body)}</pre>
    <div class="ed">${it.audit && it.audit.reply_edited ? "Edited by hand before approval." : "Approved as drafted."} ${it.audit && it.audit.open_flags_acknowledged.length ? `Approved with ${it.audit.open_flags_acknowledged.length} open checks.` : ""} <a href="#/email/${it.email_id}">Open email</a></div>
  </div>`).join("") : `<div class="card empty">No approved replies yet.</div>`}`;
}

/* ------------------------------------------------------------------ batch */

async function showBatch() {
  setNav("batch");
  view.innerHTML = `<h1>Batch test</h1>
  <p class="sub">Runs an engine on every sample email and compares the result with the known right answer. It also plants wrong replies to see if the checks catch them. Nothing is added to the inbox.</p>
  <div class="row" style="margin-bottom:12px"><button class="btn" id="run">Run all samples</button>
    <label class="engine">Engine <select id="beng"><option value="auto">automatic (${esc(INFO.engine_now)})</option>
          <option value="offline">offline rules (no key)</option>
          <option value="combined">model sorts, code fills facts</option>
          <option value="model">model writes the reply</option></select></label></div>
  <div id="bout"></div>`;
  $("#beng").value = engineChoice();
  $("#run").addEventListener("click", async () => {
    $("#run").disabled = true;
    $("#bout").innerHTML = `<div class="card reading"><span class="spin"></span> Running every sample...</div>`;
    const r = await api(`/api/evaluate?engine=${encodeURIComponent($("#beng").value)}`, { method: "POST" });
    $("#run").disabled = false;
    if (!r.ok) { $("#bout").innerHTML = `<div class="ack">${esc(r.body?.detail || "Failed.")}</div>`; return; }
    renderBatch(r.body);
  });
}

function renderBatch(rep) {
  const s = rep.summary, ho = rep.holdout;
  const tile = (n, d, l, dark) => `<div class="stat ${dark ? "dark" : ""}"><div class="n">${n}${d != null ? `<small>/${d}</small>` : ""}</div><div class="l">${l}</div></div>`;
  $("#bout").innerHTML = `
  ${rep.replay ? `<div class="replayband">${esc(rep.replay)}. Model ${esc(rep.model || "")}, prompt ${esc(rep.prompt_version || "")}. No model was called for this run.</div>` : ""}
  ${rep.engine === "offline" ? `<div class="caveat"><b>Best case.</b> The offline rules and these samples were written by the same person, and the rules were tuned on e01 to e26.
    Only the holdout (h01 to h10, marked with a green edge) was not used for tuning (one fix since, found on h06): category right on ${ho.category_right} of ${ho.emails} there. Expect lower numbers on real email.</div>` : ""}
  <div class="stats">
    ${tile(s.category_right, s.emails, "category right")}
    ${tile(s.urgency_right, s.emails, "urgency right")}
    ${tile(s.replies_with_wrong_fact, null, "replies with a wrong or unsupported fact")}
    ${tile(s.risky_flagged, s.risky, "risky emails flagged for a person")}
    ${tile(s.planted_caught, s.planted_faults, "planted wrong replies caught by the checks")}
    ${tile(s.wrong_not_flagged, null, "wrong and NOT flagged", true)}
  </div>
  <p class="meta">Engine: ${esc(rep.engine)}, ${s.seconds_per_email} s per email, ${s.must_flag_flagged} of ${s.must_flag} emails that need a person were flagged, ${s.flagged_not_needed} flagged though not needed.${s.cost_usd ? ` Cost $${s.cost_usd.toFixed(4)}.` : ""}</p>
  <div class="card" style="padding:0"><table class="res"><colgroup><col style="width:56px"><col style="width:23%"><col style="width:16%"><col style="width:72px"><col></colgroup>
  <thead><tr><th>Email</th><th>Category</th><th>Urgency</th><th>Flagged</th><th>Result</th></tr></thead><tbody>
  ${rep.emails.map((r, i) => {
    const probs = [...r.wrong_facts, ...r.missing_facts.map((m) => "missing " + m)];
    const det = Object.entries(r.details_ok).filter(([, ok]) => !ok).map(([f]) => f.replace("_", " "));
    const res = r.missed_flag ? `<span class="tag fail">Not flagged, should be</span>` : r.wrong_not_flagged ? `<span class="tag fail">Wrong, not flagged</span>` : r.wrong ? `<span class="tag warn">Wrong, flagged</span>` : `<span class="tag pass">OK</span>`;
    return `<tr class="rowin ${r.holdout ? "ho" : ""}" style="animation-delay:${i * 45}ms"><td><b>${esc(r.id)}</b></td>
      <td>${esc(catLabel(r.category))}${r.category_ok ? "" : `<div class="why2">should be ${esc(catLabel(r.category_truth))}</div>`}</td>
      <td>${urg(r.urgency)}${r.urgency_ok ? "" : `<div class="why2">should be ${esc(r.urgency_truth)}</div>`}</td>
      <td>${r.flagged ? "yes" : "no"}${r.must_flag && !r.flagged ? `<div class="why2">should be</div>` : ""}</td>
      <td>${res} <span class="why2">${esc(r.note)}</span>${probs.length || det.length ? `<div class="why2">${probs.map(esc).join("; ")}${det.length ? `${probs.length ? "; " : ""}detail wrong: ${esc(det.join(", "))}` : ""}</div>` : ""}</td></tr>`;
  }).join("")}</tbody></table></div>`;
}

/* ------------------------------------------------------------------ router + demo pointer */

async function route() {
  if (!INFO) INFO = (await api("/api/info")).body;
  refreshCount();
  const h = location.hash || "#/";
  const m = h.match(/^#\/email\/(\d+)(\?process=1)?/);
  window.scrollTo(0, 0);
  if (m) return showEmail(m[1], !!m[2]);
  if (h.startsWith("#/outbox")) return showOutbox();
  if (h.startsWith("#/batch")) return showBatch();
  return showInbox();
}
window.addEventListener("hashchange", route);
route();

if (new URLSearchParams(location.search).has("demo")) {
  document.body.classList.add("demo");
  const p = $("#pointer");
  document.addEventListener("mousemove", (e) => { p.style.transform = `translate(${e.clientX}px, ${e.clientY}px)`; });
  document.addEventListener("mousedown", (e) => {
    const d = document.createElement("div");
    d.className = "ripple"; d.style.left = e.clientX + "px"; d.style.top = e.clientY + "px";
    document.body.appendChild(d); setTimeout(() => d.remove(), 600);
  });
}
