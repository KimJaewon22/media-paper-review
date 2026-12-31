"use strict";
// 서버에서 온 글은 textContent로만 넣는다.
const $ = (id) => document.getElementById(id);
const SEVERITY = { major: "중대", minor: "보통", verify: "확인 필요" };
const EFFORT = { low: "작음", medium: "중간", high: "큼" };
const STATUS = { queued: "대기 중", running: "검토 중", done: "완료", failed: "실패", limit: "한도", interrupted: "중단" };
// [이름, 단계 키]. 예전 빠른·정밀 검토는 심사 3인을 한 줄로 묶는다.
const STAGES = [
  ["전처리", ["ingest"]], ["원고 분석", ["analyze"]], ["문헌 검색", ["retrieve"]],
  ["그림 읽기", ["figures"]], ["원고 검토", ["single"]],
  ["심사 3인", ["review_theory", "review_methods", "review_media"]], ["근거 검증", ["verify"]],
  ["재확인", ["recheck"]], ["편집", ["edit"]], ["최종 확인", ["finalize"]], ["선행연구 비교", ["compare"]],
];
// 통합 검토는 순서가 다르고, 전문가는 고르지 않으면 건너뛰므로 따로 한 줄씩 둔다.
const UNIFIED_STAGES = [
  ["전처리", ["ingest"]], ["그림 읽기", ["figures"]], ["문헌 검색", ["retrieve"]], ["기본 심사", ["base"]],
  ["전문가 선택", ["route"]], ["방법·통계 전문가", ["expert_methods"]], ["이론·문헌 전문가", ["expert_theory"]],
  ["근거 검증", ["verify"]], ["최종 확인", ["finalize"]], ["선행연구 비교", ["compare"]],
];
const MAX_PRIORS = 5;
const MAX_BYTES = 60_000_000;
const CITED = { cited: "원고 참고문헌에 있음", not_found: "참고문헌에서 찾지 못함", unknown: "참고문헌에 있는지 확인하지 못함" };
const COMPARE_KINDS = { same: "같은 점", different: "다른 점", explain: "원고에서 설명할 것", strengthen: "보강할 수 있는 부분" };
const MODE = { unified: "통합 검토", quick: "빠른 검토", precise: "정밀 검토" };
const NEW_MODE = "quick";  // 새 검토의 기본 선택. 통합 검토는 지난 작업을 보여 줄 때만 쓴다
const newMode = () => document.querySelector("input[name=mode]:checked")?.value || NEW_MODE;
const EXPERTS = { methods: "방법·통계", theory: "이론·문헌" };
const SOLVABLE = { now: "글 수정이나 가진 자료의 재분석으로 가능", small_data: "작은 추가 자료로 가능" };
const STATE = { pending: "대기", running: "진행 중", done: "완료", skipped: "건너뜀", failed: "멈춤" };
const VERDICT = { correct: "맞음", wrong: "틀림", known: "이미 앎" };
const TABS = ["findings", "overall", "solvable", "literature", "questions", "unchecked"];
const narrow = window.matchMedia("(max-width: 760px)");

let current = null;   // 보고 있는 작업 id
let shown = null;     // 보고서를 그린 작업 id
let timer = null;
let page = 1;
let rects = [];
let request = 0;      // 늦게 온 강조 응답을 버리기 위한 번호
let view = null;      // 결과 화면의 상태
let listScroll = 0;
let starting = false;
let priors = [];      // 비교할 선행연구 파일

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, className, onClick) {
  const node = el("button", text, className);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

async function api(path, options = {}) {
  options.headers = { "X-Paper-Agent": "1", ...(options.headers || {}) };
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const error = new Error(typeof body.detail === "string" ? body.detail : "요청이 실패했습니다.");
    error.status = response.status;
    throw error;
  }
  return response.json();
}

const problem = (error) => (error instanceof TypeError ? "서버에 연결할 수 없습니다." : error.message);

function fail(error) {
  $("message").textContent = problem(error);
}

function show(name) {
  for (const id of ["home", "progress", "result"]) $("view-" + id).hidden = id !== name;
  $("loading").hidden = name !== null;
  $("message").textContent = "";
  window.scrollTo(0, 0);
}

// 첫 화면 -------------------------------------------------------------
async function loadUsage() {
  const u = await api("/api/usage");
  const when = new Date(u.reset_at * 1000).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" });
  $("usage").textContent = `오늘 남은 LLM 호출 ${u.remaining}회 (하루 ${u.cap}회). ${when}에 다시 채워집니다.`;
}

let backends = null;  // {backends, required}

// 선행연구를 넣으면 비교 단계가 쓰는 CLI와 곳까지 더한 값을 쓴다. 동의 문구와 보내는 값이 같아야 한다.
function backendRoute(mode) {
  const compare = priors.length > 0;
  return {
    required: (compare && backends.required_compare?.[mode]) || backends.required[mode],
    providers: (compare && backends.providers_compare?.[mode]) || backends.providers[mode],
  };
}

function renderStart() {
  const mode = newMode();
  $("calls").hidden = mode !== "quick";
  $("calls-precise").hidden = mode !== "precise";
  const need = backends ? backendRoute(mode).required : [];
  const blocked = (backends?.backends || []).filter((b) => need.includes(b.name) && !b.ok);
  $("blocked").hidden = !blocked.length;
  $("blocked").textContent = blocked.length
    ? `검토를 시작할 수 없습니다. ${blocked.map((b) => `${b.label} CLI: ${b.state}`).join(", ")}.` : "";
  $("start").disabled = starting || blocked.length > 0;
  if (!backends) return;
  $("accounts-more").open = blocked.length > 0;  // 필요한 CLI에 문제가 있을 때만 펼친다
  renderConsent(mode);
}

// 표에 따라 원고가 실제로 가는 곳을 적는다. 곳이 바뀌면 동의를 다시 받는다.
function renderConsent(mode) {
  const { required, providers } = backendRoute(mode);
  const names = required.map((n) => backends.backends.find((b) => b.name === n)?.label || n);
  const what = priors.length ? "원고 본문과 그림, 선행연구 본문이" : "원고 본문과 그림이";
  const text = `${what} 이 PC의 ${names.join(", ")} CLI를 거쳐 ${providers.join(", ")} 서비스로 전송되는 것에 동의합니다.`
    + (priors.length ? " 선행연구 본문도 외부로 전송됩니다." : "");
  if ($("consent-text").textContent !== text) {
    $("consent-text").textContent = text;
    $("consent").checked = false;
  }
}

