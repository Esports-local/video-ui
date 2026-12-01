// 컷 탭: segments 단계의 장면 전환을 원본 영상으로 확인한다 (templates/web/_cuts.html).
//
// 구성: 플레이어 + 시간축 타임라인(장면 종류 색, 전환 표시, 재생 위치) + 선택한 전환 하나의 검수·수정 칸.
// 전환 목록·앞뒤 프레임 줄은 12-01 뺐다 (전환은 타임라인과 영상으로 본다). 이동은 자동 재생하지 않고 재생은 스페이스로, 배속은 s.
// 거르기(미검수·불통·고친 것)는 ←/→ 로 옮겨 갈 전환을 고르고, 안 맞는 전환은 타임라인에서 흐리게 한다.
// 보기 모드(기본)는 재생·이동만 한다. 수정 모드(q 로 켜고 끔)에서만 검수·수정·추가·지우기·반영 버튼과 키(1 2 0 m k x a d)가 동작한다 (localStorage 에 기억).
// d 지우기: 재생 위치 0.5초 안에 추가한 전환이 있으면 그것을 지우고, 아니면 선택한 전환을 "전환 아님"으로 (x 는 켜고 끄기).
// 수정(fix)은 통과·불통과 따로 저장된다: 재생 위치로 옮기기(m), 종류(k), 전환 아님(x), 재생 위치에 추가(a).
// 고친 컷은 "숏폼에 반영"(context · shorts 다시 실행)을 눌러야 숏폼 후보에 들어간다.
(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("cuts-data").textContent);
  const studio = document.getElementById("cutstudio");
  const segs = data.segments || [];
  const trans = data.transitions || [];
  const added = data.added || [];          // 사람이 추가한 전환 {id, start_sec, end_sec, kind}
  const KINDS = ["cut", "dissolve", "wipe"];
  const KIND_KO = { cut: "컷", dissolve: "디졸브", wipe: "와이프" };
  const pos = (tr) => (tr.fix && !tr.fix.removed ? tr.fix : tr);   // 고쳤으면 고친 시각·종류
  if (!data.range) {  // 장면이 없거나 길이가 0
    studio.querySelectorAll(".cut-stage, .cut-timeline").forEach((el) => { el.hidden = true; });
    return;
  }
  const [R0, R1] = data.range;
  const labels = data.labels || {};
  const player = document.getElementById("cut-player");
  const selBox = document.getElementById("cut-sel");
  const selBody = document.getElementById("cut-sel-body");
  const selEl = (name) => document.getElementById(`cut-sel-${name}`);
  const tl = document.getElementById("cut-tl");
  const track = document.getElementById("cut-track");
  const ruler = document.getElementById("cut-ruler");
  const head = document.getElementById("cut-playhead");
  const clock = document.getElementById("cut-clock");
  const nowLabel = document.getElementById("cut-now");
  const btn = (act) => studio.querySelector(`[data-act="${act}"]`);

  const RATES = [1, 2, 4, 8];
  const FRAME = 1 / 30;     // 한 프레임 이동 (중계 영상 29.97~30fps)
  const LEAD = 2;           // 컷으로 갈 때 컷 몇 초 앞에 둘지, 앞뒤 재생 길이
  let rateIdx = 0;
  let view = [R0, R1];      // 타임라인에 보이는 구간 (원본 초)
  let sel = -1;             // 선택한 전환 번호 (trans 인덱스)
  let stopAt = null;        // 앞뒤 재생: 이 시각에 멈춘다
  let now = R0;
  let filter = "";          // "" · unchecked · fail · fixed
  let editing = false;      // 수정 모드
  try { editing = localStorage.getItem("cuts-edit") === "1"; } catch (e) { /* 저장소를 못 쓰면 보기 모드 */ }
  const matches = (tr) => (filter === "unchecked" ? !tr.verdict : filter === "fail" ? tr.verdict === "fail"
    : filter === "fixed" ? !!tr.fix : true);

  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const mmss = (s) => {
    const m = Math.floor(s / 60);
    return `${m}:${(s - m * 60).toFixed(1).padStart(4, "0")}`;
  };
  const kindLabel = (k) => labels[k] || "모름";
  const kindClass = (k) => `k-${k || "unknown"}`;
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const segAt = (t) => segs.find((s) => t >= s.start_sec && t < s.end_sec) || null;

  // ------------------------------------------------------------ 타임라인
  const pct = (t) => ((t - view[0]) / (view[1] - view[0])) * 100;

  function tickStep(span) {
    for (const s of [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200]) if (span / s <= 12) return s;
    return 1800;
  }

  function renderTimeline() {
    const [a, b] = view;
    const step = tickStep(b - a);
    let html = "";
    for (let t = Math.ceil(a / step) * step; t <= b; t += step) {
      html += `<span class="tl-tick" style="left:${pct(t)}%">${mmss(t).replace(/\.0$/, "")}</span>`;
    }
    ruler.innerHTML = html;
    html = "";
    for (const s of segs) {
      if (s.end_sec < a || s.start_sec > b) continue;
      const l = pct(Math.max(s.start_sec, a));
      const w = pct(Math.min(s.end_sec, b)) - l;
      html += `<div class="tl-seg ${kindClass(s.kind)}" style="left:${l}%;width:${w}%" `
        + `title="${esc(kindLabel(s.kind))} ${mmss(s.start_sec)}~${mmss(s.end_sec)}"></div>`;
    }
    trans.forEach((tr, i) => {
      const p = pos(tr);
      if (Math.max(p.end_sec, tr.end_sec) < a || Math.min(p.start_sec, tr.start_sec) > b) return;
      const moved = tr.fix && !tr.fix.removed && Math.abs(p.start_sec - tr.start_sec) > 0.01;
      if (moved) html += `<div class="tl-cut tl-orig" style="left:${pct(tr.start_sec)}%" title="#${tr.id} 원래 ${mmss(tr.start_sec)}"></div>`;
      const l = pct(p.start_sec);
      const w = Math.max(0, pct(p.end_sec) - l);
      const cls = `is-${esc(p.kind)}${tr.verdict === "fail" ? " v-fail" : ""}${tr.fix ? (tr.fix.removed ? " is-removed" : " is-fixed") : ""}${matches(tr) ? "" : " is-dim"}`;
      html += `<div class="tl-cut ${cls}${i === sel ? " is-sel" : ""}" data-i="${i}" `
        + `style="left:${l}%;width:${w}%" title="#${tr.id} ${esc(p.kind)} ${mmss(p.start_sec)}${tr.fix ? " (고침)" : ""}"></div>`;
    });
    added.forEach((ad) => {
      if (ad.end_sec < a || ad.start_sec > b) return;
      const l = pct(ad.start_sec);
      html += `<div class="tl-cut is-added is-${esc(ad.kind)}" style="left:${l}%;width:${Math.max(0, pct(ad.end_sec) - l)}%" `
        + `title="추가한 전환 ${esc(KIND_KO[ad.kind] || ad.kind)} ${mmss(ad.start_sec)}"></div>`;
    });
    track.innerHTML = html;
    renderHead();
  }

  function renderHead() {
    const inView = now >= view[0] && now <= view[1];
    head.hidden = !inView;
    if (inView) head.style.left = `${pct(now)}%`;
  }

  function setView(a, b) {
    const span = clamp(b - a, Math.min(2, R1 - R0), R1 - R0);
    a = clamp(a, R0, R1 - span);
    view = [a, a + span];
    renderTimeline();
  }

  function showInView(t) {
    if (t < view[0] || t > view[1]) {
      const span = view[1] - view[0];
      setView(t - span / 2, t + span / 2);
    }
  }

  tl.addEventListener("click", (e) => {
    const cut = e.target.closest(".tl-cut");
    if (cut) return select(Number(cut.dataset.i));
    const r = tl.getBoundingClientRect();
    seek(view[0] + ((e.clientX - r.left) / r.width) * (view[1] - view[0]));
  });

  tl.addEventListener("wheel", (e) => {
    const span = view[1] - view[0];
    const r = tl.getBoundingClientRect();
    if (e.ctrlKey || e.metaKey) {           // 확대·축소: 커서 위치를 고정
      e.preventDefault();
      const at = view[0] + ((e.clientX - r.left) / r.width) * span;
      const next = span * (e.deltaY < 0 ? 1 / 1.3 : 1.3);
      const rel = (at - view[0]) / span;
      setView(at - rel * next, at - rel * next + next);
    } else if (span < R1 - R0 - 0.01) {     // 확대한 상태에서만 휠로 좌우 이동 (아니면 페이지 스크롤)
      e.preventDefault();
      const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      setView(view[0] + (d / r.width) * span, view[1] + (d / r.width) * span);
    }
  }, { passive: false });

  studio.querySelectorAll("[data-zoom]").forEach((b) => b.addEventListener("click", () => {
    const span = Number(b.dataset.zoom);
    if (!span) setView(R0, R1);
    else setView(now - span / 2, now + span / 2);
    b.blur();  // 버튼에 포커스가 남으면 키 단축키가 버튼 쪽으로 간다
  }));

  // ------------------------------------------------------------ 선택한 전환
  function renderSel() {
    selEl("empty").hidden = sel >= 0;
    selBody.hidden = sel < 0;
    if (sel < 0) { selEl("pos").textContent = ""; return; }
    const tr = trans[sel];
    // 다음 장면은 전환 번호로 (구간이 겹칠 수 있어 시각으로 찾지 않는다). 번호가 없는 옛 결과만 시각으로
    const after = segs.find((s) => s.transition_in === tr.id) || segAt(tr.end_sec + 0.01);
    selEl("pos").textContent = `${sel + 1} / ${trans.length}`;
    selEl("id").textContent = `#${tr.id}`;
    selEl("clock").textContent = mmss(tr.start_sec);
    const k = selEl("kind");   // 원래 종류 (고친 종류는 고침 칩에)
    k.className = `kchip is-${tr.kind}`;
    selEl("black").hidden = !tr.black;
    const dur = tr.end_sec - tr.start_sec;
    k.textContent = `${KIND_KO[tr.kind] || tr.kind}${dur > 0.05 ? ` ${dur.toFixed(1)}초` : ""}`;
    selEl("scene").textContent = after ? `→ ${kindLabel(after.kind)}${after.game_start ? ` · 경기 ${after.game_start}` : ""}` : "";
    const fx = selEl("fix");
    fx.textContent = fixText(tr.fix);
    fx.hidden = !tr.fix;
    selBox.querySelector('[data-edit="clear"]').hidden = !tr.fix;
    selBox.querySelectorAll(".vbtn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.verdict === tr.verdict)));
    selBox.classList.toggle("is-pass", tr.verdict === "pass");
    selBox.classList.toggle("is-fail", tr.verdict === "fail");
  }

  function select(i, { move = true } = {}) {
    if (!trans.length) return;
    sel = clamp(i, 0, trans.length - 1);
    renderSel();
    const tr = trans[sel];
    showInView(tr.start_sec);
    renderTimeline();
    if (move) {
      stopAt = null;
      if (player) player.pause();
      seek(tr.start_sec - LEAD);
    }
  }

  // 다음·이전 전환 (거르기에 맞는 것만). 아직 고른 전환이 없으면 지금 위치 기준
  function step(dir) {
    if (!trans.length) { nowLabel.textContent = "찾은 장면 전환이 없습니다"; return; }
    const ok = trans.map((tr, i) => (matches(tr) ? i : -1)).filter((i) => i >= 0);
    if (!ok.length) { nowLabel.textContent = "거르기에 맞는 전환이 없습니다"; return; }
    let i;
    if (sel >= 0) i = dir > 0 ? ok.find((x) => x > sel) : [...ok].reverse().find((x) => x < sel);
    else i = dir > 0 ? ok.find((x) => trans[x].start_sec > now + 0.05) : [...ok].reverse().find((x) => trans[x].start_sec < now - 0.05);
    if (i === undefined) { nowLabel.textContent = dir > 0 ? "마지막 전환입니다" : "첫 전환입니다"; return; }
    select(i);
  }

  // ------------------------------------------------------------ 재생
  function seek(t) {
    now = clamp(t, R0, R1);
    if (player) player.currentTime = now;
    update();
  }

  function update() {
    const s = segAt(now);
    clock.textContent = `${mmss(now)} (${now.toFixed(2)}초)`;
    nowLabel.innerHTML = s
      ? `<span class="kchip ${kindClass(s.kind)}">${esc(kindLabel(s.kind))}</span>`
        + (s.game_start ? ` <span class="dim small mono">경기 ${esc(s.game_start)}~${esc(s.game_end || "")}</span>` : "")
      : "";
    renderHead();
  }

  function playAround() {
    if (!player || !trans.length) return;
    if (sel < 0) select(0, { move: false });
    const tr = trans[sel];
    seek(tr.start_sec - LEAD);
    stopAt = tr.end_sec + LEAD;
    player.play();
  }

  function toggle() {
    if (!player) return;
    stopAt = null;
    if (player.paused) player.play(); else player.pause();
  }

  function nudge(d) {
    if (!player) return;
    player.pause();
    seek(now + d);
  }

  function cycleRate() {
    rateIdx = (rateIdx + 1) % RATES.length;
    if (player) player.playbackRate = RATES[rateIdx];
    btn("rate").textContent = `${RATES[rateIdx]}×`;
  }

  if (player) {
    player.addEventListener("loadedmetadata", () => { if (player.currentTime < R0) player.currentTime = now; }, { once: true });
    const loop = () => {
      if (player.paused) return;
      now = player.currentTime;
      if (stopAt !== null && now >= stopAt) {
        player.pause();
        stopAt = null;
      }
      if (now > view[1] || now < view[0]) showInView(now);
      update();
      requestAnimationFrame(loop);
    };
    player.addEventListener("play", () => { btn("toggle").textContent = "정지"; requestAnimationFrame(loop); });
    player.addEventListener("pause", () => { btn("toggle").textContent = "재생"; now = player.currentTime; update(); });
    player.addEventListener("seeked", () => { now = player.currentTime; update(); });
  } else {
    ["toggle", "around", "rate"].forEach((a) => { btn(a).disabled = true; });
  }

  const controls = { prev: () => step(-1), next: () => step(1), toggle, around: playAround, rate: cycleRate };
  Object.entries(controls).forEach(([act, fn]) => btn(act).addEventListener("click", (e) => {
    fn();
    e.currentTarget.blur();  // 버튼에 포커스가 남으면 키 단축키가 버튼 쪽으로 간다
  }));

  document.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    // 링크·버튼·입력칸에 포커스가 있으면 그쪽 기본 동작(이동·제출·입력)을 그대로 둔다
    if (e.target.closest("a, button, summary, input, textarea, select, [contenteditable], [role=button]")) return;
    // 한글 입력 상태에서도 되게 e.key 대신 e.code
    const acts = {
      ArrowLeft: () => step(-1), ArrowRight: () => step(1), Space: toggle, Enter: playAround,
      KeyS: cycleRate, Comma: () => nudge(-FRAME), Period: () => nudge(FRAME),
      KeyQ: () => setMode(!editing),
    };
    const editActs = {
      Digit1: () => judgeSel("pass"), Digit2: () => judgeSel("fail"), Digit0: () => judgeSel(null),
      KeyM: () => editSel("move"), KeyK: () => editSel("kind"), KeyX: () => editSel("remove"), KeyA: addHere,
      KeyD: deleteHere, Delete: deleteHere, Backspace: deleteHere,
    };
    if (editing) Object.assign(acts, editActs);
    const act = acts[e.code];
    if (!act) return;
    e.preventDefault();
    act();
  });

  // ------------------------------------------------------------ 검수·수정 — ui 가 api 19~22번으로 저장
  const csrf = (document.querySelector("#cutstudio input[name=csrfmiddlewaretoken], .cut-review-bar input[name=csrfmiddlewaretoken]") || {}).value;
  const summaryEl = document.getElementById("cut-review-summary");
  const addedList = document.getElementById("cut-added-list");
  const applyBtn = document.getElementById("cut-apply");

  async function post(url, fields) {
    const r = await fetch(url, { method: "POST", body: new URLSearchParams(fields),
      headers: { "X-CSRFToken": csrf || "" }, credentials: "same-origin" });
    const res = await r.json();
    if (!r.ok) throw new Error(res.error || r.status);
    return res;
  }

  function showSummary(s) {
    if (!s) return;
    summaryEl.innerHTML = `검수 ${s.pass + s.fail}/${s.total} · <span class="v-pass">통과 ${s.pass}</span> · `
      + `<span class="v-fail">불통 ${s.fail}</span> · <span class="gold">고침 ${s.fixed || 0} · 추가 ${s.added || 0}</span>`;
  }

  function fixText(fix) {
    if (!fix) return "";
    return fix.removed ? "전환 아님" : `→ ${mmss(fix.start_sec)} ${KIND_KO[fix.kind] || fix.kind}`;
  }

  function paint(i) {
    if (i === sel) renderSel();
    renderTimeline();
  }

  // 전환 하나 저장: fields 는 {verdict} · {fix} 중 보낼 것만. 먼저 그리고, 실패하면 되돌린다
  async function save(i, fields) {
    const tr = trans[i];
    const prev = { verdict: tr.verdict || null, fix: tr.fix || null };
    if ("verdict" in fields) tr.verdict = fields.verdict;
    if ("fix" in fields) tr.fix = fields.fix;
    paint(i);
    try {
      const body = {};
      if ("verdict" in fields) body.verdict = fields.verdict || "";
      if ("fix" in fields) body.fix = JSON.stringify(fields.fix);
      const res = await post(data.review_url.replace("/cuts/0/", `/cuts/${tr.id}/`), body);
      tr.verdict = res.verdict;
      tr.fix = res.fix;   // 서버가 채운 값 (원래와 같으면 null)
      paint(i);
      showSummary(res.summary);
    } catch (err) {
      Object.assign(tr, prev);
      paint(i);
      nowLabel.textContent = `저장 실패: ${err.message}`;
    }
  }

  function judge(i, verdict) { save(i, { verdict }); }

  function judgeSel(verdict) {
    if (sel < 0) return;
    judge(sel, verdict);
    if (verdict) step(1);
  }

  function edit(i, what) {
    const tr = trans[i];
    const p = pos(tr);
    if (what === "move") {        // 시작을 재생 위치로, 길이는 그대로
      const t = Math.round(now * 1000) / 1000;
      save(i, { fix: { start_sec: t, end_sec: Math.round((t + (p.end_sec - p.start_sec)) * 1000) / 1000, kind: p.kind } });
    } else if (what === "kind") {
      const next = KINDS[(KINDS.indexOf(p.kind) + 1) % KINDS.length];
      save(i, { fix: { start_sec: p.start_sec, end_sec: p.end_sec, kind: next } });
    } else if (what === "remove") {
      save(i, { fix: tr.fix && tr.fix.removed ? null : { removed: true } });
    } else if (what === "clear") {
      save(i, { fix: null });
    }
  }

  function editSel(what) {
    if (sel < 0) return;
    edit(sel, what);
  }

  function renderAdded() {
    addedList.innerHTML = added.length ? added.map((ad) =>
      `<li data-id="${ad.id}"><button type="button" class="ebtn" data-seek="${ad.start_sec}">${mmss(ad.start_sec)}</button>`
      + ` <span class="kchip is-${esc(ad.kind)}">${esc(KIND_KO[ad.kind] || ad.kind)}</span>`
      + ` <button type="button" class="ebtn edit-only" data-remove="${ad.id}">지우기</button></li>`).join("")
      : '<li class="dim small">없음</li>';
  }

  async function addHere() {
    try {
      const res = await post(data.add_url, { start_sec: (Math.round(now * 1000) / 1000).toString(), kind: "cut" });
      added.push({ id: res.id, start_sec: res.start_sec, end_sec: res.end_sec, kind: res.kind });
      added.sort((x, y) => x.start_sec - y.start_sec);
      renderAdded();
      renderTimeline();
      showSummary(res.summary);
      nowLabel.textContent = `${mmss(res.start_sec)}에 전환을 추가했습니다`;
    } catch (err) {
      nowLabel.textContent = `추가 실패: ${err.message}`;
    }
  }

  async function removeAdded(id) {
    try {
      const res = await post(data.added_remove_url.replace("/added/0/", `/added/${id}/`), {});
      added.splice(added.findIndex((x) => x.id === res.id), 1);
      renderAdded();
      renderTimeline();
      showSummary(res.summary);
      nowLabel.textContent = "추가한 전환을 지웠습니다";
    } catch (err) {
      nowLabel.textContent = `지우기 실패: ${err.message}`;
    }
  }

  // d · Delete: 재생 위치 가까이(0.5초) 추가한 전환이 있으면 그것을, 아니면 선택한 원래 전환을 지운다(전환 아님)
  function deleteHere() {
    const near = added.filter((ad) => Math.abs(ad.start_sec - now) <= 0.5)
      .sort((x, y) => Math.abs(x.start_sec - now) - Math.abs(y.start_sec - now))[0];
    if (near) return removeAdded(near.id);
    if (sel < 0) { nowLabel.textContent = "지울 전환을 먼저 고르세요"; return; }
    const tr = trans[sel];
    if (tr.fix && tr.fix.removed) { nowLabel.textContent = `#${tr.id} 는 이미 지웠습니다 (되돌리기는 x)`; return; }
    save(sel, { fix: { removed: true } });
  }

  addedList.addEventListener("click", (e) => {
    const s = e.target.closest("[data-seek]");
    if (s) { if (player) player.pause(); seek(Number(s.dataset.seek)); s.blur(); return; }
    const rm = e.target.closest("[data-remove]");
    if (!rm || !editing) return;
    removeAdded(rm.dataset.remove);
  });

  if (applyBtn) applyBtn.addEventListener("click", async () => {
    applyBtn.disabled = true;
    try {
      await post(data.apply_url, {});
      window.location.href = data.game_url + "?tab=cuts";   // 영상 상세가 분석 진행을 보여 준다
    } catch (err) {
      applyBtn.disabled = false;
      nowLabel.textContent = `반영 실패: ${err.message}`;
    }
  });

  selBox.addEventListener("click", (e) => {
    const b = e.target.closest(".vbtn");
    const eb = e.target.closest(".ebtn");
    if ((!b && !eb) || sel < 0 || !editing) return;
    if (b) judge(sel, b.getAttribute("aria-pressed") === "true" ? null : b.dataset.verdict);  // 같은 버튼을 다시 누르면 지움
    else edit(sel, eb.dataset.edit);
    (b || eb).blur();
  });
  document.getElementById("cut-filter").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-filter]");
    if (!b) return;
    filter = b.dataset.filter;
    document.querySelectorAll("#cut-filter button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    renderTimeline();
    b.blur();
  });
  renderAdded();

  // ------------------------------------------------------------ 보기 · 수정 모드
  const modeBtn = document.getElementById("cut-mode");
  function setMode(on) {
    editing = on;
    document.body.classList.toggle("cut-editing", on);
    modeBtn.setAttribute("aria-pressed", String(on));
    modeBtn.textContent = on ? "수정 모드 끄기" : "수정 모드 켜기";
    try { localStorage.setItem("cuts-edit", on ? "1" : "0"); } catch (e) { /* 기억 못 해도 지금 화면은 바뀐다 */ }
  }
  modeBtn.addEventListener("click", () => { setMode(!editing); modeBtn.blur(); });
  setMode(editing);

  renderTimeline();
  update();
})();
