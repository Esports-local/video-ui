// 컷 탭: segments 단계의 장면 전환을 원본 영상으로 확인한다 (templates/web/_cuts.html).
//
// 구성은 sevenmin_review 스튜디오를 따랐다 — 플레이어 + 시간축 타임라인(장면 종류 색, 전환 표시, 재생 위치) +
// 전환마다 앞뒤 프레임. 이동은 자동 재생하지 않고 재생은 스페이스로, 배속은 s.
// 전환 목록은 템플릿이 그린다. 이 스크립트는 타임라인·재생·키·프레임 뜨기만 한다.
// 프레임은 서버가 아니라 브라우저가 뜬다: 숨은 video 를 전환 앞뒤로 옮겨 canvas 에 그린다
// (analyzer 가 ui 출처에 Access-Control-Allow-Origin 을 붙여서 canvas 가 오염되지 않는다).
(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("cuts-data").textContent);
  const studio = document.getElementById("cutstudio");
  const segs = data.segments || [];
  const trans = data.transitions || [];
  if (!data.range) {  // 장면이 없거나 길이가 0
    studio.querySelectorAll(".cut-stage, .cut-timeline").forEach((el) => { el.hidden = true; });
    return;
  }
  const [R0, R1] = data.range;
  const labels = data.labels || {};
  const player = document.getElementById("cut-player");
  const list = document.getElementById("cut-list");
  const items = Array.from(list.querySelectorAll(".cut-item"));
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
      if (tr.end_sec < a || tr.start_sec > b) return;
      const l = pct(tr.start_sec);
      const w = Math.max(0, pct(tr.end_sec) - l);
      html += `<div class="tl-cut is-${esc(tr.kind)}${tr.verdict === "fail" ? " v-fail" : ""}${i === sel ? " is-sel" : ""}" data-i="${i}" `
        + `style="left:${l}%;width:${w}%" title="#${tr.id} ${esc(tr.kind)} ${mmss(tr.start_sec)}"></div>`;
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

  // ------------------------------------------------------------ 전환 목록 (템플릿이 그린 li)
  items.forEach((li) => li.addEventListener("click", (e) => {
    if (!e.target.closest(".vbtn")) select(Number(li.dataset.i));  // 검수 버튼은 선택·이동 없이
  }));

  function select(i, { move = true } = {}) {
    if (!trans.length) return;
    sel = clamp(i, 0, trans.length - 1);
    items.forEach((li) => li.classList.toggle("is-sel", Number(li.dataset.i) === sel));
    const li = items[sel];
    if (li) li.scrollIntoView({ block: "nearest" });
    const tr = trans[sel];
    showInView(tr.start_sec);
    renderTimeline();
    if (move) {
      stopAt = null;
      if (player) player.pause();
      seek(tr.start_sec - LEAD);
    }
  }

  function step(dir) {
    if (!trans.length) return;
    if (sel >= 0) return select(sel + dir);
    // 아직 고른 컷이 없으면 지금 위치 기준 다음·이전 컷
    const i = dir > 0 ? trans.findIndex((tr) => tr.start_sec > now + 0.05)
      : trans.map((tr) => tr.start_sec < now - 0.05).lastIndexOf(true);
    select(i < 0 ? (dir > 0 ? trans.length - 1 : 0) : i);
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
      Digit1: () => judgeSel("pass"), Digit2: () => judgeSel("fail"), Digit0: () => judgeSel(null),
    };
    const act = acts[e.code];
    if (!act) return;
    e.preventDefault();
    act();
  });

  // ------------------------------------------------------------ 검수 (통과 · 불통) — ui 가 api 20번으로 저장
  const csrf = (document.querySelector("#cutstudio input[name=csrfmiddlewaretoken], .cut-review-bar input[name=csrfmiddlewaretoken]") || {}).value;
  const summaryEl = document.getElementById("cut-review-summary");
  let filter = "";

  function applyFilter() {
    items.forEach((li) => {
      const v = li.dataset.verdict || "";
      li.hidden = filter === "unchecked" ? v !== "" : filter === "fail" ? v !== "fail" : false;
    });
  }

  function paint(i, verdict) {
    trans[i].verdict = verdict;
    const li = items[i];
    li.dataset.verdict = verdict || "";
    li.classList.toggle("is-pass", verdict === "pass");
    li.classList.toggle("is-fail", verdict === "fail");
    li.querySelectorAll(".vbtn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.verdict === verdict)));
    renderTimeline();
    applyFilter();
  }

  async function judge(i, verdict) {
    const tr = trans[i];
    const prev = tr.verdict || null;
    paint(i, verdict);  // 먼저 그리고, 실패하면 되돌린다
    try {
      const body = new URLSearchParams({ verdict: verdict || "" });
      const r = await fetch(data.review_url.replace("/cuts/0/", `/cuts/${tr.id}/`),
        { method: "POST", body, headers: { "X-CSRFToken": csrf || "" }, credentials: "same-origin" });
      const res = await r.json();
      if (!r.ok) throw new Error(res.error || r.status);
      const s = res.summary;
      summaryEl.innerHTML = `검수 ${s.pass + s.fail}/${s.total} · <span class="v-pass">통과 ${s.pass}</span> · `
        + `<span class="v-fail">불통 ${s.fail}</span>`;
    } catch (err) {
      paint(i, prev);
      nowLabel.textContent = `검수 저장 실패: ${err.message}`;
    }
  }

  function judgeSel(verdict) {
    if (sel < 0) return;
    judge(sel, verdict);
    if (verdict && sel < trans.length - 1) select(sel + 1);
  }

  list.addEventListener("click", (e) => {
    const b = e.target.closest(".vbtn");
    if (!b) return;
    e.stopPropagation();
    const i = Number(b.closest(".cut-item").dataset.i);
    judge(i, b.getAttribute("aria-pressed") === "true" ? null : b.dataset.verdict);  // 같은 버튼을 다시 누르면 지움
  });
  document.getElementById("cut-filter").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-filter]");
    if (!b) return;
    filter = b.dataset.filter;
    document.querySelectorAll("#cut-filter button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    applyFilter();
  });

  // ------------------------------------------------------------ 전환 앞뒤 프레임
  if (!player) {
    renderTimeline();
    update();
    return;
  }
  const grab = document.createElement("video");
  const canvas = document.createElement("canvas");
  canvas.width = 320;
  canvas.height = 180;
  const queue = [];
  let busy = false;
  let broken = false;       // 영상을 못 읽으면 남은 프레임은 기다리지 않고 바로 실패로
  grab.crossOrigin = "anonymous";
  grab.muted = true;
  grab.preload = "metadata";
  grab.addEventListener("error", () => { broken = true; });
  grab.src = data.video_url;

  function capture(t) {
    return new Promise((resolve, reject) => {
      if (broken || grab.error) return reject(new Error("video error"));
      const timer = setTimeout(() => done(new Error("timeout")), 10000);
      const go = () => { grab.currentTime = t; };
      const onSeeked = () => {
        try {
          canvas.getContext("2d").drawImage(grab, 0, 0, canvas.width, canvas.height);
          done(null, canvas.toDataURL("image/jpeg", 0.75));
        } catch (err) {
          done(err);
        }
      };
      const onError = () => done(new Error("video error"));
      function done(err, url) {
        clearTimeout(timer);
        grab.removeEventListener("seeked", onSeeked);
        grab.removeEventListener("error", onError);
        grab.removeEventListener("loadedmetadata", go);
        if (err) reject(err); else resolve(url);
      }
      grab.addEventListener("seeked", onSeeked);
      grab.addEventListener("error", onError);
      if (grab.readyState >= 1) go(); else grab.addEventListener("loadedmetadata", go, { once: true });
    });
  }

  function fail(img) {
    img.dataset.state = "fail";
    img.alt = "프레임을 뜨지 못했습니다";
  }

  async function pump() {
    if (busy) return;
    busy = true;
    while (queue.length) {
      const img = queue.shift();
      if (broken) { fail(img); continue; }
      try {
        img.src = await capture(Number(img.dataset.t));
        img.dataset.state = "done";
      } catch (err) {
        fail(img);
      }
    }
    busy = false;
  }

  const observer = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting || en.target.dataset.state) continue;
      en.target.dataset.state = "queued";
      observer.unobserve(en.target);
      queue.push(en.target);
    }
    queue.sort((x, y) => Number(x.dataset.t) - Number(y.dataset.t));  // 앞에서부터 순서대로 옮겨 다니게
    pump();
  }, { rootMargin: "300px 0px" });
  list.querySelectorAll("img[data-t]").forEach((img) => observer.observe(img));

  renderTimeline();
  update();
})();