function renderBackends() {
  const rows = backends.backends;
  $("accounts-line").textContent = rows.every((b) => b.ok) ? `${rows.map((b) => b.label).join(", ")} 연결됨`
    : "CLI " + rows.map((b) => `${b.label} ${b.state}`).join(" · ");
  $("backends").replaceChildren(...backends.backends.map((b) => {
    const item = el("li");
    item.append(el("span", b.label, "who"), el("span", b.state, b.ok ? "ready" : ""));
    if (b.version) item.append(el("span", b.version, "meta"));
    if (!b.ok && b.reason === "not_logged_in") {
      const hint = el("span", "터미널에서 ", "meta");
      hint.append(el("code", b.login), " 실행 후 '다시 확인'");
      item.append(hint);
    }
    return item;
  }));
  renderStart();
}

async function loadBackends(refresh) {
  $("recheck").disabled = true;
  try {
    backends = await api(refresh ? "/api/backends/refresh" : "/api/backends", refresh ? { method: "POST" } : {});
    renderBackends();
  } catch (error) {
    $("accounts-line").textContent = "CLI 연결 상태를 확인하지 못했습니다.";
    $("backends").replaceChildren(el("li", problem(error), "meta"));
    $("accounts-more").open = true;
  } finally {
    $("recheck").disabled = false;
  }
}

const jobStatus = (job) => (job.status === "done" && job.compare?.state === "blocked"
  ? "완료 · 비교 대기" : STATUS[job.status] || job.status);

async function loadJobs() {
  loadUsage().catch(fail);
  const jobs = await api("/api/jobs");
  const rows = jobs.map((job) => {
    const item = el("li");
    const when = new Date(job.created * 1000).toLocaleString("ko-KR");
    item.append(button(job.filename, "h-title", () => openJob(job.id)),
      el("span", `${MODE[job.mode] || MODE.precise} · ${jobStatus(job)} · ${when}`, "meta"));
    return item;
  });
  $("jobs").replaceChildren(...(rows.length ? rows : [el("li", "아직 작업이 없습니다.", "meta")]));
}

// 주소와 화면 ---------------------------------------------------------
// 보는 화면은 주소(#/job/<id>)가 정한다. 새로고침과 뒤로·앞으로 가기가 같은 길을 탄다.
function showHome() {
  show("home");
  loadJobs().catch(fail);
  loadBackends();
}

function missing() {
  clearTimeout(timer);
  current = shown = null;
  history.replaceState(null, "", "#/");  // 뒤로 가기가 잘못된 주소로 돌아오지 않는다
  showHome();
  $("message").textContent = "주소의 작업을 찾지 못해 첫 화면으로 왔습니다. 지워진 작업이거나 주소가 잘못되었습니다.";
}

function watch() {
  const id = current;
  poll().catch((error) => {
    if (id !== current) return;
    if (error.status === 404) return missing();
    $("loading").hidden = true;
    fail(error);
  });
}

function route() {
  clearTimeout(timer);
  current = shown = null;
  request += 1;
  if (!location.hash.startsWith("#/job/")) return showHome();
  const match = /^#\/job\/([0-9a-f]{32})$/.exec(location.hash);
  if (!match) return missing();
  current = match[1];
  show(null);
  watch();
}

const openJob = (id) => {
  if (location.hash === `#/job/${id}`) route();
  else location.hash = `#/job/${id}`;
};

function goHome() {
  if (location.hash === "" || location.hash === "#/") route();
  else location.hash = "#/";
}

function pickFile(file) {
  $("drop-main").textContent = file ? file.name : "PDF를 끌어놓거나 눌러서 선택";
  $("drop").classList.toggle("has-file", Boolean(file));
}

// 선행연구 파일 ---------------------------------------------------------
const fileSize = (bytes) => (bytes < 1_000_000 ? `${Math.max(1, Math.round(bytes / 1000))}KB` : `${(bytes / 1_000_000).toFixed(1)}MB`);

function renderPriors() {
  $("prior-list").replaceChildren(...priors.map((file, i) => {
    const item = el("li");
    const remove = button("빼기", "btn small", () => {
      priors = priors.filter((other) => other !== file);
      $("prior-error").textContent = "";
      renderPriors();
      ($("prior-list").children[i]?.querySelector("button") || $("prior")).focus();
    });
    remove.setAttribute("aria-label", `${file.name} 빼기`);
    item.append(el("span", file.name, "name"), el("span", fileSize(file.size), "meta"), remove);
    return item;
  }));
  $("prior-list").hidden = !priors.length;
  $("prior-note").hidden = !priors.length;
  renderStart();
}

function addPriors(files) {
  const rejected = [];
  for (const file of files) {
    if (priors.some((p) => p.name === file.name && p.size === file.size && p.lastModified === file.lastModified)) continue;
    if (file.size > MAX_BYTES) rejected.push(`${file.name}: 60MB를 넘어 넣지 않았습니다.`);
    else if (priors.length >= MAX_PRIORS) rejected.push(`${file.name}: ${MAX_PRIORS}편까지만 넣을 수 있습니다.`);
    else priors.push(file);
  }
  $("prior-error").textContent = rejected.join(" ");
  renderPriors();
}

// 진행 화면 -----------------------------------------------------------
function duration(seconds) {
  const s = Math.max(0, Math.round(seconds));
  return s < 60 ? `${s}초` : `${Math.floor(s / 60)}분 ${s % 60}초`;
}

