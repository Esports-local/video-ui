// 검수 탭: 컷(장면 전환)과 대사를 한 화면에서 검수한다 (templates/web/_review.html, 12-04 컷 검수 · 대사 검수를 합침).
//
// 구성: 플레이어 + 시간축 타임라인(장면 종류 색, 전환 표시, 대사 위치, 고른 컷 구간, 재생 위치) + 고른 컷 하나의 칸.
// 컷 = 전환과 전환 사이. 디졸브는 컷을 나누지 않고(앞뒤가 한 컷), "전환 아님"으로 지운 전환도 나누지 않는다. 사람이 추가한 전환은 나눈다.
// 재생은 컷 끝에서 멈추지 않고 이어지며 다음 컷에 들어가면 칸도 그 컷으로 바뀐다 (← → 도 재생 중이면 이어서). F 는 타임라인을 고른 컷에 맞춰 확대(컷을 따라감).
// 칸에는 그 컷의 통과·불통(= 컷 시작 전환이 맞는지)과
// 그 컷과 가장 많이 겹치는 대사만 보인다. 타임라인 아래 "대사 스트립"은 고른 컷을 전체 폭으로 펼쳐 대사 블록을 보여 주고,
// 수정 모드에서 블록 양 끝을 끌어 늘리고 줄이며 가운데를 끌어 옮긴다 (sevenmin_review 의 시퀀스 안 구간 라벨 스트립을 대사로, 12-04). 대사마다 통과·불통 · 문장 고치기. 드라마는 "이 컷의 목소리"에서 묶음마다 누구인지 고른다.
// ← → 는 대사가 있는 컷만, 거르기(미검수·불통·고친 것)에 맞는 컷만 옮겨 간다. 타임라인을 누르면 대사 없는 컷도 고를 수 있다.
// ↑ ↓ 로 칸 안 항목(컷 → 대사들)을 고르고 1 통과 · 2 불통 · 0 지우기(누르면 다음 항목, 마지막이면 다음 컷) · e 문장 고치기.
// 보기 모드(기본)는 재생·이동만 한다. 수정 모드(q 로 켜고 끔)에서만 저장 버튼과 키가 동작한다 (localStorage 에 기억).
// 컷 시작 전환 고치기: m 재생 위치로 옮기기 · k 종류 · x 전환 아님(켜고 끄기) · a 재생 위치에 추가 · d 지우기(재생 위치 0.5초 안 추가한 전환, 없으면 고른 컷의 시작 전환).
// 고친 컷은 "숏폼에 반영"(장르 정의 apply_stages 다시 실행)을 눌러야 숏폼 후보에 들어간다.
(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("cuts-data").textContent);
  const studio = document.getElementById("cutstudio");
  const segs = data.segments || [];
  const trans = data.transitions || [];
  const added = data.added || [];          // 사람이 추가한 전환 {id, start_sec, end_sec, kind}
  const lines = data.lines || [];          // 대사 {id, start_sec, end_sec, text, fixed, verdict, subtitle, speaker, ...}
  const cast = data.cast || [];            // 드라마 출연진 [[char id, 이름]]
  const castName = Object.fromEntries(cast);
  const KINDS = ["cut", "dissolve", "wipe"];
  const KIND_KO = { cut: "컷", dissolve: "디졸브", wipe: "와이프" };
  const pos = (tr) => (tr.fix && !tr.fix.removed ? tr.fix : tr);   // 고쳤으면 고친 시각·종류
  if (!data.range) {  // 장면도 대사도 없거나 길이가 0
    studio.querySelectorAll(".cut-stage, .cut-timeline").forEach((el) => { el.hidden = true; });
    return;
  }
  const [R0, R1] = data.range;
  const labels = data.labels || {};
  const player = document.getElementById("cut-player");
  const selBox = document.getElementById("cut-sel");
  const selBody = document.getElementById("cut-sel-body");
  const selEl = (name) => document.getElementById(`cut-sel-${name}`);
  const lineList = selEl("lines");
  const tl = document.getElementById("cut-tl");
  const track = document.getElementById("cut-track");
  const ruler = document.getElementById("cut-ruler");
  const head = document.getElementById("cut-playhead");
  const clock = document.getElementById("cut-clock");
  const nowLabel = document.getElementById("cut-now");
  const btn = (act) => studio.querySelector(`[data-act="${act}"]`);

  const RATES = [1, 2, 4, 8];
  const FRAME = 1 / 30;     // 한 프레임 이동 (29.97~30fps)
  const LEAD = 2;           // 전환 앞뒤 재생 길이
  let rateIdx = 0;
  let view = [R0, R1];      // 타임라인에 보이는 구간 (원본 초)
  let cuts = [];            // [{start, end, tr: 시작 전환 trans 인덱스|null, addedId, lines: [대사]}]
  let sel = -1;             // 고른 컷 번호 (cuts 인덱스)
  let fi = 0;               // 칸 안에서 고른 항목 (items(cut) 인덱스)
  let editingLine = null;   // 문장을 고치는 중인 대사 id
  let stopAt = null;        // 이 시각에 멈춘다 (대사 하나 재생, 전환 앞뒤). 보통 재생은 컷 끝에서 멈추지 않고 다음 컷으로 이어진다
  let fit = false;          // F: 타임라인을 고른 컷(앞뒤 전환 포함)에 맞춰 확대, 컷이 바뀌면 따라간다
  let now = R0;
  let filter = "";          // "" · unchecked · fail · fixed
  let editing = false;      // 수정 모드
  let wantFocus = false;    // 다음 renderSel 에서 문장 칸에 커서를 둔다 (E · 고치기 · 지운 대사 누르기)
  try { editing = localStorage.getItem("cuts-edit") === "1"; } catch (e) { /* 저장소를 못 쓰면 보기 모드 */ }

  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const mmss = (s) => {
    const m = Math.floor(s / 60);
    return `${m}:${(s - m * 60).toFixed(1).padStart(4, "0")}`;
  };
  const kindLabel = (k) => labels[k] || "모름";
  const kindClass = (k) => `k-${k || "unknown"}`;
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const segAt = (t) => segs.find((s) => t >= s.start_sec && t < s.end_sec) || null;

  // ------------------------------------------------------------ 컷 만들기 (전환이 바뀔 때마다 다시)
  function buildCuts() {
    const bounds = [];
    trans.forEach((tr, i) => {
      if (tr.fix && tr.fix.removed) return;
      const p = pos(tr);
      if (p.kind === "dissolve") return;            // 디졸브는 컷을 나누지 않는다
      bounds.push({ t: p.start_sec, tr: i, addedId: null });
    });
    added.forEach((ad) => { if (ad.kind !== "dissolve") bounds.push({ t: ad.start_sec, tr: null, addedId: ad.id }); });
    bounds.sort((a, b) => a.t - b.t);
    cuts = [];
    let start = R0;
    let first = { tr: null, addedId: null };
    for (const b of bounds) {
      if (b.t <= start + 0.05 || b.t >= R1) continue;
      cuts.push({ start, end: b.t, tr: first.tr, addedId: first.addedId, lines: [] });
      start = b.t;
      first = b;
    }
    cuts.push({ start, end: R1, tr: first.tr, addedId: first.addedId, lines: [] });
    // 대사는 가장 많이 겹치는 컷에 (12-04: 시작 시각으로 붙이면 ASR 이 전환 직전부터 잡은 대사가 앞 컷에 들어갔다)
    for (const ln of lines) cutOfLine(ln).lines.push(ln);
  }
  function cutOfLine(ln) {
    let best = null, most = -1;
    for (const c of cuts) {
      const o = Math.min(ln.end_sec, c.end) - Math.max(ln.start_sec, c.start);
      if (o > most + 1e-6) { most = o; best = c; }
    }
    if (most > 0) return best;
    return cuts.find((x) => ln.start_sec >= x.start && ln.start_sec < x.end) || cuts[cuts.length - 1];
  }
  const cutAt = (t) => {
    const i = cuts.findIndex((c) => t >= c.start && t < c.end);
    return i >= 0 ? i : (t < R0 ? 0 : cuts.length - 1);
  };
  const cutOfTr = (i) => cuts.findIndex((c) => c.tr === i);
  // 칸 안 항목 = 그 컷의 대사들 (↑ ↓ 로 고름). 컷 전환 판정은 1 키 · 고른 컷 줄 버튼 (12-05 한 화면)
  const items = (c) => c.lines.map((ln) => ({ kind: "line", ln }));

  function matches(c) {
    const tr = c.tr !== null ? trans[c.tr] : null;
    if (filter === "unchecked") return (tr && !tr.verdict) || c.lines.some((ln) => !ln.verdict);
    if (filter === "fail") return (tr && tr.verdict === "fail") || c.lines.some((ln) => ln.verdict === "fail");
    if (filter === "fixed") return (tr && !!tr.fix) || c.lines.some((ln) => !!ln.fixed);
    return true;
  }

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
    for (const c of cuts) {   // 전환 맞음인 컷은 구간 전체에 초록 띠 (12-05)
      if (c.tr === null || trans[c.tr].verdict !== "pass" || c.end < a || c.start > b) continue;
      const l = pct(Math.max(c.start, a));
      html += `<div class="tl-pass" style="left:${l}%;width:${Math.max(0, pct(Math.min(c.end, b)) - l)}%"></div>`;
    }
    if (sel >= 0) {   // 고른 컷 구간
      const c = cuts[sel];
      const l = pct(Math.max(c.start, a));
      html += `<div class="tl-span" style="left:${l}%;width:${Math.max(0, pct(Math.min(c.end, b)) - l)}%"></div>`;
    }
    for (const ln of lines) {   // 대사 위치 (통과 초록 · 불통 빨강)
      if (ln.end_sec < a || ln.start_sec > b) continue;
      const l = pct(Math.max(ln.start_sec, a));
      const foc = sel >= 0 && cuts[sel].lines[fi] === ln;
      html += `<div class="tl-line${ln.removed ? " is-removed" : ln.verdict ? ` v-${ln.verdict}` : ""}${foc ? " is-focus" : ""}" data-tline="${ln.id}" title="${esc(mmss(ln.start_sec))} ${esc(ln.fixed || ln.text)}" style="left:${l}%;width:${Math.max(0.2, pct(Math.min(ln.end_sec, b)) - l)}%"></div>`;
    }
    trans.forEach((tr, i) => {
      const p = pos(tr);
      if (Math.max(p.end_sec, tr.end_sec) < a || Math.min(p.start_sec, tr.start_sec) > b) return;
      const moved = tr.fix && !tr.fix.removed && Math.abs(p.start_sec - tr.start_sec) > 0.01;
      if (moved) html += `<div class="tl-cut tl-orig" style="left:${pct(tr.start_sec)}%" title="#${tr.id} 원래 ${mmss(tr.start_sec)}"></div>`;
      const l = pct(p.start_sec);
      const w = Math.max(0, pct(p.end_sec) - l);
      const ci = cutOfTr(i);
      const dim = ci >= 0 && !matches(cuts[ci]);
      const cls = `is-${esc(p.kind)}${tr.verdict === "fail" ? " v-fail" : ""}${tr.fix ? (tr.fix.removed ? " is-removed" : " is-fixed") : ""}${dim ? " is-dim" : ""}`;
      html += `<div class="tl-cut ${cls}${sel >= 0 && ci === sel ? " is-sel" : ""}" data-i="${i}" `
        + `style="left:${l}%;width:${w}%" title="#${tr.id} ${esc(KIND_KO[p.kind] || p.kind)} ${mmss(p.start_sec)}${tr.fix ? " (고침)" : ""}"></div>`;
    });
    added.forEach((ad) => {
      if (ad.end_sec < a || ad.start_sec > b) return;
      const l = pct(ad.start_sec);
      html += `<div class="tl-cut is-added is-${esc(ad.kind)}" data-added="${ad.id}" style="left:${l}%;width:${Math.max(0, pct(ad.end_sec) - l)}%" `
        + `title="추가한 전환 ${esc(KIND_KO[ad.kind] || ad.kind)} ${mmss(ad.start_sec)}"></div>`;
    });
    track.innerHTML = html;
    renderStrip();
    renderHead();
  }

  function renderHead() {
    const inView = now >= view[0] && now <= view[1];
    head.hidden = !inView;
    if (inView) head.style.left = `${pct(now)}%`;
    if (stripHead) {
      const inStrip = sv && now >= sv[0] && now <= sv[1];
      stripHead.hidden = !inStrip;
      if (inStrip) stripHead.style.left = `${spct(now)}%`;
    }
  }

  // ------------------------------------------------------------ 대사 스트립: 고른 컷(+앞뒤 여유)을 전체 폭으로, 대사 블록 끌어 고치기
  const strip = document.getElementById("cut-lstrip");
  const stripBody = document.getElementById("cut-lstrip-body");
  const stripCap = document.getElementById("cut-lstrip-cap");
  const bridge = document.getElementById("cut-bridge");
  let stripHead = null;
  let sv = null;            // 스트립에 보이는 구간 [a, b]
  let svBase = null;        // 확대 안 했을 때 (고른 컷 + 앞뒤 여유)
  let szoom = null;         // 트랙패드로 확대한 구간 (null = 확대 안 함)
  let szoomCut = -1;
  let drag = null;          // {ln, mode: start|end|move, x0, s0, e0, moved, el}
  const spct = (t) => ((t - sv[0]) / (sv[1] - sv[0])) * 100;
  const stripTime = (x) => {
    const r = stripBody.getBoundingClientRect();
    return sv[0] + ((x - r.left) / Math.max(1, r.width)) * (sv[1] - sv[0]);
  };
  // 대사 블록을 겹치지 않게 줄(lane)에 나눈다
  function lanesOf(list) {
    const ends = [];
    return list.map((ln) => {
      let k = ends.findIndex((e) => e <= ln.start_sec + 0.01);
      if (k < 0) { k = ends.length; ends.push(0); }
      ends[k] = ln.end_sec;
      return k;
    });
  }
  function renderStrip() {
    if (!strip || drag) return;   // 끄는 중에는 다시 그리지 않는다 (포인터 잡기가 풀림)
    if (sel < 0) {
      sv = null;
      stripBody.innerHTML = '<p class="dim small lstrip-empty">컷을 고르면 그 컷의 대사가 여기에 크게 펼쳐집니다</p>';
      stripCap.textContent = "";
      if (bridge) bridge.innerHTML = "";
      return;
    }
    const c = cuts[sel];
    const pad = clamp((c.end - c.start) * 0.15, 0.5, 3);
    svBase = [Math.max(R0, c.start - pad), Math.min(R1, c.end + pad)];
    if (szoomCut !== sel) { szoom = null; szoomCut = sel; }   // 컷이 바뀌면 확대를 푼다
    sv = szoom ? [Math.max(svBase[0], szoom[0]), Math.min(svBase[1], szoom[1])] : svBase;
    if (sv[1] - sv[0] < 0.2) { szoom = null; sv = svBase; }
    const shown = lines.filter((ln) => ln.end_sec > sv[0] && ln.start_sec < sv[1]).sort((a, b) => a.start_sec - b.start_sec);
    const lane = lanesOf(shown);
    const nl = Math.max(1, ...lane.map((k) => k + 1));
    strip.style.setProperty("--lanes", nl);
    const focusLn = (items(c)[fi] || {}).ln;
    const step = tickStep(sv[1] - sv[0]);
    let html = `<div class="ls-out" style="left:0;width:${spct(c.start)}%"></div>`
      + `<div class="ls-out" style="left:${spct(c.end)}%;right:0"></div>`
      + `<div class="ls-edge${boundOf(sel) ? " is-movable" : ""}" data-bound="start" style="left:${spct(c.start)}%" title="컷 시작 (수정 모드에서 끌어 옮기기)"></div>`
      + `<div class="ls-edge${boundOf(sel + 1) ? " is-movable" : ""}" data-bound="end" style="left:${spct(c.end)}%" title="컷 끝 = 다음 컷 시작 (수정 모드에서 끌어 옮기기)"></div>`;
    for (let t = Math.ceil(sv[0] / step) * step; t <= sv[1]; t += step) {
      html += `<span class="ls-tick" style="left:${spct(t)}%">${mmss(t).replace(/\.0$/, "")}</span>`;
    }
    shown.forEach((ln, i) => {
      const mine = c.lines.includes(ln);
      const l = spct(Math.max(ln.start_sec, sv[0]));
      const w = Math.max(0.6, spct(Math.min(ln.end_sec, sv[1])) - l);
      const cls = `ls-line${mine ? "" : " is-other"}${ln.removed ? " is-removed" : ln.verdict ? ` v-${ln.verdict}` : ""}`
        + `${ln === focusLn ? " is-focus" : ""}${ln.added ? " is-added" : ""}`;
      html += `<div class="${cls}" data-sline="${ln.id}" style="left:${l}%;width:${w}%;top:calc(${lane[i]} * var(--lane-h) + 22px)" `
        + `title="${esc(mmss(ln.start_sec))}~${esc(mmss(ln.end_sec))} ${esc(ln.fixed || ln.text)}${mine ? "" : " (옆 컷)"}">`
        + `<span class="ls-h edit-only" data-edge="start"></span><b>${esc(ln.fixed || (translated(ln) ? ln.subtitle : ln.text))}</b>`
        + `<span class="ls-h edit-only" data-edge="end"></span></div>`;
    });
    html += '<div class="ls-head" id="cut-lstrip-head"></div>';
    stripBody.innerHTML = html;
    stripHead = document.getElementById("cut-lstrip-head");
    stripCap.innerHTML = `<b>컷 ${sel + 1}</b> <span class="mono">${mmss(c.start)} ~ ${mmss(c.end)}</span>`
      + ` <span class="dim">· 대사 ${c.lines.length}줄 · 흐린 블록은 옆 컷 대사</span>`
      + ` <span class="dim edit-only">· 블록 끝을 끌어 늘리고 줄이기 · 가운데를 끌어 옮기기 (컷 경계에 붙음)</span>`
      + (szoom ? ` <span class="mono zx">확대 ${((svBase[1] - svBase[0]) / (sv[1] - sv[0])).toFixed(1)}×</span> <button type="button" class="ebtn" data-szoom-reset>전체</button>`
        : ` <span class="dim">· 핀치로 확대, 두 손가락 좌우로 이동</span>`);
    // 위 타임라인의 고른 컷 → 아래 스트립을 잇는 띠
    if (bridge) {
      const a = clamp(pct(c.start), 0, 100), b = clamp(pct(c.end), 0, 100);
      bridge.innerHTML = `<svg viewBox="0 0 100 18" preserveAspectRatio="none" aria-hidden="true">`
        + `<polygon points="${a},0 ${b},0 ${clamp(spct(c.end), 0, 100)},18 ${clamp(spct(c.start), 0, 100)},18"></polygon></svg>`;
    }
    renderHead();
  }

  // 끌기: 컷 경계와 옆 대사 끝에 0.15초 안이면 붙는다
  function snap(t, ln) {
    const c = cuts[sel];
    const marks = [c.start, c.end];
    for (const x of lines) if (x !== ln && !x.removed) marks.push(x.start_sec, x.end_sec);
    const tol = (sv[1] - sv[0]) * 0.008 + 0.05;
    let best = t, d = tol;
    for (const m of marks) if (Math.abs(m - t) < d) { d = Math.abs(m - t); best = m; }
    return Math.round(best * 1000) / 1000;
  }
  if (strip) {
    trackpad(stripBody, () => sv || [R0, R1], (a, b) => {
      if (!svBase || drag) return;
      const span = clamp(b - a, 0.3, svBase[1] - svBase[0]);
      if (span >= svBase[1] - svBase[0] - 0.01) szoom = null;
      else { const lo = clamp(a, svBase[0], svBase[1] - span); szoom = [lo, lo + span]; }
      renderStrip();
    }, () => svBase || [R0, R1]);
    stripCap.addEventListener("click", (e) => {
      if (!e.target.closest("[data-szoom-reset]")) return;
      szoom = null; renderStrip(); e.target.blur();
    });
    stripBody.addEventListener("pointerdown", (e) => {
      if (!sv) return;
      const edge = e.target.closest(".ls-edge.is-movable");
      if (edge && editing) {   // 컷 경계 끌기 (12-05 컷 이동 자유롭게)
        e.preventDefault();
        edge.setPointerCapture(e.pointerId);
        const ci = edge.dataset.bound === "start" ? sel : sel + 1;
        drag = { mode: "bound", el: edge, ref: boundOf(ci), ci, x0: e.clientX, moved: false, last: 0 };
        return;
      }
      const blk = e.target.closest("[data-sline]");
      if (!blk) { seek(stripTime(e.clientX)); return; }
      const ln = lineById(blk.dataset.sline);
      const h = e.target.closest("[data-edge]");
      e.preventDefault();
      blk.setPointerCapture(e.pointerId);
      drag = { ln, el: blk, x0: e.clientX, s0: ln.start_sec, e0: ln.end_sec, moved: false,
               mode: editing ? (h ? h.dataset.edge : "move") : "click", last: 0 };
    });
    stripBody.addEventListener("pointermove", (e) => {
      if (!drag) return;
      if (Math.abs(e.clientX - drag.x0) > 3) drag.moved = true;
      if (!drag.moved || drag.mode === "click") return;
      if (drag.mode === "bound") {
        drag.t = boundClamp(drag.ci, stripTime(e.clientX));
        drag.el.style.left = `${spct(drag.t)}%`;
        nowLabel.textContent = `컷 경계 ${mmss(drag.t)} · 놓으면 저장`;
        const t = Date.now();
        if (t - drag.last > 200) { drag.last = t; seek(drag.t); }
        return;
      }
      const dt = stripTime(e.clientX) - stripTime(drag.x0);
      const MIN = 0.2;
      let s = drag.s0, en = drag.e0;
      if (drag.mode === "start") s = clamp(snap(drag.s0 + dt, drag.ln), R0, en - MIN);
      else if (drag.mode === "end") en = clamp(snap(drag.e0 + dt, drag.ln), s + MIN, R1);
      else {
        const len = drag.e0 - drag.s0;
        s = clamp(snap(drag.s0 + dt, drag.ln), R0, R1 - len);
        en = Math.round((s + len) * 1000) / 1000;
      }
      drag.s = s; drag.e = en;
      const l = spct(Math.max(s, sv[0]));
      drag.el.style.left = `${l}%`;
      drag.el.style.width = `${Math.max(0.6, spct(Math.min(en, sv[1])) - l)}%`;
      nowLabel.textContent = `${mmss(s)} ~ ${mmss(en)} (${(en - s).toFixed(1)}초) · 놓으면 저장`;
      const t = Date.now();
      if (t - drag.last > 200) { drag.last = t; seek(drag.mode === "end" ? en : s); }  // 끄는 끝의 화면을 미리보기
    });
    const endStrip = () => {
      const d = drag;
      drag = null;
      if (!d) return;
      if (d.mode === "bound") { if (d.moved && d.t !== undefined) moveBound(d.ref, d.t); else renderStrip(); return; }
      const c = cuts[sel];
      if (!d.moved || d.mode === "click") {   // 누르기 = 그 대사 고르고 재생
        focusLine(d.ln, { play: !editing });  // 수정 모드에서는 재생하지 않고 그 자리로만 (바로 고치게)
        return;
      }
      if (d.s === undefined || (Math.abs(d.s - d.s0) < 0.005 && Math.abs(d.e - d.e0) < 0.005)) { renderStrip(); return; }
      const restore = d.ln.removed && !d.ln.added  // 지운 대사를 끌어 고치면 되살린다
        ? setRemoved(d.ln, false) : Promise.resolve(true);
      restore.then((ok) => ok && saveLine(d.ln, { action: "time", start_sec: d.s, end_sec: d.e }, { start_sec: d.s, end_sec: d.e }))
        .then((ok) => { if (ok) nowLabel.textContent = `시간을 고쳤습니다 ${mmss(d.s)} ~ ${mmss(d.e)}`; });
    };
    stripBody.addEventListener("pointerup", endStrip);
    stripBody.addEventListener("pointercancel", () => { drag = null; renderStrip(); });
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

  // ------------------------------------------------------------ 컷 경계 옮기기 (12-05): 큰 타임라인의 전환 표시 · 스트립의 컷 경계를 끈다
  // 컷 ci 의 시작 경계 → {tr} (감지한 전환) · {added} (사람이 추가한 전환) · null (영상 처음, 못 옮김)
  function boundOf(ci) {
    const c = cuts[ci];
    if (!c) return null;
    if (c.tr !== null) return { tr: c.tr };
    if (c.addedId !== null) return { added: c.addedId };
    return null;
  }
  function boundClamp(ci, t) {  // 앞 컷 시작과 뒤 컷 끝 사이 (0.1초 여유)
    const lo = ci > 0 ? cuts[ci - 1].start + 0.1 : R0;
    const hi = cuts[ci] ? cuts[ci].end - 0.1 : R1;
    return Math.round(clamp(t, lo, hi) * 1000) / 1000;
  }
  async function moveBound(ref, t) {
    if (ref.tr !== undefined) {
      const p = pos(trans[ref.tr]);
      const ok = await save(ref.tr, { fix: { start_sec: t, end_sec: Math.round((t + (p.end_sec - p.start_sec)) * 1000) / 1000, kind: p.kind } });
      if (ok) nowLabel.textContent = `전환을 ${mmss(t)}로 옮겼습니다 (⌘Z 되돌리기)`;
      return ok;
    }
    // 사람이 추가한 전환은 지우고 새 자리에 다시 추가 (되돌리기는 한 번에)
    const old = added.find((x) => String(x.id) === String(ref.added));
    if (!old) return false;
    undoing = true;
    let ok = false, newId = null;
    try {
      ok = (await removeAdded(old.id)) && (await addCutAt(t, old.kind));
      newId = ok ? (added.find((x) => Math.abs(x.start_sec - t) < 0.002) || {}).id : null;
    } finally { undoing = false; }
    if (ok && newId != null) {
      pushUndo("전환 옮기기", () => moveBound({ added: newId }, old.start_sec));
      nowLabel.textContent = `추가한 전환을 ${mmss(t)}로 옮겼습니다 (⌘Z 되돌리기)`;
    }
    return ok;
  }
  let tlDrag = null, tlSuppress = false;
  tl.addEventListener("pointerdown", (e) => {
    if (!editing) return;
    const m = e.target.closest(".tl-cut[data-i], .tl-cut[data-added]");
    if (!m) return;
    const ref = m.dataset.i !== undefined ? { tr: Number(m.dataset.i) } : { added: m.dataset.added };
    if (ref.tr !== undefined) {   // 컷을 나누는 전환만 (디졸브 · 전환 아님으로 지운 것은 누르기만)
      const tr = trans[ref.tr];
      if ((tr.fix && tr.fix.removed) || pos(tr).kind === "dissolve") return;
    }
    const t0 = ref.tr !== undefined ? pos(trans[ref.tr]).start_sec : Number((added.find((x) => String(x.id) === String(ref.added)) || {}).start_sec);
    const ci = cutAt(t0 + 0.01);
    m.setPointerCapture(e.pointerId);
    tlDrag = { m, ref, ci, x0: e.clientX, moved: false, last: 0 };
  });
  tl.addEventListener("pointermove", (e) => {
    if (!tlDrag) return;
    if (Math.abs(e.clientX - tlDrag.x0) > 3) tlDrag.moved = true;
    if (!tlDrag.moved) return;
    const r = tl.getBoundingClientRect();
    tlDrag.t = boundClamp(tlDrag.ci, view[0] + ((e.clientX - r.left) / r.width) * (view[1] - view[0]));
    tlDrag.m.style.left = `${pct(tlDrag.t)}%`;
    nowLabel.textContent = `전환 ${mmss(tlDrag.t)} · 놓으면 저장`;
    const t = Date.now();
    if (t - tlDrag.last > 200) { tlDrag.last = t; seek(tlDrag.t); }
  });
  tl.addEventListener("pointerup", () => {
    const d = tlDrag;
    tlDrag = null;
    if (!d || !d.moved || d.t === undefined) return;
    tlSuppress = true;   // 끈 뒤 따라오는 click 은 무시
    moveBound(d.ref, d.t);
  });
  tl.addEventListener("pointercancel", () => { tlDrag = null; renderTimeline(); });

  tl.addEventListener("click", (e) => {
    if (tlSuppress) { tlSuppress = false; return; }
    const tln = e.target.closest("[data-tline]");
    if (tln) { const ln = lineById(tln.dataset.tline); if (ln) focusLine(ln); return; }  // 타임라인의 대사 줄 누르기 = 그 대사 고르기
    const mark = e.target.closest(".tl-cut[data-i]");
    if (mark) {   // 전환 → 그 전환에서 시작하는 컷 (디졸브·지운 전환이면 그 전환이 들어 있는 컷)
      const i = Number(mark.dataset.i);
      const ci = cutOfTr(i);
      return select(ci >= 0 ? ci : cutAt(pos(trans[i]).start_sec));
    }
    const r = tl.getBoundingClientRect();
    const t = view[0] + ((e.clientX - r.left) / r.width) * (view[1] - view[0]);
    const ci = cutAt(t);
    if (ci !== sel) select(ci, { move: false });
    seek(t);
  });

  // ------------------------------------------------------------ 트랙패드 (맥북 기준, 12-05)
  // 두 손가락 좌우 = 이동 · 위아래 = 페이지 스크롤(가로채지 않음) · 핀치 = 커서 중심 확대·축소(부드럽게).
  // Chrome·Firefox 는 핀치를 ctrlKey 붙은 wheel 로, Safari 는 gesturestart/change(e.scale)로 보낸다. 마우스: ⌘/Ctrl+휠 확대, Shift+휠 이동
  const wheelPx = (e, w) => (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? w : 1);
  let gesturing = false;    // Safari 핀치 중에는 ctrl+wheel 을 무시 (두 번 확대되지 않게)
  // 요소 하나에 트랙패드 조작을 붙인다. get() = [보이는 a, b], set(a, b) = 바꾸기, full = [최소, 최대]
  function trackpad(el, get, set, full) {
    const timeAt = (x) => { const [a, b] = get(); const r = el.getBoundingClientRect(); return a + ((x - r.left) / Math.max(1, r.width)) * (b - a); };
    const zoomAt = (at, factor) => {
      const [a, b] = get();
      const span = b - a, next = span * factor, rel = (at - a) / span;
      set(at - rel * next, at - rel * next + next);
    };
    el.addEventListener("wheel", (e) => {
      const r = el.getBoundingClientRect();
      const k = wheelPx(e, r.width);
      if (e.ctrlKey || e.metaKey) {          // 핀치 · ⌘/Ctrl+휠: 확대·축소
        e.preventDefault();
        if (gesturing) return;
        zoomAt(timeAt(e.clientX), clamp(Math.exp(e.deltaY * k * 0.01), 0.5, 2));
        return;
      }
      const dx = e.deltaX * k, dy = e.deltaY * k;
      const d = Math.abs(dx) > Math.abs(dy) ? dx : e.shiftKey ? dy : 0;
      if (!d) return;                        // 세로 쓸기는 페이지 스크롤
      e.preventDefault();                    // 가로 쓸기: 이동 (브라우저 뒤로 가기 막음)
      const [a, b] = get();
      const [lo, hi] = full();
      if (b - a >= hi - lo - 0.01) return;   // 전체가 보이면 옮길 곳이 없다
      const dt = (d / r.width) * (b - a);
      set(a + dt, b + dt);
    }, { passive: false });
    let g = null;
    el.addEventListener("gesturestart", (e) => { e.preventDefault(); gesturing = true; const [a, b] = get(); g = { span: b - a, at: timeAt(e.clientX) }; });
    el.addEventListener("gesturechange", (e) => {
      e.preventDefault();
      if (!g || !e.scale) return;
      const [a, b] = get();
      zoomAt(g.at, (g.span / e.scale) / (b - a));
    });
    el.addEventListener("gestureend", (e) => { e.preventDefault(); gesturing = false; g = null; });
  }
  trackpad(tl, () => view, (a, b) => { setFit(false); setView(a, b); }, () => [R0, R1]);

  studio.querySelectorAll("[data-zoom]").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.zoom === "fit") { toggleFit(); b.blur(); return; }
    setFit(false);
    const span = Number(b.dataset.zoom);
    if (!span) setView(R0, R1);
    else setView(now - span / 2, now + span / 2);
    b.blur();  // 버튼에 포커스가 남으면 키 단축키가 버튼 쪽으로 간다
  }));

  // ------------------------------------------------------------ 고른 컷 칸
  // 대사의 말한 사람: 지금 이름 · 근거 · 묶음, 수정 모드에서 이 대사만 고치기 (묶음 전체는 "이 컷의 목소리"에서)
  function speakerHtml(ln) {
    if (!cast.length) return "";
    const who = ln.human_speaker ? castName[ln.human_speaker] : ln.speaker;
    const src = ln.human_speaker ? "사람" : ln.speaker_src;
    const opts = cast.map(([id, label]) => `<option value="${esc(id)}"${ln.human_speaker === id ? " selected" : ""}>${esc(label)}</option>`).join("");
    return `<div class="line-speaker small"><span class="dim">말한 사람</span> <b>${esc(who || "모름")}</b>${src ? ` <span class="tag">${esc(src)}</span>` : ""}`
      + `${ln.group != null ? ` <span class="dim">${esc(ln.group)}</span>` : ""}`
      + ` <select class="edit-only" data-speaker="${ln.id}" aria-label="이 대사의 말한 사람 고치기"><option value="">${ln.human_speaker ? "정한 것 지우기" : "이 대사만 고치기"}</option>${opts}</select></div>`;
  }

  // 이 컷의 얼굴: 컷 안에서 찍힌 얼굴 묶음마다 사진 · 지금 배우 · 상태, 수정 모드에서 배우 바꾸기·맞음 (24번, 묶음 전체)
  const faces = data.faces || [];
  const castIds = data.cast_ids || {};
  const faceList = selEl("faces");
  function renderFaces(c) {
    if (!faceList) return;
    const rows = faces.map((f) => ({ f, s: f.samples.find((x) => x.t >= c.start && x.t < c.end) })).filter((x) => x.s);
    if (!rows.length) { faceList.innerHTML = '<li class="dim small">이 컷에서 찾은 얼굴이 없습니다.</li>'; return; }
    faceList.innerHTML = rows.map(({ f, s }) => {
      const opts = cast.map(([id, label]) => `<option value="${esc(castIds[id])}"${f.cast_id === castIds[id] ? " selected" : ""}>${esc(label)}</option>`).join("");
      return `<li class="is-${esc(f.state)}" data-face="${esc(f.id)}">${s.thumb || f.thumb ? `<img src="${esc(s.thumb || f.thumb)}" alt="" loading="lazy">` : ""}`
        + ` <b>${esc(f.name || "모름")}</b> <span class="tag">${esc(f.state_label || f.state || "")}</span>`
        + `${f.state !== "fixed" ? ` <button type="button" class="ebtn edit-only" data-face-ok="${esc(f.id)}" title="이 배우가 맞음 (확정)">맞음</button>` : ""}`
        + ` <select class="edit-only" data-face-cast="${esc(f.id)}" aria-label="배우 바꾸기"><option value="">배우 바꾸기</option>${opts}</select></li>`;
    }).join("");
  }

  async function saveFace(id, castId) {
    const f = faces.find((x) => x.id === id);
    if (!f) return;
    try {
      const res = await post(data.face_url.replace("/characters/0/", `/characters/${encodeURIComponent(id)}/`), castId ? { cast_id: castId } : {});
      const c = res.cast || {};
      f.cast_id = c.id; f.state = res.state; f.state_label = (data.face_states || {})[res.state] || res.state;
      f.name = (c.role || c.actor || "").split("/")[0].trim() || "모름";  // 다른 줄과 같은 모양 (배역 앞 칸, 없으면 배우 이름)
      nowLabel.textContent = `얼굴 ${id} 를 ${f.name}(으)로 정했습니다`;
    } catch (err) {
      nowLabel.textContent = `저장 실패: ${err.message}`;
    }
    if (sel >= 0) renderFaces(cuts[sel]);
  }

  if (faceList) {
    faceList.addEventListener("change", (e) => {
      const s = e.target.closest("select[data-face-cast]");
      if (s && editing && s.value) saveFace(s.dataset.faceCast, s.value);
    });
    faceList.addEventListener("click", (e) => {
      const b = e.target.closest("[data-face-ok]");
      if (b && editing) saveFace(b.dataset.faceOk, null);
    });
  }

  // 이 컷의 목소리: 컷 대사에 나온 묶음마다 이름 · 대사 수 · 누구인지 고르기 (드라마)
  const groups = data.groups || {};
  const voiceList = selEl("voices");
  function renderVoices(c) {
    if (!voiceList) return;
    const by = new Map();
    for (const ln of c.lines) if (ln.group != null) {
      const k = String(ln.group);
      if (!by.has(k)) by.set(k, []);
      by.get(k).push(ln);
    }
    if (!by.size) {
      voiceList.innerHTML = `<li class="dim small">${data.voice_done ? "이 컷 대사에는 목소리 묶음이 없습니다." : "아직 목소리 단계를 안 돌렸어요. \"목소리 다시 정리\"를 누르면 묶어요 (처음엔 몇 분)."}</li>`;
      return;
    }
    voiceList.innerHTML = [...by.entries()].map(([k, lns]) => {
      const g = groups[k] || {};
      const picked = lns.map((ln) => ln.human_speaker).find(Boolean) || "";   // 이 컷에서 사람이 정한 것
      const opts = cast.map(([id, label]) => `<option value="${esc(id)}"${picked === id ? " selected" : ""}>${esc(label)}</option>`).join("");
      return `<li class="${g.name ? "" : "is-unknown"}"><span class="mono dim">${esc(k)}</span> <b>${esc(g.name || "모름")}</b>`
        + ` <span class="dim small">이 컷 ${lns.length}줄 · 전체 ${g.size || lns.length}줄</span>`
        + `${picked ? ` <span class="tag">정함: ${esc(castName[picked] || picked)}</span>` : ""}`
        + ` <select class="edit-only" data-voice="${esc(k)}" aria-label="${esc(k)} 는 누구"><option value="">${picked ? "정한 것 지우기" : "누구인지 고르기"}</option>${opts}</select></li>`;
    }).join("");
  }

  // 한국어가 아닌 대사(일본어 등)는 번역(화면 자막)을 한국어 문장으로 보여 주고 고친다. 원문 오인식은 나중에 따로 (12-04)
  const translated = (ln) => !!ln.subtitle && ln.language && ln.language !== "ko";
  const shownText = (ln) => ln.fixed || (translated(ln) ? ln.subtitle : ln.text);  // api reviews.shown_text 와 같은 규칙
  // 앞 대사에 합쳐져 지운 대사인지: 앞 대사가 아직 이 대사 끝까지 덮을 때만 (되살린 뒤 따로 지우면 그냥 '지움')
  const isMerged = (ln) => {
    const a = ln.removed && ln.merged_into ? lines.find((x) => x.id === ln.merged_into) : null;  // lineById 는 아래에 정의
    return !!a && !a.removed && a.end_sec >= ln.end_sec - 0.005;
  };
  function lineHtml(ln, focus) {
    const tr = translated(ln);
    const main = shownText(ln);
    const origTag = tr ? `원문 (${esc(ln.language)})` : "ASR 원문";
    const tags = (ln.added ? '<span class="tag is-added">사람이 추가</span> ' : "")
      + (ln.removed ? `<span class="tag is-removed">${isMerged(ln) ? "앞 대사에 합침" : "지움"}</span><span class="dim small edit-only"> 눌러서 고치면 되살아남</span> ` : "")
      + (!ln.added && (ln.start_sec !== ln.asr_start || ln.end_sec !== ln.asr_end) ? '<span class="tag is-moved">시간 고침</span> ' : "");
    const text = `<p class="line-src">${tags}${esc(main)}</p>`
      + (ln.fixed || tr ? `<div class="line-asr"><span class="tag">${origTag}</span><span>${esc(ln.text)}</span></div>` : "")
      + (ln.fixed && tr ? `<div class="line-asr"><span class="tag">번역</span><span>${esc(ln.subtitle)}</span></div>` : "")
      + (!tr && ln.subtitle ? `<div class="line-asr"><span class="tag">화면 자막</span><span>${esc(ln.subtitle)}</span></div>` : "");
    const timeRow = ["start", "end"].map((k) => {
      const v = k === "start" ? ln.start_sec : ln.end_sec;
      return `<label class="time-field"><span class="dim">${k === "start" ? "시작" : "끝"}</span>`
        + `<input type="number" step="0.1" min="0" data-time="${k}" value="${v.toFixed(2)}" aria-label="${k === "start" ? "시작" : "끝"} 초">`
        + `<button type="button" class="ebtn" data-time-now="${k}" title="재생 위치로">재생 위치</button></label>`;
    }).join("");
    const editor = editingLine === ln.id
      ? `<div class="edit-box"><textarea rows="2" data-text="${ln.id}">${esc(main)}</textarea>`
        + `<div class="time-row">${timeRow}${!ln.added && (ln.start_sec !== ln.asr_start || ln.end_sec !== ln.asr_end)
          ? `<button type="button" class="ebtn" data-time-reset title="ASR 시간 ${mmss(ln.asr_start)}~${mmss(ln.asr_end)}">ASR 시간으로</button>` : ""}</div>`
        + `<div class="edit-actions"><span class="dim small">Enter 저장(통과로) · Esc 닫기</span><span class="edit-buttons">`
        + `${ln.fixed ? `<button type="button" class="btn small ghost" data-revert="${ln.id}">${tr ? "번역으로" : "원문으로"}</button>` : ""}`
        + `<button type="button" class="btn small" data-save="${ln.id}">저장</button></span></div></div>`
      : "";
    return `<li class="review-item review-line${focus ? " is-focus" : ""}${ln.verdict ? ` is-${ln.verdict}` : ""}${ln.removed ? " is-removed" : ""}" data-line="${ln.id}">`
      + `<button type="button" class="ebtn mono" data-play-line="${ln.id}" title="이 대사만 재생">${mmss(ln.start_sec)}</button>`
      + `<div class="line-body">${text}`
      + `${speakerHtml(ln)}${editor}</div>`
      + `<span class="review-verdict edit-only"><button type="button" class="vbtn v-pass" data-line-verdict="pass" aria-pressed="${ln.verdict === "pass"}" title="통과 (2, 다시 누르면 지움)">통과</button>`
      + `<button type="button" class="ebtn" data-edit-line="${ln.id}" title="문장 · 시간 고치기 (e)">고치기</button>`
      + `${ln.added ? "" : `<button type="button" class="ebtn" data-merge title="다음 대사를 이 대사에 붙이기 (다음 대사는 지움 표시)">다음과 합치기</button>`}`
      + `${ln.added ? `<button type="button" class="ebtn" data-remove-added="${ln.id}" title="추가한 대사 지우기">지우기</button>`
        : `<button type="button" class="ebtn" data-remove title="${ln.removed ? "지움 표시 풀기" : "지움 표시 (분석 결과는 그대로)"}">${ln.removed ? "되살리기" : "지우기"}</button>`}</span></li>`;
  }

  function renderSel() {
    if (typeof renderStrip === "function") renderStrip();
    selEl("empty").hidden = sel >= 0;
    selBody.hidden = sel < 0;
    if (sel < 0) { selEl("pos").textContent = ""; return; }
    const c = cuts[sel];
    const its = items(c);
    fi = clamp(fi, 0, Math.max(0, its.length - 1));
    selEl("pos").textContent = `${sel + 1} / ${cuts.length}`;
    selEl("clock").textContent = `${mmss(c.start)} ~ ${mmss(c.end)}`;
    const meta = selBox.querySelector('[data-item="cut"]');
    const tr = c.tr !== null ? trans[c.tr] : null;
    meta.querySelectorAll(".cut-edit, .cut-verdict").forEach((el) => { el.hidden = !tr; });
    const k = selEl("kind");
    if (tr) {
      const dur = tr.end_sec - tr.start_sec;
      k.className = `kchip is-${tr.kind}`;
      k.textContent = `#${tr.id} ${KIND_KO[tr.kind] || tr.kind}${dur > 0.05 ? ` ${dur.toFixed(1)}초` : ""}`;
    } else {
      k.className = "kchip";
      k.textContent = c.addedId !== null ? "추가한 전환에서 시작" : "영상 처음";
    }
    selEl("black").hidden = !(tr && tr.black);
    const s = segAt(c.start + 0.01);
    selEl("scene").textContent = s && s.kind ? `${kindLabel(s.kind)}${s.game_start ? ` · 경기 ${s.game_start}` : ""}` : "";
    const fx = selEl("fix");
    fx.textContent = tr ? fixText(tr.fix) : "";
    fx.hidden = !(tr && tr.fix);
    meta.querySelector('[data-edit="clear"]').hidden = !(tr && tr.fix);
    meta.querySelectorAll(".vbtn").forEach((b) => b.setAttribute("aria-pressed", String(!!tr && b.dataset.verdict === tr.verdict)));

    meta.classList.toggle("is-pass", !!tr && tr.verdict === "pass");
    selBox.classList.toggle("is-pass", !!tr && tr.verdict === "pass");  // 전환 맞음이면 칸 전체를 초록으로 (12-05)
    if (strip) strip.classList.toggle("is-pass", !!tr && tr.verdict === "pass");
    meta.classList.toggle("is-fail", !!tr && tr.verdict === "fail");
    renderFaces(c);
    renderVoices(c);
    const pp = document.getElementById("cut-people-pos");
    if (pp) pp.textContent = `${sel + 1} / ${cuts.length} · ${mmss(c.start)} ~ ${mmss(c.end)}`;
    // 고른 대사 하나만 아래 편집 칸에 (수정 모드면 문장·시간 칸이 늘 열려 있다)
    const fl = c.lines[fi] || null;
    editingLine = editing && fl ? fl.id : null;
    selEl("lines-n").textContent = c.lines.length ? `대사 ${c.lines.length}줄${fl ? ` 중 ${fi + 1}번째` : ""}` : "대사 없음";
    lineList.innerHTML = fl ? lineHtml(fl, true)
      : `<li class="dim small">이 컷에는 대사가 없습니다${editing ? " · 재생하며 [ 시작 · ] 끝으로 추가" : ""}.</li>`;
    const ta = lineList.querySelector("textarea[data-text]");
    if (ta && wantFocus) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
    wantFocus = false;
  }

  // 대사 하나 고르기 (타임라인 · 스트립에서 누를 때): 그 대사가 든 컷으로 옮기고 그 대사를 고른다
  function focusLine(ln, { play = false } = {}) {
    const ci = cuts.findIndex((c) => c.lines.includes(ln));
    if (ci < 0) return;
    if (ci !== sel) { select(ci, { move: false }); }
    fi = cuts[ci].lines.indexOf(ln);
    renderSel();
    renderTimeline();
    if (play) playRange(Math.max(R0, ln.start_sec - 0.2), ln.end_sec + 0.2);
    else seek(ln.start_sec);
    if (ln.removed) {  // 지운 대사를 누르면 바로 고치기: 수정 모드를 켜고 문장 칸에 커서 (저장하면 되살아남, 12-05)
      if (!editing) setMode(true);
      wantFocus = true;
      renderSel();
      nowLabel.textContent = "지운 대사입니다. 고쳐서 저장(Enter)하면 되살아납니다";
    }
  }

  function focusItem() {
    const el = selBox.querySelector(".review-item.is-focus");
    if (el) el.scrollIntoView({ block: "nearest" });
  }

  // 고른 컷 구간 + 앞뒤 여유 (전환이 보이게)
  function fitView() {
    if (sel < 0) return;
    const c = cuts[sel];
    const m = Math.max(1, (c.end - c.start) * 0.15);
    setView(c.start - m, c.end + m);
  }

  function setFit(on) {
    fit = on;
    const b = studio.querySelector('[data-zoom="fit"]');
    if (b) b.setAttribute("aria-pressed", String(fit));
  }

  function toggleFit() {
    setFit(!fit);
    if (fit) fitView(); else setView(R0, R1);
  }

  // 컷 고르기. move 면 그 컷 시작으로 간다: 재생 중이면 멈추지 않고 거기서 이어서 재생
  function select(i, { move = true } = {}) {
    if (!cuts.length) return;
    sel = clamp(i, 0, cuts.length - 1);
    fi = 0;
    editingLine = null;
    renderSel();
    const c = cuts[sel];
    if (fit) fitView(); else showInView(c.start);
    renderTimeline();
    if (move) {
      stopAt = null;
      seek(c.start);
    }
  }

  // 재생이 다음 컷으로 넘어가면 칸(대사·목소리)도 그 컷으로. 문장을 고치는 중이면 따라가지 않는다
  function follow() {
    if (lineList.contains(document.activeElement) || !cuts.length) return;  // 문장을 쓰는 중이면 따라가지 않는다
    const ci = cutAt(now);
    if (ci === sel) return;
    sel = ci;
    fi = 0;
    renderSel();
    if (fit) fitView(); else renderTimeline();
  }

  // 다음·이전 컷: 대사가 있고 거르기에 맞는 컷만. 아직 고른 컷이 없으면 지금 위치 기준
  function step(dir) {
    const ok = cuts.map((c, i) => (matches(c) ? i : -1)).filter((i) => i >= 0);
    if (!ok.length) { nowLabel.textContent = "거르기에 맞는 컷이 없습니다"; return; }
    const cur = sel >= 0 ? sel : cutAt(now) - (dir > 0 ? 0.5 : -0.5);
    const i = dir > 0 ? ok.find((x) => x > cur) : [...ok].reverse().find((x) => x < cur);
    if (i === undefined) { nowLabel.textContent = dir > 0 ? "마지막 컷입니다" : "첫 컷입니다"; return; }
    select(i);
  }

  function moveFocus(d) {
    if (sel < 0) return;
    const n = items(cuts[sel]).length;
    if (!n) return;
    fi = clamp(fi + d, 0, n - 1);
    editingLine = null;
    renderSel();
    focusItem();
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
    nowLabel.innerHTML = s && s.kind
      ? `<span class="kchip ${kindClass(s.kind)}">${esc(kindLabel(s.kind))}</span>`
        + (s.game_start ? ` <span class="dim small mono">경기 ${esc(s.game_start)}~${esc(s.game_end || "")}</span>` : "")
      : "";
    renderHead();
  }

  // 재생: 소리를 켠 상태로 (브라우저가 막으면 이유를 보여 준다). 배속 4× 이상은 브라우저가 소리를 끈다
  function start() {
    if (!player) return;
    if (!soundOff) player.muted = false;
    if (player.volume === 0) player.volume = 1;
    const p = player.play();
    if (p && p.catch) p.catch((err) => { nowLabel.textContent = `재생 못 함: ${err.message}`; });
  }

  let soundOff = false;
  function toggleMute() {
    if (!player) return;
    soundOff = !soundOff;
    player.muted = soundOff;
    showMute();
  }
  function showMute() {
    const b = btn("mute");
    if (!b || !player) return;
    const off = player.muted || player.volume === 0;
    b.textContent = off ? "소리 꺼짐" : "소리 켬";
    b.classList.toggle("is-off", off);
  }

  function playRange(a, b) {
    if (!player) return;
    seek(a);
    stopAt = b;
    start();
  }

  function playAround() {   // 고른 컷의 시작 전환 앞뒤
    if (!player || sel < 0) return;
    const c = cuts[sel];
    playRange(Math.max(R0, c.start - LEAD), c.start + LEAD);
  }

  function toggle() {   // 재생·정지. 컷 끝에서 멈추지 않고 다음 컷으로 이어진다 (칸도 따라 바뀜)
    if (!player) return;
    if (!player.paused) { player.pause(); return; }
    stopAt = null;
    start();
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
    if (RATES[rateIdx] >= 4) nowLabel.textContent = "4× 이상은 브라우저가 소리를 끕니다";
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
      follow();
      if (!fit && (now > view[1] || now < view[0])) showInView(now);
      update();
      requestAnimationFrame(loop);
    };
    player.addEventListener("play", () => { btn("toggle").textContent = "정지"; requestAnimationFrame(loop); });
    player.addEventListener("pause", () => { btn("toggle").textContent = "재생"; now = player.currentTime; update(); });
    player.addEventListener("seeked", () => { now = player.currentTime; update(); });
    player.addEventListener("volumechange", showMute);
    showMute();
  } else {
    ["toggle", "around", "rate", "mute"].forEach((a) => { btn(a).disabled = true; });
  }

  const controls = { prev: () => step(-1), next: () => step(1), toggle, around: playAround, rate: cycleRate, mute: toggleMute,
    addcut: () => (editing ? addHere() : (nowLabel.textContent = "수정 모드(q)에서 컷을 나눌 수 있습니다")) };
  Object.entries(controls).forEach(([act, fn]) => btn(act).addEventListener("click", (e) => {
    fn();
    e.currentTarget.blur();  // 버튼에 포커스가 남으면 키 단축키가 버튼 쪽으로 간다
  }));

  document.addEventListener("keydown", (e) => {
    // 입력칸에서는 그쪽 기본 동작(입력 · 글자 되돌리기)을 그대로 둔다
    if (e.target.closest("input, textarea, select, [contenteditable]")) return;
    if ((e.metaKey || e.ctrlKey) && e.code === "KeyZ" && !e.shiftKey && !e.altKey) {  // ⌘Z 되돌리기 (수정 모드)
      if (!editing) return;
      e.preventDefault();
      if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
      undo();
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    // 링크·버튼에 포커스가 있으면 그쪽 기본 동작(이동·제출)을 그대로 둔다
    if (e.target.closest("a, button, summary, [role=button]")) return;
    // 한글 입력 상태에서도 되게 e.key 대신 e.code
    const acts = {
      ArrowLeft: () => step(-1), ArrowRight: () => step(1), ArrowUp: () => moveFocus(-1), ArrowDown: () => moveFocus(1),
      Space: toggle, Enter: playAround, KeyS: cycleRate, KeyV: toggleMute, KeyF: toggleFit, Comma: () => nudge(-FRAME), Period: () => nudge(FRAME),
      KeyQ: () => setMode(!editing),
    };
    // 1 = 지금 컷 전환 맞음, 2 = 고른 대사 통과 (12-05: 불통·틀림은 쓰지 않아 키에서 뺌), 0 = 고른 칸 판정 지우기, A = 여기서 컷 나누기
    const editActs = { Digit1: judgeCut, Digit2: judgeLine, Digit0: () => judgeFocused(null), KeyA: addHere,
      KeyM: () => editSel("move"), KeyK: () => editSel("kind"), KeyX: () => editSel("remove"),
      KeyE: editFocused, KeyD: deleteFocused, Delete: deleteFocused, Backspace: deleteFocused,
      BracketLeft: () => markLine("start"), BracketRight: () => markLine("end") };
    if (editing) Object.assign(acts, editActs);
    else if (e.code === "Digit1" || e.code === "Digit2") nowLabel.textContent = "수정 모드(q)를 켜면 1 · 2 로 통과를 매깁니다";
    const act = acts[e.code];
    if (!act) return;
    e.preventDefault();
    act();
  });

  // ------------------------------------------------------------ 저장 — 컷은 api 19~22번, 대사는 13번 (ui 뷰가 넘긴다)
  const csrf = (document.querySelector(".cut-review-bar input[name=csrfmiddlewaretoken]") || {}).value;
  const summaryEl = document.getElementById("cut-review-summary");
  const lineSummaryEl = document.getElementById("line-review-summary");
  const addedList = document.getElementById("cut-added-list");
  const applyBtn = document.getElementById("cut-apply");

  async function post(url, fields) {
    const r = await fetch(url, { method: "POST", body: new URLSearchParams(fields),
      headers: { "X-CSRFToken": csrf || "", Accept: "application/json" }, credentials: "same-origin" });
    const res = await r.json();
    if (!r.ok) throw new Error(res.error || r.status);
    return res;
  }

  function showSummary(s) {
    if (!s) return;
    summaryEl.innerHTML = `전환 ${s.pass}/${s.total} · <span class="v-pass">맞음 ${s.pass}</span> · <span class="gold">고침 ${s.fixed || 0} · 추가 ${s.added || 0}</span>`;
  }

  function showLineSummary() {
    const pass = lines.filter((x) => x.verdict === "pass").length;
    lineSummaryEl.innerHTML = `대사 ${pass}/${lines.length} · <span class="v-pass">통과 ${pass}</span> · <span class="gold">고침 ${lines.filter((x) => x.fixed).length}`
      + ` · 추가 ${lines.filter((x) => x.added).length} · 지움 ${lines.filter((x) => x.removed).length}</span>`;
  }

  function fixText(fix) {
    if (!fix) return "";
    return fix.removed ? "전환 아님" : `→ ${mmss(fix.start_sec)} ${KIND_KO[fix.kind] || fix.kind}`;
  }

  // 전환이 바뀌면 컷을 다시 나누고, 고른 컷은 같은 전환에서 시작하는 컷(없으면 원래 시작 시각이 든 컷)으로
  function repaint(trIdx, keepAt) {
    buildCuts();
    if (sel >= 0) {
      const ci = trIdx !== undefined ? cutOfTr(trIdx) : -1;
      const nextSel = ci >= 0 ? ci : cutAt(keepAt !== undefined ? keepAt : now);
      if (nextSel !== sel) { sel = nextSel; fi = 0; }
    }
    renderSel();
    renderTimeline();
  }

  // 전환 하나 저장: fields 는 {verdict} · {fix} 중 보낼 것만. 먼저 그리고, 실패하면 되돌린다
  // 컷 검수 저장. 저장했으면 true, 실패했으면 false
  async function save(i, fields) {
    const tr = trans[i];
    const keepAt = sel >= 0 ? cuts[sel].start + 0.01 : undefined;
    const prev = { verdict: tr.verdict || null, fix: tr.fix || null };
    if ("verdict" in fields) tr.verdict = fields.verdict;
    if ("fix" in fields) tr.fix = fields.fix;
    repaint(i, keepAt);
    try {
      const body = {};
      if ("verdict" in fields) body.verdict = fields.verdict || "";
      if ("fix" in fields) body.fix = JSON.stringify(fields.fix);
      const res = await post(data.review_url.replace("/cuts/0/", `/cuts/${tr.id}/`), body);
      tr.verdict = res.verdict;
      tr.fix = res.fix;   // 서버가 채운 값 (원래와 같으면 null)
      repaint(i, keepAt);
      showSummary(res.summary);
      const back = {};
      if ("verdict" in fields) back.verdict = prev.verdict;
      if ("fix" in fields) back.fix = prev.fix;
      pushUndo("verdict" in fields ? "컷 통과·불통" : "전환 고치기", () => save(i, back));
    } catch (err) {
      Object.assign(tr, prev);
      repaint(i, keepAt);
      nowLabel.textContent = `저장 실패: ${err.message}`;
      return false;
    }
    return true;
  }

  // 대사 하나 저장 (action: verdict · save · revert · speaker). 먼저 그리고, 실패하면 되돌린다
  // 저장했으면 true, 실패했으면 false (되돌리기 → 통과처럼 차례로 저장할 때 앞이 실패하면 멈춘다)
  async function saveLine(ln, fields, optimistic = {}) {
    const prev = { verdict: ln.verdict, fixed: ln.fixed, human_speaker: ln.human_speaker, text: ln.text,
      start_sec: ln.start_sec, end_sec: ln.end_sec, removed: ln.removed, merged_into: ln.merged_into };
    Object.assign(ln, optimistic);
    renderSel(); renderTimeline(); showLineSummary();
    try {
      const url = ln.added ? data.line_added_url.replace("/added/0/", `/added/${ln.added}/`)  // 사람이 추가한 대사 (27번)
        : data.line_url.replace("/lines/0/", `/lines/${ln.id}/`);
      const res = await post(url, fields);
      const r = res.review || {};
      ln.verdict = r.verdict || null;
      ln.fixed = ln.added ? null : r.text || null;  // 추가한 대사는 문장 자체를 고친다
      if (ln.added) { ln.text = res.text; ln.start_sec = res.start_sec; ln.end_sec = res.end_sec; } else applyReview(ln, r);
      ln.human_speaker = r.speaker || null;
    } catch (err) {
      Object.assign(ln, prev);
      nowLabel.textContent = `저장 실패: ${err.message}`;
      renderSel(); renderTimeline(); showLineSummary();
      return false;
    }
    if (ln.start_sec !== prev.start_sec || ln.end_sec !== prev.end_sec) relayout(ln);  // 시간이 바뀌면 컷을 다시 나눈다 (가장 많이 겹치는 컷)
    renderSel(); renderTimeline(); showLineSummary();
    if (!undoing && !batching) {
      const top = undoStack[undoStack.length - 1];
      if (top && top.ln === ln && Date.now() - top.t < 1500) top.t = Date.now();
      else pushUndo(LINE_ACT[fields.action] || "대사 저장", () => restoreLine(ln, prev), ln);
    }
    return true;
  }
  const LINE_ACT = { verdict: "통과·불통", save: "문장 고치기", revert: "원문으로", speaker: "말한 사람", time: "시간 고치기", remove: "지우기" };

  // 대사를 예전 모습(prev)으로: 다른 칸만 차례로 저장한다 (되돌리기)
  async function restoreLine(ln, prev) {
    if (!!ln.removed !== !!prev.removed
        && !(await saveLine(ln, { action: "remove", removed: prev.removed ? "1" : "0" }, { removed: !!prev.removed }))) return false;
    if (Math.abs(ln.start_sec - prev.start_sec) > 0.0005 || Math.abs(ln.end_sec - prev.end_sec) > 0.0005) {
      const asr = !ln.added && prev.start_sec === ln.asr_start && prev.end_sec === ln.asr_end;  // ASR 시간이었으면 고친 시간을 지운다
      const f = asr ? { action: "time", start_sec: "", end_sec: "" } : { action: "time", start_sec: prev.start_sec, end_sec: prev.end_sec };
      if (!(await saveLine(ln, f, { start_sec: prev.start_sec, end_sec: prev.end_sec }))) return false;
    }
    if (ln.added ? ln.text !== prev.text : (ln.fixed || null) !== (prev.fixed || null)) {
      const f = ln.added || prev.fixed ? { action: "save", text: ln.added ? prev.text : prev.fixed } : { action: "revert", asr_text: ln.text };
      if (!(await saveLine(ln, f, ln.added ? { text: prev.text } : { fixed: prev.fixed || null }))) return false;
    }
    if ((ln.verdict || null) !== (prev.verdict || null)
        && !(await saveLine(ln, { action: "verdict", verdict: prev.verdict || "" }, { verdict: prev.verdict || null }))) return false;
    if ((ln.human_speaker || "") !== (prev.human_speaker || "")
        && !(await saveLine(ln, { action: "speaker", speaker: prev.human_speaker || "" }, { human_speaker: prev.human_speaker || null }))) return false;
    return true;
  }

  // ------------------------------------------------------------ 되돌리기 (⌘Z / Ctrl+Z, 수정 모드). 저장한 것을 거꾸로 다시 저장한다
  const undoStack = [];
  let undoing = false;
  let batching = false;  // 여러 저장을 되돌리기 하나로 묶는 중 (setRemoved)
  function pushUndo(label, fn, ln = null) {
    if (undoing) return;
    undoStack.push({ label, fn, ln, t: Date.now() });
    if (undoStack.length > 100) undoStack.shift();
  }
  async function undo() {
    const u = undoStack.pop();
    if (!u) { nowLabel.textContent = "되돌릴 것이 없습니다"; return; }
    if (undoing) { undoStack.push(u); return; }
    undoing = true;
    try {
      const ok = await u.fn();
      if (ok !== false) nowLabel.textContent = `되돌렸습니다: ${u.label}`;
      else undoStack.push(u);  // 실패하면 다시 시도할 수 있게 남긴다
    } finally {
      undoing = false;
    }
  }

  // api 검수 값 → 대사 (시간은 고친 것이 없으면 ASR 시간)
  function applyReview(ln, r) {
    ln.start_sec = r.start_sec != null ? r.start_sec : ln.asr_start;
    ln.end_sec = r.end_sec != null ? r.end_sec : ln.asr_end;
    ln.removed = !!r.removed;
    ln.merged_into = r.merged_into || null;
  }
  function relayout(ln) {
    lines.sort((a, b) => a.start_sec - b.start_sec);
    buildCuts();
    sel = Math.max(0, cuts.findIndex((c) => c.lines.includes(ln)));
    fi = Math.max(0, items(cuts[sel]).findIndex((it) => it.ln === ln));
  }

  // 문장 칸의 시간 칸 읽기 → {s, e} · 칸이 없으면 null · 잘못된 값이면 {error}.
  // 저장 전에 먼저 읽는다 (저장할 때마다 편집 칸을 다시 그려서 고치던 값이 지워짐, 12-05 코드 리뷰)
  function readTimes() {
    const box = lineList.querySelector(".edit-box");
    const inp = (k) => box && box.querySelector(`[data-time="${k}"]`);
    if (!inp("start") || !inp("end")) return null;
    const raw = { s: inp("start").value.trim(), e: inp("end").value.trim() };
    if (!raw.s || !raw.e) return { error: "시작 · 끝 시간을 넣으세요" };  // Number("") 는 0 이라 0:00 으로 저장되던 것
    const s = Math.round(Number(raw.s) * 1000) / 1000, e = Math.round(Number(raw.e) * 1000) / 1000;
    if (!(s >= 0)) return { error: "시작 시간은 0 이상의 숫자입니다" };
    if (!(e > s)) return { error: "끝 시간은 시작보다 뒤여야 합니다" };
    return { s, e };
  }

  // 읽어 둔 시간 → 저장 (바뀐 것만). 실패하면 false
  async function saveTime(ln, t) {
    if (!t) return true;
    if (Math.abs(t.s - ln.start_sec) < 0.005 && Math.abs(t.e - ln.end_sec) < 0.005) return true;
    return saveLine(ln, { action: "time", start_sec: t.s, end_sec: t.e }, { start_sec: t.s, end_sec: t.e });
  }

  // 지움 표시 켜고 끄기. 앞 대사에 합쳐진 대사를 되살리면 앞 대사에 붙인 문장과 늘린 끝 시간도 되돌리고, 되돌리기(⌘Z)는 한 번에
  async function setRemoved(ln, removed) {
    const a = !removed && ln.merged_into ? lineById(ln.merged_into) : null;
    if (!a || a.removed || !isMerged(ln)) return saveLine(ln, { action: "remove", removed: removed ? "1" : "0" }, { removed });
    const snap = (x) => ({ verdict: x.verdict, fixed: x.fixed, text: x.text, human_speaker: x.human_speaker,
      start_sec: x.start_sec, end_sec: x.end_sec, removed: x.removed, merged_into: x.merged_into });
    const prevA = snap(a), prevB = snap(ln);
    batching = true;
    try {
      if (!(await saveLine(ln, { action: "remove", removed: "0" }, { removed: false }))) return false;
      const tail = ` ${shownText(ln)}`;
      if (a.fixed && a.fixed.endsWith(tail)) {  // 합칠 때 붙인 문장 떼기
        const base = a.fixed.slice(0, -tail.length);
        const orig = translated(a) ? a.subtitle : a.text;
        await saveLine(a, base === orig ? { action: "revert", asr_text: a.text } : { action: "save", text: base },
          { fixed: base === orig ? null : base });
      }
      if (a.end_sec > ln.start_sec + 0.005 && a.end_sec > a.asr_end + 0.005)  // 합칠 때 늘린 끝 → ASR 끝
        await saveLine(a, { action: "time", end_sec: "" }, { end_sec: a.asr_end });
    } finally {
      batching = false;
    }
    pushUndo("되살리기", async () => (await restoreLine(a, prevA)) && restoreLine(ln, prevB), ln);
    return true;
  }

  async function mergeNext(ln) {
    const snap = (x) => ({ verdict: x.verdict, fixed: x.fixed, text: x.text, human_speaker: x.human_speaker,
      start_sec: x.start_sec, end_sec: x.end_sec, removed: x.removed });
    const before = lines.filter((x) => !x.added).map((x) => [x, snap(x)]);
    let mergedLn = null;
    try {
      const res = await post(data.line_url.replace("/lines/0/", `/lines/${ln.id}/`), { action: "merge" });
      for (const k of ["line", "merged"]) {
        const x = lineById(res[k].id);
        if (k === "merged") mergedLn = x;
        const r = res[k].review || {};
        x.fixed = r.text || null;
        x.verdict = r.verdict || null;
        applyReview(x, r);
      }
    } catch (err) {
      nowLabel.textContent = `합치기 실패: ${err.message}`;
      return;
    }
    editingLine = null;
    relayout(ln);
    renderSel(); renderTimeline(); showLineSummary();
    nowLabel.textContent = "다음 대사를 이 대사에 합쳤습니다 (⌘Z 되돌리기)";
    const prevA = (before.find(([x]) => x === ln) || [])[1];
    const prevB = (before.find(([x]) => x === mergedLn) || [])[1];
    pushUndo("합치기", async () => (await restoreLine(mergedLn, prevB)) && restoreLine(ln, prevA));
  }

  // 고른 항목(컷 또는 대사)에 통과·불통. 매기면 다음 항목, 마지막이면 다음 컷
  // 저장을 기다리지 않고 바로 다음 칸으로 (빠르게 매기도록). 저장이 실패하면 그 칸으로 돌아온다 (12-04 코드 리뷰)
  async function judgeFocused(verdict) {
    if (sel < 0) return;
    const its = items(cuts[sel]);
    const it = its[fi];
    if (!it) return;
    const at = { sel, fi };
    const saving = it.kind === "cut" ? save(cuts[sel].tr, { verdict })
      : saveLine(it.ln, { action: "verdict", verdict: verdict || "" }, { verdict });
    if (verdict) {
      if (fi < its.length - 1) { fi += 1; renderSel(); focusItem(); } else step(1);
    }
    if (await saving) return;
    const msg = nowLabel.textContent;  // "저장 실패: …" 를 남긴다
    if (sel !== at.sel) select(at.sel, { move: false });
    fi = at.fi; renderSel(); focusItem();
    nowLabel.textContent = `${msg} · 그 칸으로 돌아왔습니다`;
  }

  // 1: 지금 고른 컷의 시작 전환을 맞음으로 (다시 누르면 지움). 컷 탭이면 다음 컷으로
  function judgeCut() {
    if (sel < 0) return;
    const tr = cuts[sel].tr;
    if (tr === null) { nowLabel.textContent = "이 컷은 영상 처음(또는 추가한 전환)에서 시작해 판정할 전환이 없습니다"; return; }
    const v = trans[tr].verdict === "pass" ? null : "pass";
    save(tr, { verdict: v });

  }
  // 2: 고른 대사 통과 → 다음 대사 (마지막이면 다음 컷)
  function judgeLine() {
    const it = sel >= 0 ? items(cuts[sel])[fi] : null;
    if (!it) { nowLabel.textContent = "통과할 대사를 누르거나 ↑ ↓ 로 고르세요"; return; }
    judgeFocused(it.ln.verdict === "pass" ? null : "pass");
  }

  function editFocused() {
    if (sel < 0) return;
    const it = items(cuts[sel])[fi];
    if (!it || it.kind !== "line") { nowLabel.textContent = "고칠 대사를 ↑ ↓ 로 고르세요"; return; }
    if (!editing) { nowLabel.textContent = "수정 모드(q)를 켜면 고칠 수 있습니다"; return; }
    wantFocus = true;
    renderSel();
  }

  // ------------------------------------------------------------ 빠진 대사 추가 (26번, 12-04)
  // 재생하며 [ 로 시작, ] 로 끝을 재생 위치에 찍으면 고른 컷 칸에 새 대사 칸이 열린다. ] 만 누르면 2초 전부터
  const newBox = selEl("new");
  let draft = null;  // {start, end}
  function markLine(which) {
    const t = Math.round(now * 1000) / 1000;
    if (which === "start") draft = { start: t, end: null };
    else if (!draft || t <= draft.start) draft = { start: Math.max(R0, Math.round((t - 2) * 1000) / 1000), end: t };
    else draft.end = t;
    const ci = cutAt(draft.start);
    if (ci !== sel) select(ci, { move: false });
    renderDraft(which === "end");
    nowLabel.textContent = which === "start" ? `새 대사 시작 ${mmss(t)} · 끝에서 ] ` : "새 대사 문장을 쓰고 Enter";
  }
  function renderDraft(focus) {
    if (!newBox) return;
    newBox.hidden = !draft;
    if (!draft) { newBox.innerHTML = ""; return; }
    const opts = cast.map(([id, label]) => `<option value="${esc(id)}">${esc(label)}</option>`).join("");
    newBox.innerHTML = `<div class="new-line-head mono small">새 대사 ${mmss(draft.start)} ~ ${draft.end !== null ? mmss(draft.end) : "(끝 ] , 없으면 +2초)"}</div>`
      + `<textarea rows="2" data-new-line placeholder="들리는 대사를 쓰세요"></textarea>`
      + `<div class="edit-actions"><span class="dim small">[ 시작 · ] 끝 (재생 위치) · Enter 저장 · Esc 취소</span><span class="edit-buttons">`
      + `${cast.length ? `<select data-new-speaker aria-label="말한 사람"><option value="">말한 사람 모름</option>${opts}</select>` : ""}`
      + `<button type="button" class="btn small ghost" data-new-cancel>취소</button><button type="button" class="btn small" data-new-save>추가</button></span></div>`;
    if (focus) newBox.querySelector("textarea").focus();
  }
  async function saveDraft() {
    const text = newBox.querySelector("textarea").value.trim();
    if (!text) { nowLabel.textContent = "대사 문장을 쓰세요"; return; }
    const sp = newBox.querySelector("[data-new-speaker]");
    const fields = { start_sec: draft.start, text, speaker: sp ? sp.value : "" };
    if (draft.end !== null) fields.end_sec = draft.end;
    const ln = await addLine(fields);
    if (!ln) return;
    draft = null;
    renderDraft();
    pushUndo("대사 추가", () => removeAddedLine(ln));
  }
  // 대사 추가 (26번) → 목록에 넣고 그 칸을 고른다. 실패하면 null
  async function addLine(fields) {
    let ln;
    try {
      ln = await post(data.line_add_url, fields);
    } catch (err) {
      nowLabel.textContent = `추가 실패: ${err.message}`;
      return null;
    }
    lines.push(ln);
    lines.sort((a, b) => a.start_sec - b.start_sec);
    buildCuts();
    sel = Math.max(0, cuts.findIndex((c) => c.lines.includes(ln)));
    fi = Math.max(0, items(cuts[sel]).findIndex((it) => it.ln === ln));
    renderSel(); renderTimeline(); showLineSummary();
    nowLabel.textContent = `대사를 추가했습니다 (${mmss(ln.start_sec)})`;
    return ln;
  }
  async function removeAddedLine(ln) {
    try {
      await post(data.line_added_url.replace("/added/0/", `/added/${ln.added}/`), { action: "remove" });
    } catch (err) {
      nowLabel.textContent = `지우기 실패: ${err.message}`;
      return false;
    }
    lines.splice(lines.indexOf(ln), 1);
    editingLine = null;
    buildCuts();
    if (sel >= cuts.length) sel = cuts.length - 1;
    fi = clamp(fi, 0, Math.max(0, items(cuts[sel]).length - 1));
    renderSel(); renderTimeline(); showLineSummary();
    nowLabel.textContent = "추가한 대사를 지웠습니다 (⌘Z 되돌리기)";
    // 되돌리기: 같은 시간·문장·말한 사람으로 다시 추가 (번호는 새로)
    pushUndo("추가한 대사 지우기", async () => {
      const back = await addLine({ start_sec: ln.start_sec, end_sec: ln.end_sec, text: ln.text, speaker: ln.human_speaker || "" });
      if (back && ln.verdict !== back.verdict) await saveLine(back, { action: "verdict", verdict: ln.verdict || "" }, { verdict: ln.verdict });
    });
    return true;
  }
  if (newBox) {
    newBox.addEventListener("click", (e) => {
      if (e.target.closest("[data-new-save]")) saveDraft();
      if (e.target.closest("[data-new-cancel]")) { draft = null; renderDraft(); }
    });
    newBox.addEventListener("keydown", (e) => {
      if (!e.target.closest("textarea")) return;
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); saveDraft(); }
      if (e.key === "Escape") { e.preventDefault(); draft = null; renderDraft(); }
    });
  }

  const lineById = (id) => lines.find((x) => String(x.id) === String(id));  // 사람이 추가한 대사는 "a<추가 id>"

  async function saveText(id) {
    const ln = lineById(id);
    const ta = lineList.querySelector(`textarea[data-text="${id}"]`);
    const text = ta ? ta.value.trim() : "";
    if (!ln || !text) return;
    const times = readTimes();  // 저장하면 편집 칸을 다시 그리므로 먼저 읽는다
    if (times && times.error) { nowLabel.textContent = times.error; return; }
    // 지운 대사를 고쳐 저장하면 되살린다 (12-05: 컷 경계가 애매해 지웠던 대사를 다시 고쳐 쓰기)
    if (ln.removed && !(await setRemoved(ln, false))) return;
    if (!(await saveTime(ln, times))) return;  // 시간 먼저 (실패하면 문장도 저장 안 함)
    editingLine = null;
    if (ln.added) {  // 사람이 추가한 대사: 문장을 바로 고친다 (원문이 없음)
      if (text === ln.text) return saveLine(ln, { action: "verdict", verdict: "pass" }, { verdict: "pass" });
      return saveLine(ln, { action: "save", text, check: "1" }, { text, verdict: "pass" });
    }
    // 번역으로 보이는 대사를 그대로 두고 Enter: 고친 것이 아니라 통과만 (12-04 코드 리뷰). 고친 뒤 번역 문장으로 되돌렸으면 원래대로
    if (translated(ln) && text === ln.subtitle.trim()) {  // 자막 앞뒤 공백은 빼고 비교
      if (ln.fixed && !(await saveLine(ln, { action: "revert", asr_text: ln.text }, { fixed: null }))) return;  // 차례로, 되돌리기가 실패하면 통과도 안 함
      return saveLine(ln, { action: "verdict", verdict: "pass" }, { verdict: "pass" });
    }
    saveLine(ln, { action: "save", text, check: "1" }, { fixed: text === ln.text ? null : text, verdict: "pass" });
  }

  lineList.addEventListener("keydown", (e) => {
    if (e.target.closest("button")) return;  // 버튼은 버튼대로
    const box = e.target.closest(".edit-box");  // 문장 칸이나 시간 칸에서 Enter 저장 · Esc 닫기
    const ta = box && box.querySelector("textarea[data-text]");
    if (!ta) return;
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); saveText(ta.dataset.text); }
    if (e.key === "Escape") { e.preventDefault(); e.target.blur(); renderSel(); }  // 문장 칸에서 나가기 (고친 것은 버림)
  });

  lineList.addEventListener("change", (e) => {
    const s = e.target.closest("select[data-speaker]");
    if (!s || !editing) return;
    saveLine(lineById(s.dataset.speaker), { action: "speaker", speaker: s.value }, { human_speaker: s.value || null });
  });

  // 묶음 하나가 누구인지: 이 컷의 그 묶음 대사마다 말한 사람을 저장 (묶음 전체는 "목소리 다시 정리" 때 다수결로)
  if (voiceList) voiceList.addEventListener("change", (e) => {
    const s = e.target.closest("select[data-voice]");
    if (!s || !editing || sel < 0) return;
    const who = s.value;
    cuts[sel].lines.filter((ln) => String(ln.group) === s.dataset.voice)
      .forEach((ln) => saveLine(ln, { action: "speaker", speaker: who }, { human_speaker: who || null }));
    nowLabel.textContent = who ? `${s.dataset.voice} 를 ${castName[who]}(으)로 정했습니다. "목소리 다시 정리"를 누르면 묶음 전체에 붙습니다` : "정한 이름을 지웠습니다";
  });

  lineList.addEventListener("click", (e) => {
    const li = e.target.closest("li[data-line]");
    if (!li) return;
    const btnEl = e.target.closest("button");
    if (btnEl) btnEl.blur();  // 누른 뒤 ⌫ · ⌘Z 가 버튼이 아니라 검수 키로 가게
    const ln = lineById(li.dataset.line);
    const j = cuts[sel].lines.indexOf(ln);
    const play = e.target.closest("[data-play-line]");
    if (play) { fi = j; renderSel(); playRange(Math.max(R0, ln.start_sec - 0.2), ln.end_sec + 0.2); play.blur(); return; }
    if (e.target.closest("textarea, select, input")) return;
    const saveBtn = e.target.closest("[data-save]");
    if (saveBtn) return saveText(saveBtn.dataset.save);
    const rv = e.target.closest("[data-revert]");
    if (rv) { editingLine = null; return saveLine(ln, { action: "revert", asr_text: ln.text }, { fixed: null }); }
    if (!editing) { fi = j; renderSel(); return; }
    const vb = e.target.closest("[data-line-verdict]");
    if (vb) {
      const v = vb.getAttribute("aria-pressed") === "true" ? null : vb.dataset.lineVerdict;  // 같은 버튼을 다시 누르면 지움
      fi = j;
      saveLine(ln, { action: "verdict", verdict: v || "" }, { verdict: v });
      vb.blur();
      return;
    }
    if (e.target.closest("[data-edit-line]")) { fi = j; wantFocus = true; renderSel(); return; }
    if (e.target.closest("[data-remove-added]")) { removeAddedLine(ln); return; }
    if (e.target.closest("[data-remove]")) {
      fi = j;
      setRemoved(ln, !ln.removed);
      return;
    }
    if (e.target.closest("[data-merge]")) { fi = j; mergeNext(ln); return; }
    const tn = e.target.closest("[data-time-now]");
    if (tn) {
      const inp = lineList.querySelector(`[data-time="${tn.dataset.timeNow}"]`);
      if (inp) inp.value = (Math.round(now * 1000) / 1000).toFixed(2);
      return;
    }
    if (e.target.closest("[data-time-reset]")) {
      saveLine(ln, { action: "time", start_sec: "", end_sec: "" }, { start_sec: ln.asr_start, end_sec: ln.asr_end });
      return;
    }
    if (fi !== j) { fi = j; renderSel(); }
  });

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
    if (sel < 0 || cuts[sel].tr === null) { nowLabel.textContent = "이 컷은 고칠 시작 전환이 없습니다"; return; }
    edit(cuts[sel].tr, what);
  }

  function renderAdded() {
    addedList.innerHTML = added.length ? added.map((ad) =>
      `<li data-id="${ad.id}"><button type="button" class="ebtn" data-seek="${ad.start_sec}">${mmss(ad.start_sec)}</button>`
      + ` <span class="kchip is-${esc(ad.kind)}">${esc(KIND_KO[ad.kind] || ad.kind)}</span>`
      + ` <button type="button" class="ebtn edit-only" data-remove="${ad.id}">지우기</button></li>`).join("")
      : '<li class="dim small">없음</li>';
  }

  async function addHere() { return addCutAt(Math.round(now * 1000) / 1000, "cut"); }
  async function addCutAt(t, kind) {
    try {
      const res = await post(data.add_url, { start_sec: t.toString(), kind });
      added.push({ id: res.id, start_sec: res.start_sec, end_sec: res.end_sec, kind: res.kind });
      added.sort((x, y) => x.start_sec - y.start_sec);
      renderAdded();
      repaint(undefined, now);
      showSummary(res.summary);
      nowLabel.textContent = `${mmss(res.start_sec)}에 전환을 추가했습니다`;
      pushUndo("전환 추가", () => removeAdded(res.id));
      return true;
    } catch (err) {
      nowLabel.textContent = `추가 실패: ${err.message}`;
      return false;
    }
  }

  async function removeAdded(id) {
    const old = added.find((x) => String(x.id) === String(id));
    try {
      const res = await post(data.added_remove_url.replace("/added/0/", `/added/${id}/`), {});
      added.splice(added.findIndex((x) => x.id === res.id), 1);
      renderAdded();
      repaint(undefined, now);
      showSummary(res.summary);
      nowLabel.textContent = "추가한 전환을 지웠습니다";
      if (old) pushUndo("추가한 전환 지우기", () => addCutAt(old.start_sec, old.kind));
      return true;
    } catch (err) {
      nowLabel.textContent = `지우기 실패: ${err.message}`;
      return false;
    }
  }

  // 대사 탭 ⌫ · Delete · d: 고른 대사를 지운다 (ASR 대사는 지움 표시를 켜고 끔, 사람이 추가한 대사는 지움)
  function deleteFocused() {
    const it = sel >= 0 ? items(cuts[sel])[fi] : null;
    if (!it || it.kind !== "line") { nowLabel.textContent = "지울 대사를 먼저 누르거나 ↑ ↓ 로 고르세요"; return; }
    const ln = it.ln;
    if (ln.added) return removeAddedLine(ln);
    setRemoved(ln, !ln.removed)
      .then((ok) => { if (ok) nowLabel.textContent = `${ln.removed ? "대사를 지웠습니다" : "대사를 되살렸습니다"} (⌘Z 되돌리기)`; });
  }

  // 컷 탭 ⌫ · d · Delete: 재생 위치 가까이(0.5초) 추가한 전환이 있으면 그것을, 아니면 고른 컷의 시작 전환을 지운다(전환 아님)
  function deleteHere() {
    const near = added.filter((ad) => Math.abs(ad.start_sec - now) <= 0.5)
      .sort((x, y) => Math.abs(x.start_sec - now) - Math.abs(y.start_sec - now))[0];
    if (near) return removeAdded(near.id);
    if (sel < 0 || cuts[sel].tr === null) { nowLabel.textContent = "지울 전환이 있는 컷을 먼저 고르세요"; return; }
    save(cuts[sel].tr, { fix: { removed: true } });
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
      window.location.href = data.game_url + "?tab=review";   // 영상 상세가 분석 진행을 보여 준다
    } catch (err) {
      applyBtn.disabled = false;
      nowLabel.textContent = `반영 실패: ${err.message}`;
    }
  });

  selBox.querySelector('[data-item="cut"]').addEventListener("click", (e) => {
    const b = e.target.closest(".vbtn");
    const eb = e.target.closest(".ebtn");
    if (sel < 0 || cuts[sel].tr === null) return;
    if (!b && !eb) { if (fi !== 0) { fi = 0; renderSel(); } return; }
    if (!editing) return;
    fi = 0;
    if (b) save(cuts[sel].tr, { verdict: b.getAttribute("aria-pressed") === "true" ? null : b.dataset.verdict });  // 같은 버튼을 다시 누르면 지움
    else edit(cuts[sel].tr, eb.dataset.edit);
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

  buildCuts();
  renderAdded();
  renderTimeline();
  update();
  if (cuts.length) step(1);   // 처음엔 첫 컷
})();
