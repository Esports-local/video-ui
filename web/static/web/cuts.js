// 검수 탭: 컷(장면 전환)과 대사를 한 화면에서 검수한다 (templates/web/_review.html, 12-04 컷 검수 · 대사 검수를 합침).
//
// 구성: 플레이어 + 시간축 타임라인(장면 종류 색, 전환 표시, 대사 위치, 고른 컷 구간, 재생 위치) + 고른 컷 하나의 칸.
// 컷 = 전환과 전환 사이. 디졸브는 컷을 나누지 않고(앞뒤가 한 컷), "전환 아님"으로 지운 전환도 나누지 않는다. 사람이 추가한 전환은 나눈다.
// 재생은 컷 끝에서 멈추지 않고 이어지며 다음 컷에 들어가면 칸도 그 컷으로 바뀐다 (← → 도 재생 중이면 이어서). F 는 타임라인을 고른 컷에 맞춰 확대(컷을 따라감).
// 칸에는 그 컷의 통과·불통(= 컷 시작 전환이 맞는지)과
// 시작 시각이 그 컷 안인 대사만 보인다. 대사마다 통과·불통 · 문장 고치기. 드라마는 "이 컷의 목소리"에서 묶음마다 누구인지 고른다.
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
    for (const ln of lines) {
      const c = cuts.find((x) => ln.start_sec >= x.start && ln.start_sec < x.end) || cuts[cuts.length - 1];
      c.lines.push(ln);
    }
  }
  const cutAt = (t) => {
    const i = cuts.findIndex((c) => t >= c.start && t < c.end);
    return i >= 0 ? i : (t < R0 ? 0 : cuts.length - 1);
  };
  const cutOfTr = (i) => cuts.findIndex((c) => c.tr === i);
  const items = (c) => (c.tr !== null ? [{ kind: "cut" }] : []).concat(c.lines.map((ln) => ({ kind: "line", ln })));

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
    if (sel >= 0) {   // 고른 컷 구간
      const c = cuts[sel];
      const l = pct(Math.max(c.start, a));
      html += `<div class="tl-span" style="left:${l}%;width:${Math.max(0, pct(Math.min(c.end, b)) - l)}%"></div>`;
    }
    for (const ln of lines) {   // 대사 위치 (통과 초록 · 불통 빨강)
      if (ln.end_sec < a || ln.start_sec > b) continue;
      const l = pct(Math.max(ln.start_sec, a));
      html += `<div class="tl-line${ln.verdict ? ` v-${ln.verdict}` : ""}" style="left:${l}%;width:${Math.max(0.2, pct(Math.min(ln.end_sec, b)) - l)}%"></div>`;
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
  function lineHtml(ln, focus) {
    const tr = translated(ln);
    const main = ln.fixed || (tr ? ln.subtitle : ln.text);
    const origTag = tr ? `원문 (${esc(ln.language)})` : "ASR 원문";
    const text = `<p class="line-src">${ln.added ? '<span class="tag is-added">사람이 추가</span> ' : ""}${esc(main)}</p>`
      + (ln.fixed || tr ? `<div class="line-asr"><span class="tag">${origTag}</span><span>${esc(ln.text)}</span></div>` : "")
      + (ln.fixed && tr ? `<div class="line-asr"><span class="tag">번역</span><span>${esc(ln.subtitle)}</span></div>` : "")
      + (!tr && ln.subtitle ? `<div class="line-asr"><span class="tag">화면 자막</span><span>${esc(ln.subtitle)}</span></div>` : "");
    const editor = editingLine === ln.id
      ? `<div class="edit-box"><textarea rows="2" data-text="${ln.id}">${esc(main)}</textarea>`
        + `<div class="edit-actions"><span class="dim small">Enter 저장(통과로) · Esc 닫기</span><span class="edit-buttons">`
        + `${ln.fixed ? `<button type="button" class="btn small ghost" data-revert="${ln.id}">${tr ? "번역으로" : "원문으로"}</button>` : ""}`
        + `<button type="button" class="btn small" data-save="${ln.id}">저장</button></span></div></div>`
      : "";
    return `<li class="review-item review-line${focus ? " is-focus" : ""}${ln.verdict ? ` is-${ln.verdict}` : ""}" data-line="${ln.id}">`
      + `<button type="button" class="ebtn mono" data-play-line="${ln.id}" title="이 대사만 재생">${mmss(ln.start_sec)}</button>`
      + `<div class="line-body">${text}`
      + `${speakerHtml(ln)}${editor}</div>`
      + `<span class="review-verdict edit-only"><button type="button" class="vbtn v-pass" data-line-verdict="pass" aria-pressed="${ln.verdict === "pass"}">통과</button>`
      + `<button type="button" class="vbtn v-fail" data-line-verdict="fail" aria-pressed="${ln.verdict === "fail"}">불통</button>`
      + `<button type="button" class="ebtn" data-edit-line="${ln.id}" title="문장 고치기 (e)">고치기</button>`
      + `${ln.added ? `<button type="button" class="ebtn" data-remove-added="${ln.id}" title="추가한 대사 지우기">지우기</button>` : ""}</span></li>`;
  }

  function renderSel() {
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
    meta.classList.toggle("is-focus", !!tr && fi === 0);
    meta.classList.toggle("is-pass", !!tr && tr.verdict === "pass");
    meta.classList.toggle("is-fail", !!tr && tr.verdict === "fail");
    renderFaces(c);
    renderVoices(c);
    const off = tr ? 1 : 0;
    selEl("lines-n").textContent = `${c.lines.length}줄`;
    lineList.innerHTML = c.lines.length ? c.lines.map((ln, j) => lineHtml(ln, fi === j + off)).join("")
      : '<li class="dim small">이 컷에는 대사가 없습니다.</li>';
    const ta = lineList.querySelector("textarea[data-text]");
    if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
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
    if (editingLine !== null || !cuts.length) return;
    const ci = cutAt(now);
    if (ci === sel) return;
    sel = ci;
    fi = 0;
    renderSel();
    if (fit) fitView(); else renderTimeline();
  }

  // 다음·이전 컷: 대사가 있고 거르기에 맞는 컷만. 아직 고른 컷이 없으면 지금 위치 기준
  function step(dir) {
    const ok = cuts.map((c, i) => (c.lines.length && matches(c) ? i : -1)).filter((i) => i >= 0);
    if (!ok.length) { nowLabel.textContent = lines.length ? "거르기에 맞는 컷이 없습니다" : "대사가 있는 컷이 없습니다"; return; }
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

  const controls = { prev: () => step(-1), next: () => step(1), toggle, around: playAround, rate: cycleRate, mute: toggleMute };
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
      ArrowLeft: () => step(-1), ArrowRight: () => step(1), ArrowUp: () => moveFocus(-1), ArrowDown: () => moveFocus(1),
      Space: toggle, Enter: playAround, KeyS: cycleRate, KeyV: toggleMute, KeyF: toggleFit, Comma: () => nudge(-FRAME), Period: () => nudge(FRAME),
      KeyQ: () => setMode(!editing),
    };
    const editActs = {
      Digit1: () => judgeFocused("pass"), Digit2: () => judgeFocused("fail"), Digit0: () => judgeFocused(null),
      KeyE: editFocused, KeyM: () => editSel("move"), KeyK: () => editSel("kind"), KeyX: () => editSel("remove"), KeyA: addHere,
      KeyD: deleteHere, Delete: deleteHere, Backspace: deleteHere,
      BracketLeft: () => markLine("start"), BracketRight: () => markLine("end"),
    };
    if (editing) Object.assign(acts, editActs);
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
    summaryEl.innerHTML = `컷 ${s.pass + s.fail}/${s.total} · <span class="v-pass">통과 ${s.pass}</span> · `
      + `<span class="v-fail">불통 ${s.fail}</span> · <span class="gold">고침 ${s.fixed || 0} · 추가 ${s.added || 0}</span>`;
  }

  function showLineSummary() {
    const pass = lines.filter((x) => x.verdict === "pass").length;
    const fail = lines.filter((x) => x.verdict === "fail").length;
    lineSummaryEl.innerHTML = `대사 ${pass + fail}/${lines.length} · <span class="v-pass">통과 ${pass}</span> · `
      + `<span class="v-fail">불통 ${fail}</span> · <span class="gold">고침 ${lines.filter((x) => x.fixed).length}`
      + ` · 추가 ${lines.filter((x) => x.added).length}</span>`;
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
    const prev = { verdict: ln.verdict, fixed: ln.fixed, human_speaker: ln.human_speaker, text: ln.text };
    Object.assign(ln, optimistic);
    renderSel(); renderTimeline(); showLineSummary();
    try {
      const url = ln.added ? data.line_added_url.replace("/added/0/", `/added/${ln.added}/`)  // 사람이 추가한 대사 (27번)
        : data.line_url.replace("/lines/0/", `/lines/${ln.id}/`);
      const res = await post(url, fields);
      const r = res.review || {};
      ln.verdict = r.verdict || null;
      ln.fixed = ln.added ? null : r.text || null;  // 추가한 대사는 문장 자체를 고친다
      if (ln.added) ln.text = res.text;
      ln.human_speaker = r.speaker || null;
    } catch (err) {
      Object.assign(ln, prev);
      nowLabel.textContent = `저장 실패: ${err.message}`;
      renderSel(); renderTimeline(); showLineSummary();
      return false;
    }
    renderSel(); renderTimeline(); showLineSummary();
    return true;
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

  function editFocused() {
    if (sel < 0) return;
    const it = items(cuts[sel])[fi];
    if (!it || it.kind !== "line") { nowLabel.textContent = "고칠 대사를 ↑ ↓ 로 고르세요"; return; }
    editingLine = it.ln.id;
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
    try {
      const ln = await post(data.line_add_url, fields);
      lines.push(ln);
      lines.sort((a, b) => a.start_sec - b.start_sec);
      draft = null;
      renderDraft();
      buildCuts();
      sel = cutAt(ln.start_sec);
      fi = items(cuts[sel]).findIndex((it) => it.ln === ln);
      renderSel(); renderTimeline(); showLineSummary();
      nowLabel.textContent = `대사를 추가했습니다 (${mmss(ln.start_sec)})`;
    } catch (err) {
      nowLabel.textContent = `추가 실패: ${err.message}`;
    }
  }
  async function removeAdded(ln) {
    try {
      await post(data.line_added_url.replace("/added/0/", `/added/${ln.added}/`), { action: "remove" });
    } catch (err) {
      nowLabel.textContent = `지우기 실패: ${err.message}`;
      return;
    }
    lines.splice(lines.indexOf(ln), 1);
    editingLine = null;
    buildCuts(); renderSel(); renderTimeline(); showLineSummary();
    nowLabel.textContent = "추가한 대사를 지웠습니다";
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
    const ta = e.target.closest("textarea[data-text]");
    if (!ta) return;
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); saveText(ta.dataset.text); }
    if (e.key === "Escape") { e.preventDefault(); editingLine = null; renderSel(); }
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
    const ln = lineById(li.dataset.line);
    const off = cuts[sel].tr !== null ? 1 : 0;
    const j = cuts[sel].lines.indexOf(ln) + off;
    const play = e.target.closest("[data-play-line]");
    if (play) { fi = j; renderSel(); playRange(Math.max(R0, ln.start_sec - 0.2), ln.end_sec + 0.2); play.blur(); return; }
    if (e.target.closest("textarea, select")) return;
    const sv = e.target.closest("[data-save]");
    if (sv) return saveText(sv.dataset.save);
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
    if (e.target.closest("[data-edit-line]")) { fi = j; editingLine = ln.id; renderSel(); return; }
    if (e.target.closest("[data-remove-added]")) { removeAdded(ln); return; }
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

  async function addHere() {
    try {
      const res = await post(data.add_url, { start_sec: (Math.round(now * 1000) / 1000).toString(), kind: "cut" });
      added.push({ id: res.id, start_sec: res.start_sec, end_sec: res.end_sec, kind: res.kind });
      added.sort((x, y) => x.start_sec - y.start_sec);
      renderAdded();
      repaint(undefined, now);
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
      repaint(undefined, now);
      showSummary(res.summary);
      nowLabel.textContent = "추가한 전환을 지웠습니다";
    } catch (err) {
      nowLabel.textContent = `지우기 실패: ${err.message}`;
    }
  }

  // d · Delete: 재생 위치 가까이(0.5초) 추가한 전환이 있으면 그것을, 아니면 고른 컷의 시작 전환을 지운다(전환 아님)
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
  if (lines.length) step(1);   // 처음엔 대사가 있는 첫 컷
})();