function renderProgress(job) {
  const now = Date.now() / 1000;
  const times = job.times || {};
  $("progress-title").textContent = job.filename;
  $("status").textContent = `${MODE[job.mode] || MODE.precise} · ${STATUS[job.status] || job.status}`;
  const spent = (job.spent || 0) + (job.started ? now - job.started : 0);
  $("elapsed").textContent = spent ? duration(spent) : "-";
  $("stages").replaceChildren(...(job.mode === "unified" ? UNIFIED_STAGES : STAGES).filter(([, keys]) => keys[0] in job.stages).map(([label, keys]) => {
    const states = keys.map((k) => job.stages[k]);
    let state = ["failed", "running"].find((s) => states.includes(s));
    if (!state) state = states.every((s) => s === states[0]) ? states[0] : "running";
    const count = keys.length > 1 && state === "running" ? ` (${states.filter((s) => s === "done").length}/${keys.length})` : "";
    const spans = keys.map((k) => times[k]).filter(Boolean);
    const took = spans.length && state !== "pending" && state !== "skipped"
      ? duration(Math.max(...spans.map((t) => t.end || now)) - Math.min(...spans.map((t) => t.start))) : "";
    const item = el("li", undefined, state);
    item.append(el("span", `${label}: ${STATE[state]}${count}`), el("span", took, "time"));
    return item;
  }));
  $("progress-error").hidden = !job.error;
  $("progress-error").textContent = job.error || "";
  $("resume").hidden = !(job.resumable && ["failed", "limit", "interrupted"].includes(job.status));
}

async function poll() {
  const id = current;
  const job = await api(`/api/jobs/${id}`);
  if (id !== current) return;
  if (job.status === "done") {
    if (shown !== id) await showReport(id, job);
    else if (view.comparing) await refreshCompare(id);
    return;
  }
  // 심사가 끝나고 선행연구 비교만 남았으면 보고서를 먼저 보여 주고, 비교는 끝나면 채운다
  if (job.compare && job.stages.finalize === "done") {
    if (shown !== id) await showReport(id, job);
    clearTimeout(timer);
    timer = setTimeout(watch, 1500);
    return;
  }
  if ($("view-progress").hidden) show("progress");
  renderProgress(job);
  if (job.status === "queued" || job.status === "running") {
    clearTimeout(timer);
    timer = setTimeout(watch, 1500);
  }
}

// 결과 화면의 탭 -------------------------------------------------------
function list(texts, empty) {
  if (!texts.length) return el("p", empty, "meta");
  const node = el("ul");
  node.append(...texts.map((t) => el("li", t)));
  return node;
}

function paperUrl(id) {
  if (id.startsWith("doi:")) return "https://doi.org/" + encodeURI(id.slice(4));
  if (id.startsWith("openalex:")) return "https://openalex.org/" + encodeURIComponent(id.slice(9));
  return "";
}

const ORIGIN = { live: "실시간 검색", both: "실시간 검색과 저장된 색인" };

const KCI_NOTICE = "KCI(한국학술지인용색인) 데이터 활용";

// 보이는 문헌에 KCI에서 온 것이 있을 때만 출처를 적는다.
function kciNote(rows) {
  return rows.some((p) => p?.source === "kci") ? [el("p", KCI_NOTICE, "meta")] : [];
}

function papers(rows, empty, showCited) {
  if (!rows.length) return el("p", empty, "meta");
  const ul = el("ul");
  ul.append(...rows.map((p) => {
    const item = el("li");
    const text = [p.title || p.paper_id, p.journal, p.year].filter(Boolean).join(", ");
    const url = paperUrl(p.paper_id);
    if (url) {
      const link = el("a", text);
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      item.append(link);
    } else {
      item.textContent = text;
    }
    if (ORIGIN[p.origin]) item.append(el("span", ` · ${ORIGIN[p.origin]}`, "meta"));
    // 대조는 번역 인용 등을 놓칠 수 있어 찾은 것만 적는다. PDF, DOCX와 같다.
    if (showCited && p.already_cited === true) item.append(el("span", ` · ${CITED.cited}`, "meta"));
    return item;
  }));
  return ul;
}

// 저자가 밝힌 한계 가운데 지금 풀 수 있는 것. 결함이 아니므로 등급을 붙이지 않는다.
function solvable(items) {
  const nodes = [el("h2", "지금 해결할 수 있는 한계")];
  if (!items) return [...nodes, el("p", "이 보고서를 만든 때에는 없던 항목입니다.", "meta")];
  if (!items.length) return [...nodes, el("p", "지금 해결할 수 있다고 판단한 한계가 없습니다.", "meta")];
  nodes.push(el("p", "저자가 스스로 밝힌 한계입니다. 결함 지적이 아니라 투고 전에 줄일 수 있는 것만 골랐습니다.", "meta"));
  items.forEach((x, i) => {
    nodes.push(el("h3", `${i + 1}. ${SOLVABLE[x.kind]}${x.partial ? " (일부 보완)" : ""}`), el("blockquote", `${x.page}쪽: ${x.limitation}`));
    if (x.basis_note) nodes.push(el("p", "풀 수 있다고 보는 근거: " + x.basis_note));
    for (const e of x.basis) nodes.push(el("blockquote", `${e.page}쪽: ${e.quote}`));
    if (x.external_data) nodes.push(el("p", "필요한 외부 자료의 종류: " + x.external_data));
    if (x.conditional) {
      nodes.push(el("p", x.kind === "small_data" ? "조건: 원고 밖의 자료가 필요합니다. 구할 수 있다면 할 수 있습니다."
        : "조건: 필요한 자료를 원고에서 확인하지 못했습니다. 이 자료가 있다면 할 수 있습니다.", "warn"));
    }
    nodes.push(el("p", `방법 (작업량 ${EFFORT[x.effort] || "중간"}): ${x.method}`));
    if (x.example_text) nodes.push(el("p", "한계 절을 고쳐 쓸 예시: " + x.example_text));
    if (x.partial) nodes.push(el("p", "보완해도 남는 한계: " + (x.remaining || "범위를 확인하지 못했습니다.")));
  });
  return nodes;
}

function readingResult(reading) {
  if (!reading) return [el("p", "아직 찾지 않았습니다. LLM을 쓰지 않습니다. 보통 2분 안에 끝나고, 앱을 켠 뒤 처음 찾을 때는 3분쯤 걸릴 수 있습니다.", "meta")];
  const out = [el("p", reading.notice), el("p", reading.scope, "meta")];
  if (reading.message) out.push(el("p", reading.message, "warn"));
  if (reading.found.length) {
    out.push(el("p", "보낸 검색어: " + reading.found.map((f) => `${f.term} (${f.received}편)`).join(", "), "meta"));
  }
  out.push(papers(reading.items, "주제가 가까운 문헌을 찾지 못했습니다."), ...kciNote(reading.items));
  return out;
}

// 저장된 색인에서 찾는 것은 밖으로 나가지 않는다. 실시간 검색은 켜고, 검색어를 확인하고, 동의해야 보낸다.
function readingSection(id, saved) {
  const result = el("div");
  result.append(...readingResult(saved));
  const state = el("p", "", "meta");
  state.setAttribute("role", "status");
  const local = button("저장된 색인에서만 찾기 (밖으로 보내지 않음)", "btn", () => run({ live: false }));
  const label = el("label", undefined, "check");
  const toggle = el("input");
  toggle.type = "checkbox";
  label.append(toggle, el("span", "OpenAlex에서도 실시간으로 찾기"));
  const form = el("form", undefined, "live");
  form.hidden = true;
  const inputs = el("div");
  const agree = el("input");
  agree.type = "checkbox";
  agree.required = true;
  const consent = el("label", undefined, "check");
  consent.append(agree, el("span", "위 검색어를 OpenAlex(외부 서비스)로 보내는 데 동의합니다."));
  const consentRow = el("p");
  consentRow.append(consent);
  const send = el("button", "이 검색어를 보내고 찾기", "btn");
  send.type = "submit";
  form.append(el("p", "아래 검색어가 외부 서비스인 OpenAlex로 나갑니다. 아직 발표하지 않은 원고라면 연구 주제가 밖에 알려질 수 있습니다. "
    + "원고 본문은 보내지 않습니다. 보내고 싶지 않은 검색어는 고치거나 지워 주세요.", "warn"), inputs, consentRow, send);

  async function run(body) {
    local.disabled = send.disabled = true;
    state.textContent = "찾는 중입니다. 처음에는 모델을 읽느라 더 걸립니다.";
    try {
      const reading = await api(`/api/jobs/${id}/reading`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      result.replaceChildren(...readingResult(reading));
      state.textContent = "찾았습니다.";
    } catch (error) {
      state.textContent = problem(error);
    } finally {
      local.disabled = send.disabled = false;
      agree.checked = false;  // 보낼 때마다 다시 동의를 받는다
    }
  }
  toggle.addEventListener("change", async () => {
    form.hidden = !toggle.checked;
    if (!toggle.checked || inputs.childElementCount) return;
    try {
      const data = await api(`/api/jobs/${id}/reading/terms`);
      inputs.replaceChildren(...Array.from({ length: data.max }, (_, i) => {
        const row = el("p");
        const input = el("input");
        input.type = "text";
        input.maxLength = 60;
        input.value = data.terms[i] || "";
        input.setAttribute("aria-label", `검색어 ${i + 1}`);
        input.addEventListener("input", () => { agree.checked = false; });
        const clear = button("지우기", "btn small", () => { input.value = ""; agree.checked = false; input.focus(); });
        clear.setAttribute("aria-label", `검색어 ${i + 1} 지우기`);
        row.append(input, " ", clear);
        return row;
      }));
    } catch (error) {
      state.textContent = problem(error);
    }
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!agree.checked) return;
    run({ live: true, consent: true, terms: [...inputs.querySelectorAll("input")].map((x) => x.value) });
  });
  const option = el("p");
  option.append(label);
  return [el("h2", "읽어 볼 만한 문헌"), result, local, option, form, state];
}

function fold(label, rows) {
  const details = el("details");
  details.append(el("summary", `${label} (${rows.length})`),
    list(rows.map((r) => `${r.claim} / 이유: ${r.reason}${r.quote ? ` / ${r.page}쪽: ${r.quote}` : ""}`), ""));
  return details;
}

// 저자의 선행연구와 비교한 결과. 비교하지 않은 보고서(예전 보고서 포함)에는 아무것도 더하지 않는다.
function compareSection(id, compare) {
  if (!compare) return [];
  const nodes = [el("h2", "선행연구 비교")];
  if (compare.state === "pending") {
    return [...nodes, el("p", "선행연구 비교가 진행 중입니다. 끝나면 여기에 나타납니다.", "meta")];
  }
  if (compare.state === "blocked") {
    const error = el("p", "", "meta");
    error.setAttribute("role", "status");
    const resume = button("비교 이어서 하기", "btn", async () => {
      resume.disabled = true;
      error.textContent = "";
      try {
        await api(`/api/jobs/${id}/resume`, { method: "POST" });
        if (current === id) openJob(id);
      } catch (failure) {
        error.textContent = problem(failure);
        resume.disabled = false;
      }
    });
    const row = el("p");
    row.append(resume);
    return [...nodes, el("p", compare.message || "선행연구 비교가 끝나지 않았습니다.", "warn"), row, error];
  }
  const result = compare.result;
  if (!result) return [...nodes, el("p", compare.message || "비교 결과가 없습니다.", "warn")];
  const ok = result.status === "ok";
  if (!ok) nodes.push(el("p", result.message || compare.message || "선행연구를 비교하지 못했습니다.", "warn"));
  if (result.skipped.length) {
    nodes.push(el("h3", "읽지 못한 파일"), list(result.skipped.map((s) => `${s.file}: ${s.reason}`), ""));
  }
  for (const warning of result.warnings) nodes.push(el("p", warning, "meta"));
  if (result.removed.length) nodes.push(el("p", `인용문 확인에서 뺀 항목 ${result.removed.length}개`, "meta"));
  if (ok) {
    nodes.push(el("p", "보낸 조각에 없다는 이유로 선행연구가 하지 않았다는 뜻은 아닙니다. "
      + "인용문이 양쪽에 있는지만 확인했고 비교 해석은 확인하지 않았습니다.", "meta"));
  }
  for (const paper of result.papers) nodes.push(...comparedPaper(id, paper, ok));
  return nodes;
}

function comparedPaper(id, paper, ok) {
  // 설명 글이 논문을 P1처럼 부르므로 제목에 같은 이름을 붙인다
  const nodes = [el("h3", `${paper.id} · ${paper.file}`), el("p", CITED[paper.cited] || CITED.unknown, "meta")];
  if (paper.chunks_sent > 0 && paper.chunks_sent < paper.chunks_total) {
    nodes.push(el("p", `전체 조각 ${paper.chunks_total}개 중 ${paper.chunks_sent}개를 보냈습니다. `
      + `빠진 조각이 있는 쪽: ${paper.omitted.map((o) => o.page).join(", ")}쪽`, "meta"));
  }
  if (paper.hidden_pages.length) {
    nodes.push(el("p", `눈에 보이지 않는 글자가 있는 쪽: ${paper.hidden_pages.join(", ")}쪽`, "warn"));
  }
  for (const warning of paper.warnings) nodes.push(el("p", warning, "meta"));
  if (!ok) return nodes;
  if (!paper.items.length) return [...nodes, el("p", "인용문을 확인한 항목이 없습니다.", "meta")];
  for (const [kind, label] of Object.entries(COMPARE_KINDS)) {
    const items = paper.items.filter((item) => item.kind === kind);
    if (!items.length) continue;
    nodes.push(el("h4", label));
    for (const item of items) {
      const box = el("div", undefined, "compare-item");
      const mine = el("a", undefined, "quote-btn");
      mine.href = `/api/jobs/${id}/pdf#page=${Number(item.manuscript.page)}`;
      mine.target = "_blank";
      mine.rel = "noopener";
      mine.append(el("span", `원고 ${item.manuscript.page}쪽`, "cite"), el("span", item.manuscript.quote));
      const theirs = el("div", undefined, "prior-quote");
      theirs.append(el("span", `${paper.file} ${item.prior.page}쪽`, "source"), el("span", item.prior.quote));
      box.append(el("p", item.text), mine, theirs);
      nodes.push(box);
    }
  }
  return nodes;
}

// 통합 검토가 고른 전문가와 이유. 실패한 전문가는 '확인하지 못한 것'에 적힌다.
function routing(rows) {
  if (!rows) return [];
  const title = el("h3", "추가로 고른 전문가");
  if (!rows.length) return [title, el("p", "추가 전문가를 고르지 않았습니다. 기본 심사와 검증만 했습니다.")];
  return [title, list(rows.map((r) => `${EXPERTS[r.expert] || r.expert} 전문가: ${r.reasons.join(" / ")}`), "")];
}

function renderPanels(data) {
  const { report } = data;
  const overall = [el("h2", "총평"), el("p", report.overall)];
  if (report.strengths.length) overall.push(el("h3", "강점"), list(report.strengths, ""));
  overall.push(...routing(report.routing));
  if (report.models?.length) {
    overall.push(el("h3", "단계별 사용 모델"),
      list(report.models.map((m) => `${m.label}: ${m.cli_label} ${m.model} (추론 강도 ${m.effort})`), ""));
  }
  $("panel-overall").replaceChildren(...overall);

  $("panel-solvable").replaceChildren(...solvable(report.solvable_limitations));

  const literature = compareSection(view.id, data.compare);
  if (report.mode !== "quick") {
    const missing = report.literature.filter((p) => !p.already_cited);
    literature.push(el("h2", "빠졌을 수 있는 문헌"), el("p", report.literature_scope, "meta"),
      papers(missing, "제시할 문헌이 없습니다."), ...kciNote(missing));
  }
  const related = report.related_literature;
  if (related) {
    literature.push(el("h2", "색인에서 찾은 관련 문헌"));
    if (related.notice) literature.push(el("p", related.notice, "meta"));
    if (related.scope) literature.push(el("p", related.scope, "meta"));
    if (related.message) literature.push(el("p", related.message, "warn"));
    // 검색에 실패한 것과 찾은 문헌이 없는 것은 다르다.
    if (related.items.length || !related.message) literature.push(papers(related.items, "제시할 문헌이 없습니다.", true), ...kciNote(related.items));
  }
  literature.push(...readingSection(view.id, data.reading));
  $("panel-literature").replaceChildren(...literature);

  const questions = report.reviewer_questions.flatMap((q) =>
    [el("h3", q.question), ...(q.answer_hint ? [el("p", "답변 준비: " + q.answer_hint)] : [])]);
  $("panel-questions").replaceChildren(el("h2", "심사위원이 물을 질문과 답변 준비"),
    ...(questions.length ? questions : [el("p", "정리된 질문이 없습니다.", "meta")]));

  const unchecked = [el("h2", "확인하지 못한 것"), list(report.not_checked, "따로 적을 것이 없습니다.")];
  if (report.removed.length) unchecked.push(fold("검증에서 뺀 지적", report.removed));
  if (report.field_norm_notes.length) unchecked.push(fold("분야 관행으로 보아 참고로만 남긴 것", report.field_norm_notes));
  $("panel-unchecked").replaceChildren(...unchecked);
}

function selectTab(name, focus) {
  for (const tab of TABS) {
    const node = $("tab-" + tab);
    node.setAttribute("aria-selected", String(tab === name));
    node.tabIndex = tab === name ? 0 : -1;
    $("panel-" + tab).hidden = tab !== name;
  }
  if (focus) $("tab-" + name).focus({ preventScroll: true });
}

// 지적 목록과 상세 ------------------------------------------------------
const severityOf = (f) => (f.severity in SEVERITY ? f.severity : "minor");

function judged() {
  const done = view.findings.filter((f) => view.feedback[f.id]).length;
  $("judged").textContent = `내 판정 ${done} / ${view.findings.length}`;
}

function renderFilter() {
  const counts = { "": view.findings.length, major: 0, minor: 0, verify: 0 };
  for (const f of view.findings) counts[severityOf(f)] += 1;
  $("filter").replaceChildren(...Object.entries(counts).map(([key, n]) => {
    const label = el("label");
    const input = el("input");
    input.type = "radio";
    input.name = "severity";
    input.value = key;
    input.checked = view.filter === key;
    input.addEventListener("change", () => { view.filter = key; renderList(); });
    label.append(input, el("span", `${SEVERITY[key] || "전체"} ${n}`));
    return label;
  }));
}

function firstPage(f) {
  return f.evidence[0]?.page || f.figure_evidence?.[0]?.page || 0;
}

function renderList() {
  const visible = view.findings.filter((f) => !view.filter || severityOf(f) === view.filter);
  const group = (title, rows) => {
    if (!rows.length) return [];
    const ul = el("ul");
    ul.append(...rows.map((f) => {
      const item = el("li");
      const node = button(undefined, "it", () => select(f, true));
      node.dataset.id = f.id;
      if (view.selected === f.id) node.setAttribute("aria-current", "true");
      const head = el("span", undefined, "it-head");
      head.append(el("b", f.id), el("span", SEVERITY[severityOf(f)], "sev sev-" + severityOf(f)));
      if (firstPage(f)) head.append(el("span", `${firstPage(f)}쪽`));
      const verdict = view.feedback[f.id];
      if (verdict) head.append(el("span", VERDICT[verdict], "chip " + verdict));
      node.append(head, el("span", f.title, "it-text"));
      item.append(node);
      return item;
    }));
    return [el("h2", title), ul];
  };
  const rows = [
    ...group("투고 전 꼭 고칠 것", visible.filter((f) => view.top.includes(f.id))),
    ...group("나머지 지적", visible.filter((f) => !view.top.includes(f.id))),
  ];
  $("finding-list").replaceChildren(...(rows.length ? rows : [el("p", "해당하는 지적이 없습니다.", "empty")]));
}

function renderDetail(f) {
  const head = el("p", undefined, "meta");
  head.append(el("b", f.id + " "), el("span", SEVERITY[severityOf(f)], "sev sev-" + severityOf(f)));
  const title = el("h2", f.title);
  title.tabIndex = -1;
  const nodes = [head, title];
  if (f.claim.replace(/\.$/, "") !== f.title) nodes.push(el("p", f.claim));
  if (f.why_it_matters) nodes.push(el("p", "왜 중요한가: " + f.why_it_matters));
  if (f.evidence.length) nodes.push(el("h3", "원고의 근거 (누르면 그 쪽을 봅니다)"));
  for (const e of f.evidence) {
    const quote = button(undefined, "quote-btn", () => goTo(e.page));
    quote.append(el("span", `${e.page}쪽`, "cite"), el("span", e.quote));
    nodes.push(quote);
  }
  if (f.figure_evidence?.length) nodes.push(el("h3", "그림의 근거 (누르면 그 쪽을 봅니다)"));
  for (const e of f.figure_evidence || []) {
    const item = button(undefined, "quote-btn", () => {
      request += 1;  // 늦게 오는 인용문 강조 응답이 쪽을 되돌리지 않게 한다
      rects = [];
      goTo(e.page);
      $("highlight-note").textContent = `그림에서 읽은 근거입니다. 글자 강조 없이 ${e.page}쪽을 보여 줍니다.`;
    });
    const name = e.figure ? `그림 ${e.figure}` : "그림";
    item.append(el("span", `${e.page}쪽 ${name}${e.precision === "exact" ? "" : " (눈대중)"}`, "cite"), el("span", e.reading));
    nodes.push(item);
  }
  if (f.fix.action) {
    const { intro, steps } = view.fixSteps[f.id] || { intro: f.fix.action, steps: [] };
    nodes.push(el("h3", `고치는 방법 (작업량 ${EFFORT[f.fix.effort] || "중간"})`));
    if (intro) nodes.push(el("p", intro));
    if (steps.length) {
      const ol = el("ol");
      ol.append(...steps.map((s) => el("li", s)));
      nodes.push(ol);
    }
  }
  if (f.fix.example_text) nodes.push(el("h3", "수정 예시"), el("p", f.fix.example_text, "proposal"));
  if (f.fix.example_note) nodes.push(el("p", "예시의 수치: " + f.fix.example_note, "meta"));
  if (f.contradicts_limitation) {
    nodes.push(el("p", "저자가 밝힌 한계와 결론이 서로 어긋난다는 지적입니다. 한계 문장과 단정한 문장을 차례로 인용했습니다.", "meta"));
  }
  for (const x of f.literature) {
    nodes.push(el("p", `관련 문헌: ${view.titles.get(x.paper_id) || x.paper_id}${x.relation ? " (" + x.relation + ")" : ""}`, "meta"));
  }
  nodes.push(...kciNote(f.literature.map((x) => ({ source: view.sources.get(x.paper_id) }))));
  nodes.push(verdictButtons(f));
  $("detail").replaceChildren(...nodes);
}

function verdictButtons(f) {
  const group = el("div", undefined, "verdicts");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", `${f.id} 평가`);
  const mine = view;
  const buttons = Object.entries(VERDICT).map(([verdict, label]) => {
    const node = button(label, "btn", async () => {
      try {
        await api(`/api/jobs/${mine.id}/feedback`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ finding_id: f.id, verdict }),
        });
      } catch (error) {
        fail(error);
        return;
      }
      mine.feedback[f.id] = verdict;
      for (const other of buttons) other.setAttribute("aria-pressed", String(other === node));
      if (view !== mine) return;
      judged();
      renderList();
    });
    node.setAttribute("aria-pressed", String(view.feedback[f.id] === verdict));
    return node;
  });
  group.append(...buttons);
  return group;
}

function headerHeight() {
  return document.querySelector(".appbar").offsetHeight + document.querySelector(".tabs-wrap").offsetHeight;
}

// 좁은 화면에서는 목록과 상세를 번갈아 보인다. 초점을 옮길 때 화면이 따라 움직이면
// "목록으로" 버튼이 고정된 탭 뒤로 가려지므로, 초점은 움직임 없이 옮기고 위치는 직접 맞춘다.
function openDetail() {
  const split = $("panel-findings");
  if (narrow.matches && split.dataset.pane === "list") listScroll = window.scrollY;
  split.dataset.pane = "detail";
  if (!narrow.matches) return;
  $("detail").querySelector("h2")?.focus({ preventScroll: true });
  window.scrollTo(0, split.getBoundingClientRect().top + window.scrollY - headerHeight());
}

function backToList() {
  $("panel-findings").dataset.pane = "list";
  window.scrollTo(0, listScroll);
  $("finding-list").querySelector('[aria-current="true"]')?.focus({ preventScroll: true });
}

function goTo(number) {
  showPage(number);
  if (narrow.matches) window.scrollTo(0, $("viewer").getBoundingClientRect().top + window.scrollY - headerHeight());
}

async function select(f, open) {
  view.selected = f.id;
  for (const node of $("finding-list").querySelectorAll(".it")) {
    if (node.dataset.id === f.id) node.setAttribute("aria-current", "true");
    else node.removeAttribute("aria-current");
  }
  renderDetail(f);
  if (open) openDetail();
  const mine = ++request;
  rects = [];
  showPage(firstPage(f) || 1);
  if (!f.evidence.length && f.figure_evidence?.length) {
    drawMarks();
    $("highlight-note").textContent = `${f.id}의 근거는 그림입니다. 글자 강조 없이 ${firstPage(f)}쪽을 보여 줍니다.`;
    return;
  }
  $("highlight-note").textContent = "인용문 위치를 찾는 중입니다.";
  try {
    const data = await api(`/api/jobs/${view.id}/highlights/${encodeURIComponent(f.id)}`);
    if (mine !== request) return;
    rects = data.rects;
  } catch (error) {
    if (mine === request) $("highlight-note").textContent = problem(error);
    return;
  }
  if (rects.length) showPage(rects[0].page);
  $("highlight-note").textContent = rects.length
    ? `${f.id}의 인용문을 강조했습니다 (${[...new Set(rects.map((r) => r.page))].join(", ")}쪽).`
    : `${f.id}의 인용문 위치를 찾지 못했습니다. 쪽만 보여 줍니다.`;
}

function shareQuery() {
  const brief = document.querySelector("input[name=share-size]:checked").value === "brief";
  return `brief=${brief}&keep_wrong=${!$("share-drop-wrong").checked}`;
}

const SHARE_BUTTON = { pdf: "share-pdf", docx: "share-docx" };
let format = "pdf";   // 설정 칸이 만들 파일 형식

function updateShare() {
  if (!view) return;
  const open = !$("share-options").hidden;
  for (const [key, id] of Object.entries(SHARE_BUTTON)) $(id).setAttribute("aria-expanded", String(open && format === key));
  const pdf = format === "pdf";
  $("share-legend").textContent = pdf ? "PDF 공유 설정" : "DOCX 설정";
  $("share-manuscript-row").hidden = !pdf;
  $("share-manuscript").disabled = !view.canPrint;
  if (!pdf || !view.canPrint) $("share-manuscript").checked = false;
  $("share-download").textContent = pdf && !view.canPrint ? "인쇄용 화면 열기" : "내려받기";
  $("share-note").textContent = !pdf ? ""
    : !view.canPrint ? "이 PC에서 Edge나 Chrome을 찾지 못했습니다. 인쇄용 화면에서 'PDF로 저장'해 주세요. 원고는 함께 넣을 수 없습니다."
      : $("share-manuscript").checked ? "원고 전체가 파일에 들어갑니다. 받는 사람이 원고를 모두 볼 수 있습니다." : "";
}

function toggleShare(next) {
  const panel = $("share-options");
  if (panel.disabled) return;  // 만드는 중에는 그대로 둔다
  panel.hidden = !panel.hidden && format === next;
  format = next;
  updateShare();
}

async function download() {
  const mine = view;
  const pdf = format === "pdf";
  const base = `/api/jobs/${mine.id}`;
  if (pdf && !mine.canPrint) {
    window.open(`${base}/share/print?${shareQuery()}`, "_blank", "noopener");
    return;
  }
  const url = pdf ? `${base}/share/pdf?${shareQuery()}&manuscript=${$("share-manuscript").checked}` : `${base}/docx?${shareQuery()}`;
  $("share-options").disabled = true;
  $("share-note").textContent = "파일을 만드는 중입니다.";
  let note = "내려받았습니다.";
  try {
    const response = await fetch(url, { method: pdf ? "POST" : "GET", headers: { "X-Paper-Agent": "1" } });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || "파일을 만들지 못했습니다.");
    const named = /filename\*=UTF-8''([^;]+)/.exec(response.headers.get("content-disposition") || "");
    const link = el("a");
    link.href = URL.createObjectURL(await response.blob());
    link.download = named ? decodeURIComponent(named[1]) : `report.${format}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  } catch (error) {
    note = problem(error);
  }
  if (view !== mine) return;  // 그사이 다른 보고서를 열었다
  $("share-options").disabled = false;
  $("share-note").textContent = note;
  if (document.activeElement === document.body) $("share-download").focus({ preventScroll: true });
}

for (const [key, id] of Object.entries(SHARE_BUTTON)) $(id).addEventListener("click", () => toggleShare(key));
$("share-download").addEventListener("click", download);
$("share-options").addEventListener("change", updateShare);

// 비교 상태를 결과 위쪽에 알린다. 끝나지 않았으면 poll이 다시 묻는다.
function showCompare(data) {
  view.comparing = data.compare?.state === "pending";
  $("compare-warning")?.remove();
  const text = { pending: "선행연구 비교가 진행 중입니다. 끝나면 '문헌' 탭에 나타납니다.",
    blocked: "선행연구 비교가 끝나지 않았습니다. '문헌' 탭에서 이어서 할 수 있습니다." }[data.compare?.state];
  if (!text) return;
  const note = el("p", text, "warn");
  note.id = "compare-warning";
  $("result-warnings").append(note);
}

async function refreshCompare(id) {
  const data = await api(`/api/jobs/${id}/report`);
  if (shown !== id) return;
  showCompare(data);
  renderPanels(data);
}

async function showReport(id, job) {
  const data = await api(`/api/jobs/${id}/report`);
  if (id !== current) return;
  shown = id;
  const report = data.report;
  view = {
    id, canPrint: data.pdf, fixSteps: data.fix_steps, pages: data.pages, findings: report.findings, top: data.must_fix, feedback: { ...data.feedback }, filter: "", selected: null,
    titles: new Map(report.literature.map((p) => [p.paper_id, p.title || p.paper_id])),
    sources: new Map(report.literature.map((p) => [p.paper_id, p.source])),
  };
  $("result-name").textContent = report.title || "원고 검토 보고서";
  $("result-meta").textContent = [job.filename, MODE[report.mode] && "검토 방식: " + MODE[report.mode]].filter(Boolean).join(" · ");
  $("share-options").hidden = true;  // 설정 칸은 접고, 원고 첨부는 보고서마다 새로 고른다
  $("share-options").disabled = false;
  $("share-manuscript").checked = false;
  updateShare();
  $("pdf-link").href = `/api/jobs/${id}/pdf`;
  const warnings = [];
  if (!report.norms_verified) {
    warnings.push(el("p", "분야 관행 표는 전문가 검토 전 초안입니다. 관행에 기댄 판단은 직접 확인해 주세요.", "warn"));
  }
  if (report.hidden_text.length) {
    warnings.push(el("p", "PDF에서 눈에 보이지 않는 글자를 발견했습니다. 분석에서는 뺐지만 파일을 직접 확인해 주세요. "
      + report.hidden_text.map((h) => `${h.page}쪽 ${h.reason} ${h.count}자`).join(", "), "warn"));
  }
  $("result-warnings").replaceChildren(...warnings);
  showCompare(data);
  renderPanels(data);
  $("count-findings").textContent = String(report.findings.length);
  judged();
  renderFilter();
  renderList();
  $("detail").replaceChildren(el("p", "왼쪽 목록에서 지적을 고르세요.", "empty"));
  $("panel-findings").dataset.pane = "list";
  selectTab("findings");
  show("result");
  rects = [];
  request += 1;
  $("highlight-note").textContent = "지적을 누르면 인용문이 있는 쪽을 보여 줍니다.";
  showPage(1);
  const first = report.findings.find((f) => data.must_fix.includes(f.id)) || report.findings[0];
  if (first && !narrow.matches) select(first, false);
}

// 원고 쪽 -------------------------------------------------------------
function showPage(number) {
  page = Math.max(1, number);
  $("page").src = `/api/jobs/${shown}/page/${page}`;
  $("page").alt = `원고 ${page}쪽`;
  $("page-label").textContent = `${page}쪽`;
  $("prev").disabled = page === 1;
  $("next").disabled = Boolean(view?.pages) && page >= view.pages;
  drawMarks();
}

function drawMarks() {
  $("marks").replaceChildren(...rects.filter((r) => r.page === page).map((r) => {
    const mark = el("div");
    mark.style.left = `${r.x * 100}%`;
    mark.style.top = `${r.y * 100}%`;
    mark.style.width = `${r.w * 100}%`;
    mark.style.height = `${r.h * 100}%`;
    return mark;
  }));
}

// 이벤트 --------------------------------------------------------------
$("upload").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("message").textContent = "";
  const file = $("file").files[0];
  if (!file) return fail(new Error("PDF 파일을 골라 주세요."));
  if (!$("consent").checked) return fail(new Error("원고를 외부로 보내는 데 동의해야 검토를 시작할 수 있습니다."));
  if (file.size > MAX_BYTES) return fail(new Error("파일이 60MB를 넘습니다."));
  const extra = [...priors];  // 올리는 동안 목록이 바뀌어도 이번 요청은 그대로 보낸다
  const mode = newMode();
  // 연결 상태를 모르면 원고와 선행연구가 어디로 가는지 동의 문구에 적을 수 없다(정밀 검토, 선행연구).
  if ((extra.length || mode === "precise") && !backends) return fail(new Error("CLI 연결을 확인한 뒤 시작해 주세요."));
  starting = true;
  renderStart();
  try {
    let where = backends ? `&providers=${encodeURIComponent(backendRoute(mode).providers.join(","))}` : "";
    const headers = { "Content-Type": "application/pdf", "X-Filename": encodeURIComponent(file.name) };
    let body = file;
    if (extra.length) {
      where += `&prior=${extra.length}&prior_consent=true`;
      headers["X-Sizes"] = [file, ...extra].map((f) => f.size).join(",");
      headers["X-Prior-Names"] = extra.map((f) => encodeURIComponent(f.name)).join(",");
      body = new Blob([file, ...extra]);
    }
    const job = await api(`/api/jobs?consent=true&mode=${mode}${where}`, { method: "POST", headers, body });
    $("upload").reset();
    pickFile(null);
    priors = [];
    $("prior-error").textContent = "";
    renderPriors();
    openJob(job.id);
  } catch (error) {
    fail(error);
  } finally {
    starting = false;
    renderStart();
  }
});
$("recheck").addEventListener("click", () => loadBackends(true));
for (const radio of document.querySelectorAll("input[name=mode]")) {
  radio.addEventListener("change", () => {
    $("consent").checked = false;
    renderStart();
  });
}
$("file").addEventListener("change", () => pickFile($("file").files[0]));
$("prior").addEventListener("change", () => {
  const files = [...$("prior").files];
  $("prior").value = "";  // 뺀 파일을 다시 골라도 change가 일어나게 한다
  addPriors(files);
});
for (const type of ["dragenter", "dragover"]) {
  $("drop").addEventListener(type, (event) => { event.preventDefault(); $("drop").classList.add("over"); });
}
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (event) => {
  event.preventDefault();
  $("drop").classList.remove("over");
  if (!event.dataTransfer.files.length) return;
  $("file").files = event.dataTransfer.files;
  pickFile($("file").files[0]);
});
// 칸 밖에 놓은 파일을 브라우저가 열어 화면을 잃지 않게 한다.
window.addEventListener("dragover", (event) => event.preventDefault());
window.addEventListener("drop", (event) => event.preventDefault());

$("resume").addEventListener("click", async () => {
  try {
    await api(`/api/jobs/${current}/resume`, { method: "POST" });
    openJob(current);
  } catch (error) {
    fail(error);
  }
});
for (const id of ["home", "new-review", "progress-back"]) $(id).addEventListener("click", goHome);
TABS.forEach((name, i) => {
  $("tab-" + name).addEventListener("click", () => selectTab(name));
  $("tab-" + name).addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    selectTab(TABS[(i + step + TABS.length) % TABS.length], true);
  });
});
$("back-to-list").addEventListener("click", backToList);
$("prev").addEventListener("click", () => showPage(page - 1));
$("next").addEventListener("click", () => showPage(page + 1));
// 마지막 쪽을 넘기면 서버가 404를 주므로 되돌린다.
$("page").addEventListener("error", () => {
  if (page > 1) {
    showPage(page - 1);
    $("next").disabled = true;
  }
});
window.addEventListener("hashchange", route);
// 건너뛰기 링크가 작업 주소를 덮어쓰지 않게 한다.
document.querySelector(".skip").addEventListener("click", (event) => {
  event.preventDefault();
  $("main").focus();
});
route();
