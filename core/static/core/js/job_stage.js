/* AI건설 구인구직 영상 면접: AI 수량산출처럼 화면 전체에서 한 번에 카드 한 장씩 진행한다.
   프로필(경력·직무·이름) → 장비 확인(5초 녹화) → 영상 면접(5문항) → AI 결과표.
   질문은 /api/job/questions/ 가 유형별로 뽑아 주고(core/job_questions.py), 답변 음성은 문항마다 따로 녹음해
   /api/job/transcribe-answer/ 로 글로 옮긴 뒤 /api/job/analyze/ 로 평가한다. 영상은 이 브라우저에서 다시 보기로만 쓴다. */
(function () {
  "use strict";

  var root = document.getElementById("jobStage");
  if (!root || root.getAttribute("data-ready") !== "true") return;

  var work = root.querySelector("[data-jb-work]");
  var deck = root.querySelector("[data-jb-deck]");
  var dotsEl = root.querySelector("[data-jb-dots]");
  var intro = root.querySelector("[data-jb-intro]");
  var startButton = root.querySelector("[data-jb-start]");
  var hint = root.querySelector("[data-jb-hint]");
  var voiceButton = root.querySelector("[data-jb-voice]");
  var GREETING = "안녕하세요. 지금부터 저와 함께 AI 영상 면접을 진행해볼게요.";
  var MODES = JSON.parse(document.getElementById("jobModes").textContent); // think, answer(초), retakes
  var LABELS = ["", "Profile", "Device check", "Interview", "Report"];

  var CAREERS = [
    { value: "신입", label: "신입", note: "0~2년", icon: '<path d="M12 21V11"/><path d="M12 11c0-4 3-6 7-6 0 4-3 6-7 6z"/><path d="M12 14c0-3-2.5-5-6-5 0 3 2.5 5 6 5z"/>' },
    { value: "중견", label: "중견", note: "3~7년", icon: '<path d="M4 17h16M6 17a6 6 0 0 1 12 0"/><path d="M10 11.400V7h4v4.4"/><path d="M4 20h16"/>' },
    { value: "시니어", label: "시니어", note: "8년 이상", icon: '<path d="M4 21V9l8-5 8 5v12"/><path d="M4 21h16M9 21v-6h6v6M9 11h6"/>' }
  ];
  var FIELDS = [
    { value: "공사", label: "공사", note: "공정·품질·안전", icon: '<path d="M5 21V4h4v17M5 8h14M9 4l10 4"/><path d="M16 8v5M14 13h4v3h-4z"/><path d="M3 21h9"/>' },
    { value: "공무", label: "공무", note: "계약·기성·설계변경", icon: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 11h7M9 14.500h7M9 18h4"/>' },
    { value: "견적/예산", label: "견적/예산", note: "수량·단가·실행예산", icon: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 12h1M12 12h1M16 12h0M8 16h1M12 16h1M16 16h0"/>' },
    { value: "BIM", label: "설계·BIM", note: "모델·수량·자동화", icon: '<path d="M12 3l8 4.500v9L12 21l-8-4.500v-9z"/><path d="M4 7.500l8 4.5 8-4.500M12 12v9"/>' }
  ];

  var ART = {
    person: '<circle cx="98" cy="78" r="20"/><path d="M60 142c4-24 18-36 38-36s34 12 38 36z"/><path d="M76 72c2-16 12-24 22-24s20 8 22 24M70 72h56"/>',
    field: '<path d="M64 150V62l34-16 34 16v88"/><path d="M98 46v104"/><path d="M76 74h10M110 74h10M76 92h10M110 92h10M76 110h10M110 110h10M76 128h10M110 128h10"/><path d="M52 150h92"/>',
    card: '<rect x="48" y="62" width="100" height="72" rx="8"/><circle cx="74" cy="90" r="10"/><path d="M60 118c2-10 8-14 14-14s12 4 14 14M100 84h34M100 98h34M100 112h20"/>',
    camera: '<rect x="50" y="68" width="68" height="60" rx="8"/><path d="M118 88l28-14v48l-28-14"/><circle cx="84" cy="98" r="14"/>',
    report: '<path d="M64 46h52l20 20v84H64z"/><path d="M116 46v20h20"/><path d="M78 128v-16M94 128V98M110 128v-38M78 78h22"/>',
    alert: '<path d="M98 54l48 84H50z"/><path d="M98 86v24M98 122v2"/>'
  };

  var MODE_ICONS = {
    practice: '<path d="M4 20l4-1L19 8l-3-3L5 16z"/><path d="M14 7l3 3"/>',
    real: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/>'
  };
  // 인사 = 사람을 보는 질문(자기소개·인성), 실무 = 일을 보는 질문(안전모). 목소리 높낮이도 다르다.
  var PANEL = {
    "인사": { pitch: 1.15, face: '<circle cx="24" cy="17" r="8"/><path d="M8 42c1-10 8-15 16-15s15 5 16 15"/><path d="M24 28l-3 4 3 8 3-8z"/>' },
    "실무": { pitch: .8, face: '<circle cx="24" cy="19" r="8"/><path d="M14 16c0-7 5-10 10-10s10 3 10 10M11 16h26M24 6v6"/><path d="M8 42c1-10 8-14 16-14s15 4 16 14M17 30v12M31 30v12"/>' }
  };

  var today = root.getAttribute("data-remaining"); // interviews left today, "" = no limit
  var state = { career: "", field: "", name: "", region: "", mode: "", remaining: today === "" ? null : Number(today) };
  var interview = null;      // the running interview: stream, recorder, questions, whose turn it is, answers
  var testRecorder = null;   // the 5-second device check
  var generation = 0;        // bumped by cleanup(): late callbacks of an older run do nothing
  var timers = [];
  var blobUrls = [];

  function esc(v) {
    return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#039;");
  }
  function plain(html) {
    var box = document.createElement("div");
    box.innerHTML = String(html || "").replace(/<br\s*\/?>/gi, " ");
    return (box.textContent || "").replace(/\s+/g, " ").trim();
  }
  function later(fn, ms) {
    var id = window.setTimeout(fn, ms);
    timers.push(id);
    return id;
  }
  function blobUrl(blob) {
    var url = URL.createObjectURL(blob);
    blobUrls.push(url);
    return url;
  }
  function stopStream(stream) {
    if (stream) stream.getTracks().forEach(function (track) { try { track.stop(); } catch (e) { /* ended */ } });
  }

  /* ── 음성 안내: 브라우저 음성(Web Speech, 무료). 켜고 끄는 설정은 수량산출과 같이 쓴다. ── */
  var voice = (function () {
    var KEY = "cblQtyVoice";
    var SAY = [[/\bBIM\b/g, "빔"], [/\bVE\b/g, "브이이"], [/\bLOD\b/g, "엘오디"], [/\bRevit\b/g, "레빗"],
               [/\bDynamo\b/g, "다이나모"], [/\bPDF\b/g, "피디에프"], [/\bAI\b/g, "에이아이"], [/[·/]/g, ", "]];
    var synth = "speechSynthesis" in window ? window.speechSynthesis : null;
    var korean = null;
    var on = !!synth;
    var token = 0;
    var finish = null;
    var utterance = null; // kept here: Chrome drops onend for a collected utterance

    try { on = on && window.localStorage.getItem(KEY) !== "off"; } catch (e) { /* private mode */ }

    function pick() {
      var list = synth.getVoices().filter(function (v) { return /^ko([-_]|$)/i.test(v.lang || ""); });
      korean = list.filter(function (v) { return /Yuna|유나|Sora|Google|Heami|SunHi|Neural|Natural/i.test(v.name); })[0] || list[0] || null;
    }
    if (synth) {
      pick();
      if (typeof synth.addEventListener === "function") synth.addEventListener("voiceschanged", pick);
      else synth.onvoiceschanged = pick;
    }
    function speaking(yes) {
      root.classList.toggle("is-speaking", yes);
      root.querySelectorAll(".qty-stage-orb").forEach(function (orb) { orb.classList.toggle("is-speaking", yes); });
    }
    function hush() {
      token += 1;
      finish = null;
      if (synth && (synth.speaking || synth.pending)) synth.cancel();
      speaking(false);
    }
    function speak(text, onDone, pitch) {
      hush();
      var mine = token;
      function done() {
        if (mine !== token) return;
        hush();
        if (onDone) onDone();
      }
      finish = done;
      if (!on || !text) { window.setTimeout(done, 350); return; }
      var out = text;
      SAY.forEach(function (pair) { out = out.replace(pair[0], pair[1]); });
      utterance = new SpeechSynthesisUtterance(out);
      utterance.lang = "ko-KR";
      if (korean) utterance.voice = korean;
      utterance.rate = 1.05;
      utterance.pitch = pitch || 1;
      utterance.onstart = function () { if (mine === token) speaking(true); };
      utterance.onend = done;
      utterance.onerror = done;
      window.setTimeout(function () { if (mine === token) synth.speak(utterance); }, 60);
      window.setTimeout(done, 4000 + out.length * 200); // some browsers never fire onend
    }
    function render() {
      voiceButton.hidden = !synth;
      voiceButton.setAttribute("aria-pressed", on ? "true" : "false");
      voiceButton.setAttribute("aria-label", on ? "음성 안내 끄기" : "음성 안내 켜기");
      voiceButton.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h4l5 4V5L8 9H4z" fill="currentColor"/>' +
        (on ? '<path d="M16 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/>'
            : '<path d="M17 9l5 6M22 9l-5 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>') +
        '</svg><span>' + (on ? "음성 안내 켜짐" : "음성 안내 꺼짐") + '</span>';
      hint.textContent = !synth ? "이 브라우저는 음성 안내를 지원하지 않아 글로 안내해 드려요."
        : on ? "음성 안내가 함께 나와요. 오른쪽 위 버튼으로 끌 수 있어요." : "음성 안내가 꺼져 있어요. 글로 안내해 드려요.";
    }
    voiceButton.addEventListener("click", function () {
      on = !on;
      try { window.localStorage.setItem(KEY, on ? "on" : "off"); } catch (e) { /* private mode */ }
      var go = finish; // turning the voice off must not stall whatever waits for it
      render();
      if (!on && go) go();
    });
    render();
    return { speak: speak, hush: hush };
  })();

  /* ── 카드 ── */
  var current = null;
  var cardNo = {};

  function setStep(n) {
    work.querySelectorAll(".qty-stage-steps li").forEach(function (li) {
      var k = Number(li.getAttribute("data-step"));
      li.classList.toggle("is-done", k < n);
      li.classList.toggle("is-current", k === n);
      if (k === n) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
  }
  function setDots(index, total) {
    var html = "";
    for (var i = 1; total && i <= total; i += 1) html += '<span class="' + (i === index ? "is-on" : i < index ? "is-past" : "") + '"></span>';
    dotsEl.innerHTML = html;
  }
  function artHtml(name) {
    return '<div class="qd-art"><svg viewBox="0 0 196 196" aria-hidden="true" focusable="false">' +
      '<g class="qd-art-frame"><path d="M28 54V30h24M144 30h24v24M168 142v24h-24M52 166H28v-24"/>' +
      '<circle cx="98" cy="98" r="66"/><path d="M98 14v28M98 154v28M14 98h28M154 98h28"/></g>' +
      '<g class="qd-art-glyph">' + ART[name] + '</g></svg></div>';
  }

  /* o: step, num, title, sub, body(html), art, cam(element), dots[index,total], say(text | false) */
  function showCard(o) {
    var previous = current;
    var el = document.createElement("section");
    cardNo[o.step] = o.num || (cardNo[o.step] || 0) + 1;
    el.className = "qd-card is-entering" + (o.cam ? " has-cam" : "");
    el.innerHTML =
      '<div class="qd-card-main">' +
        '<div class="qd-eyebrow"><span class="qd-orb" aria-hidden="true"></span>' +
          '<span class="qd-num">' + String(cardNo[o.step]).padStart(2, "0") + '</span>' +
          '<span class="qd-label">' + LABELS[o.step] + '</span></div>' +
        '<h2 class="qd-title" tabindex="-1">' + o.title + '</h2>' +
        '<div class="qd-body">' + (o.sub ? '<p class="qd-sub">' + o.sub + '</p>' : "") + (o.body || "") + '</div>' +
      '</div>' + (o.art ? artHtml(o.art) : "");
    if (o.cam) el.appendChild(o.cam);
    current = el;
    deck.appendChild(el);
    if (previous) {
      previous.classList.remove("is-current");
      previous.classList.add("is-leaving");
      previous.setAttribute("aria-hidden", "true");
      previous.inert = true;
      window.setTimeout(function () { previous.remove(); }, 520);
    }
    setStep(o.step);
    setDots.apply(null, o.dots || [0, 0]);
    var shown = false;
    function show() {
      if (shown) return;
      shown = true;
      el.classList.remove("is-entering");
      el.classList.add("is-current");
      var title = el.querySelector(".qd-title");
      if (title && current === el) title.focus({ preventScroll: true });
    }
    // two frames so the slide runs; the timer covers a background tab whose frames are paused
    window.requestAnimationFrame(function () { window.requestAnimationFrame(show); });
    window.setTimeout(show, 90);
    if (o.say !== false) voice.speak(o.say || plain(o.title + " " + (o.sub || "")));
    return el;
  }
  function on(el, selector, fn) {
    el.querySelectorAll(selector).forEach(function (node) {
      node.addEventListener("click", function () { fn(node.getAttribute("data-value"), node); });
    });
  }
  function tiles(items, picked) {
    return '<div class="qd-tiles">' + items.map(function (it) {
      return '<button type="button" class="qd-tile' + (it.value === picked ? " is-picked" : "") + '" data-value="' + esc(it.value) + '">' +
        '<svg viewBox="0 0 24 24" aria-hidden="true">' + it.icon + '</svg><b>' + esc(it.label) + '</b><small>' + esc(it.note) + '</small></button>';
    }).join("") + '</div>';
  }
  function labelOf(items, value) {
    var hit = items.filter(function (it) { return it.value === value; })[0];
    return hit ? hit.label : value;
  }

  /* ── 1. 프로필 입력 ── */
  function askCareer(editing) {
    var el = showCard({
      step: 1, num: 1, art: "person", dots: [1, 3],
      title: "건설 분야 경력이 어떻게 되세요?",
      sub: "고른 경력에 맞춰 질문의 난이도가 달라져요.",
      body: tiles(CAREERS, state.career)
    });
    on(el, ".qd-tile", function (value) {
      state.career = value;
      if (editing) confirmProfile(); else askField();
    });
  }
  function askField(editing) {
    var el = showCard({
      step: 1, num: 2, art: "field", dots: [2, 3],
      title: "주 직무 분야를 선택해 주세요.",
      body: tiles(FIELDS, state.field) +
        (editing ? "" : '<div class="qd-actions jb-actions-left"><button type="button" class="qd-btn link" data-back>← 경력 다시 고르기</button></div>')
    });
    on(el, ".qd-tile", function (value) {
      state.field = value;
      if (editing) confirmProfile(); else askName();
    });
    on(el, "[data-back]", function () { askCareer(); });
  }
  function askName() {
    var el = showCard({
      step: 1, num: 3, art: "card", dots: [3, 3],
      title: "이름과 희망 지역을 알려주세요.",
      sub: "결과표에 적히는 내용이에요. 비워 두셔도 진행할 수 있어요.",
      body: '<form class="jb-form" autocomplete="off">' +
        '<label>이름<input class="qd-input" name="name" maxlength="40" placeholder="예: 홍길동" value="' + esc(state.name) + '"></label>' +
        '<label>희망 지역<input class="qd-input" name="region" maxlength="60" placeholder="예: 서울·경기" value="' + esc(state.region) + '"></label>' +
        '<div class="qd-actions"><button type="submit" class="qd-btn primary">다음</button></div></form>'
    });
    el.querySelector("form").addEventListener("submit", function (event) {
      event.preventDefault();
      state.name = this.elements.name.value.trim();
      state.region = this.elements.region.value.trim();
      confirmProfile();
    });
  }
  function confirmProfile() {
    function stat(key, label, value) {
      return '<button type="button" class="qd-stat qd-stat-edit" data-value="' + key + '"><span>' + label + '</span><b>' + esc(value) + '</b><i>수정</i></button>';
    }
    var el = showCard({
      step: 1, num: 4, art: "card",
      title: "이 내용으로 면접을 준비할게요.",
      sub: "고칠 내용이 있으면 해당 칸을 눌러 주세요.",
      body: '<div class="qd-stats qd-profile">' +
          stat("career", "경력", labelOf(CAREERS, state.career)) + stat("field", "직무", labelOf(FIELDS, state.field)) +
          stat("name", "이름", state.name || "게스트") + stat("name", "희망 지역", state.region || "미입력") + '</div>' +
        '<div class="qd-actions"><button type="button" class="qd-btn primary glow" data-go>확인했어요</button></div>'
    });
    on(el, ".qd-stat-edit", function (key) {
      if (key === "career") askCareer(true); else if (key === "field") askField(true); else askName();
    });
    on(el, "[data-go]", function () { askConsent(); });
  }

  /* ── 2. 장비 확인 ── */
  function askConsent() {
    var el = showCard({
      step: 2, num: 1, art: "camera",
      title: "면접 영상을 촬영해도 괜찮을까요?",
      say: "면접 영상을 촬영해도 괜찮을까요? 아래 내용을 확인해 주세요.",
      body: '<ul class="jb-facts">' +
          '<li>영상은 이 브라우저에서만 보여드리고 서버에 저장하지 않아요.</li>' +
          '<li>답변 음성은 결과표를 만들기 위해 AI가 글로 옮겨요.</li>' +
          '<li>답변 글과 결과는 PDF로 받을 수 있게 로그인해 있는 동안만 보관하고, 회원 기록에는 면접 본 때와 나온 질문만 남겨요.</li>' +
          '<li>결과는 테스트 분석용 초안이며 실제 채용 결과를 보장하지 않아요.</li></ul>' +
        '<div class="qd-actions"><button type="button" class="qd-btn" data-no>동의하지 않아요</button>' +
          '<button type="button" class="qd-btn primary" data-yes>동의하고 계속하기</button></div>'
    });
    on(el, "[data-yes]", function () { askDeviceTest(); });
    on(el, "[data-no]", function () {
      var no = showCard({
        step: 2, num: 1, art: "alert",
        title: "촬영에 동의해야 영상 면접을 볼 수 있어요.",
        sub: "마음이 바뀌면 아래 버튼으로 이어서 진행해 주세요.",
        body: '<div class="qd-actions"><a class="qd-btn" href="/job/">소개로 돌아가기</a>' +
          '<button type="button" class="qd-btn primary" data-yes>동의하고 계속하기</button></div>'
      });
      on(no, "[data-yes]", function () { askDeviceTest(); });
    });
  }
  function askDeviceTest() {
    cleanup();
    var el = showCard({
      step: 2, num: 2, art: "camera",
      title: "카메라와 마이크를 5초 동안 확인할게요.",
      sub: "브라우저가 권한을 물어보면 ‘허용’을 눌러 주세요.",
      body: '<div class="qd-actions"><button type="button" class="qd-btn primary glow" data-go>5초 테스트 시작</button></div>'
    });
    on(el, "[data-go]", function (value, button) {
      button.disabled = true;
      voice.hush();
      openCamera(runDeviceTest, askDeviceTest);
    });
  }

  function canRecord() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }
  function openCamera(onStream, onRetry) {
    var mine = generation;
    if (!canRecord()) { cameraFailed(null, onRetry); return; }
    navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" },
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    }).then(function (stream) {
      if (mine !== generation) { stopStream(stream); return; }
      onStream(stream);
    }).catch(function (error) {
      console.error("[AI Job Camera]", error);
      if (mine === generation) cameraFailed(error, onRetry);
    });
  }
  function cameraFailed(error, onRetry) {
    var name = error && error.name;
    var sub = !canRecord() ? "이 브라우저는 녹화를 지원하지 않아요. 최신 Safari나 Chrome에서 다시 열어 주세요."
      : name === "NotFoundError" ? "카메라와 마이크가 연결되어 있는지 확인해 주세요."
      : name === "NotReadableError" ? "다른 프로그램이 카메라나 마이크를 쓰고 있지 않은지 확인해 주세요."
      : "주소창의 카메라·마이크 권한을 ‘허용’으로 바꾼 뒤 다시 시도해 주세요.";
    var el = showCard({
      step: 2, art: "alert", title: "카메라나 마이크를 켜지 못했어요.", sub: sub,
      body: '<div class="qd-actions"><a class="qd-btn" href="/job/">소개로 돌아가기</a>' +
        '<button type="button" class="qd-btn primary" data-go>다시 시도</button></div>'
    });
    on(el, "[data-go]", function () { onRetry(); });
  }
  function mimeFor(mode) {
    if (!MediaRecorder.isTypeSupported) return "";
    return (mode === "video"
      ? ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm", "video/mp4"]
      : ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"]
    ).filter(function (type) { return MediaRecorder.isTypeSupported(type); })[0] || "";
  }
  function recorderFor(stream, mode, bitsPerSecond) {
    var mime = mimeFor(mode);
    var options = {};
    if (mime) options.mimeType = mime;
    if (bitsPerSecond) options.videoBitsPerSecond = bitsPerSecond;
    var recorder = new MediaRecorder(stream, options);
    var chunks = [];
    recorder.addEventListener("dataavailable", function (event) {
      if (event.data && event.data.size > 0) chunks.push(event.data);
    });
    return { recorder: recorder, blob: function () { return new Blob(chunks, { type: mime || mode + "/webm" }); } };
  }
  function camera(source, live) {
    var box = document.createElement("div");
    box.className = "jb-cam " + (live ? "is-live" : "is-replay");
    var video = document.createElement("video");
    video.playsInline = true;
    video.setAttribute("playsinline", "");
    if (live) { video.muted = true; video.srcObject = source; } else { video.controls = true; video.src = source; }
    box.appendChild(video);
    return box;
  }
  function play(box) {
    var video = box.querySelector("video");
    var started = video && video.play();
    if (started && started.catch) started.catch(function () { /* the controls are there */ });
  }
  function countdown(box, seconds, onDone) {
    var label = document.createElement("div");
    var mine = generation;
    var finished = false;
    label.className = "jb-count";
    label.setAttribute("aria-hidden", "true");
    box.appendChild(label);
    function end() {
      if (finished || mine !== generation) return;
      finished = true;
      label.remove();
      onDone();
    }
    (function tick(left) {
      if (finished || mine !== generation) return;
      if (left <= 0) { end(); return; }
      label.textContent = left;
      later(function () { tick(left - 1); }, 1000);
    })(seconds);
    return end;
  }

  function runDeviceTest(stream) {
    var mine = generation;
    var box = camera(stream, true);
    showCard({
      step: 2, num: 3, cam: box, say: false,
      title: "카메라를 보고 편하게 한마디 해 보세요.",
      sub: "5초가 지나면 저절로 멈춰요.",
      body: '<span class="jb-rec is-on"><i></i>테스트 녹화 중</span>'
    });
    play(box);
    var test;
    try { test = recorderFor(stream, "video"); } catch (error) {
      stopStream(stream);
      cameraFailed(error, askDeviceTest);
      return;
    }
    testRecorder = { recorder: test.recorder, stream: stream };
    test.recorder.addEventListener("stop", function () {
      stopStream(stream);
      if (mine !== generation) return;
      testRecorder = null;
      showDeviceResult(blobUrl(test.blob()));
    });
    test.recorder.start(1000);
    countdown(box, 5, function () { if (test.recorder.state !== "inactive") test.recorder.stop(); });
  }
  function showDeviceResult(url) {
    var box = camera(url, false);
    var el = showCard({
      step: 2, num: 4, cam: box, say: false,
      title: "얼굴이 잘 보이고 목소리가 잘 들리나요?",
      sub: "방금 녹화한 5초 영상이에요. 소리까지 확인한 뒤 면접을 시작해 주세요.",
      body: '<div class="qd-actions"><button type="button" class="qd-btn" data-again>다시 테스트</button>' +
        '<button type="button" class="qd-btn primary" data-go>네, 잘 나와요</button></div>'
    });
    play(box);
    on(el, "[data-again]", function () { askDeviceTest(); });
    on(el, "[data-go]", function () { askInterview(); });
  }

  /* ── 3. AI 영상 면접: 문항마다 면접관 질문(ask) → 생각할 시간(think) → 답변 녹화(answer) ── */
  function spell(seconds) {
    var m = Math.floor(seconds / 60);
    return (m ? m + "분" : "") + (m && seconds % 60 ? " " : "") + (seconds % 60 ? seconds % 60 + "초" : "");
  }
  function clockText(seconds) {
    return String(Math.floor(seconds / 60)).padStart(2, "0") + ":" + String(seconds % 60).padStart(2, "0");
  }
  function askInterview() {
    cleanup();
    if (state.remaining === 0) {
      showCard({
        step: 3, num: 1, art: "alert",
        title: "오늘 볼 수 있는 면접을 모두 봤어요.",
        sub: "내일 다시 이용해 주세요.",
        body: '<div class="qd-actions"><a class="qd-btn" href="/job/">소개로 돌아가기</a></div>'
      });
      return;
    }
    var el = showCard({
      step: 3, num: 1, art: "person",
      title: "어떤 방식으로 면접을 볼까요?",
      sub: "질문을 듣고 생각할 시간이 지나면 녹화가 저절로 시작돼요.",
      body: tiles(Object.keys(MODES).map(function (key) {
        var mode = MODES[key];
        return { value: key, label: mode.label, note: "생각 " + spell(mode.think) + " · 답변 " + spell(mode.answer), icon: MODE_ICONS[key] };
      }), state.mode)
    });
    on(el, ".qd-tile", function (value) { state.mode = value; explainRules(); });
  }
  function explainRules() {
    var mode = MODES[state.mode];
    var el = showCard({
      step: 3, num: 2, art: "person",
      title: mode.label + "로 시작할게요.",
      say: mode.label + "로 시작할게요. 생각할 시간 " + spell(mode.think) + ", 답변 시간 " + spell(mode.answer) + ". 준비되면 시작해 주세요.",
      body: '<ul class="jb-facts">' +
          '<li>대기업 면접에서 흔한 순서로 5문항을 물어요. 자기소개, 지원동기·인성, 직무 지식, 상황 대처, 경험이에요.</li>' +
          '<li>생각할 시간은 ' + spell(mode.think) + '이고 이때는 녹화하지 않아요. 준비되면 바로 답변해도 돼요.</li>' +
          '<li>답변 시간은 ' + spell(mode.answer) + '이고 시간이 다 되면 저절로 다음 질문으로 넘어가요.</li>' +
          '<li>' + (mode.retakes ? "문항마다 한 번씩 다시 답변할 수 있어요." : "실제 면접처럼 다시 답변할 수 없어요.") + '</li>' +
          (state.remaining === null ? "" : '<li>오늘 ' + state.remaining + '번 더 볼 수 있어요. 질문만 보고 나가면 횟수가 줄지 않아요.</li>') + '</ul>' +
        '<div class="qd-actions"><button type="button" class="qd-btn" data-back>방식 바꾸기</button>' +
          '<button type="button" class="qd-btn primary glow" data-go>면접 시작하기</button></div>'
    });
    on(el, "[data-back]", askInterview);
    on(el, "[data-go]", function (value, button) {
      button.disabled = true;
      voice.hush();
      drawQuestions();
    });
  }
  function drawQuestions() {
    var mine = generation;
    post("/api/job/questions/", JSON.stringify({ career: state.career, field: state.field, mode: state.mode }),
      { "Content-Type": "application/json" }
    ).then(function (drawn) {
      if (mine === generation) openCamera(function (stream) { getReady(stream, drawn); }, askInterview);
    }).catch(function (error) {
      if (mine !== generation) return;
      var el = showCard({
        step: 3, art: "alert", title: "질문을 준비하지 못했어요.",
        sub: esc(error.message || "잠시 뒤 다시 시도해 주세요."),
        body: '<div class="qd-actions"><a class="qd-btn" href="/job/">소개로 돌아가기</a>' +
          '<button type="button" class="qd-btn primary" data-go>다시 시도</button></div>'
      });
      on(el, "[data-go]", explainRules);
    });
  }
  function getReady(stream, drawn) {
    var box = camera(stream, true);
    interview = { stream: stream, box: box, recorder: null, attempt: drawn.attempt, questions: drawn.questions, mode: MODES[state.mode],
                  index: 0, turn: "", clock: null, retakes: 0, segment: null, segments: [], pending: [], transcripts: {}, replay: null };
    var me = document.createElement("p");
    me.className = "jb-me";
    me.innerHTML = "<b>나</b>지원자" + (state.name ? " " + esc(state.name) : "");
    box.appendChild(me);
    var el = showCard({
      step: 3, num: 3, cam: box,
      title: "10초 뒤에 첫 질문이 나와요.",
      sub: "AI 면접관의 질문은 말풍선으로, 내 모습은 카메라 화면으로 보여요. 자세를 편하게 잡아 주세요.",
      body: '<div class="qd-actions"><button type="button" class="qd-btn" data-go>바로 시작하기</button></div>'
    });
    play(box);
    var begin = countdown(box, 10, beginInterview);
    on(el, "[data-go]", function () { begin(); });
  }
  function beginInterview() {
    var mine = generation;
    var run = interview;
    var total = run.questions.length;
    var full;
    try { full = recorderFor(run.stream, "video", 1500000); } catch (error) {
      cleanup();
      cameraFailed(error, askInterview);
      return;
    }
    run.recorder = full.recorder; // runs only while answering: paused for the questions and the thinking time
    full.recorder.addEventListener("stop", function () {
      if (mine !== generation) return;
      run.replay = blobUrl(full.blob());
      finishInterview(run);
    });
    run.stream.getTracks().forEach(function (track) { // unplugged or taken by a call: keep the answers given so far
      track.addEventListener("ended", function () { if (mine === generation && !run.finished) leaveQuestion(true); });
    });
    /* 면접 중에는 카드와 카메라를 그대로 두고 질문과 차례만 바꾼다. */
    run.card = showCard({
      step: 3, num: 1, cam: run.box, dots: [1, total], say: false, title: "",
      body: '<div class="jb-clock" role="timer"><p><i></i><span></span><b></b></p><div class="jb-progress"><span></span></div></div>' +
        '<div class="qd-actions jb-actions-left"><button type="button" class="qd-btn link" data-stop>여기서 끝내기</button>' +
        '<span class="jb-actions-main"><button type="button" class="qd-btn" data-retake hidden>다시 답변하기</button>' +
        '<button type="button" class="qd-btn primary" data-next></button></span></div>'
    });
    var title = run.card.querySelector(".qd-title");
    title.classList.add("jb-question");
    title.insertAdjacentHTML("beforebegin",
      '<ol class="jb-turns"><li data-turn="ask">면접관 질문</li><li data-turn="think">생각할 시간</li><li data-turn="answer">내 답변</li></ol>' +
      '<div class="jb-panelist"><span class="jb-face" aria-hidden="true"></span><p><b>AI 면접관</b><span></span></p></div>');
    play(run.box);
    on(run.card, "[data-next]", function () { if (run.turn === "answer") leaveQuestion(); else takeTurn("answer"); });
    on(run.card, "[data-retake]", function (value, button) {
      button.disabled = true;
      run.retakes -= 1;
      stopSegment(run).then(function () {
        run.segments = run.segments.filter(function (item) { return item.q_index !== run.index; });
        if (interview === run && !run.finished) takeTurn("answer");
      });
    });
    on(run.card, "[data-stop]", function () { leaveQuestion(true); });
    showQuestion("");
  }
  function showQuestion(lead) {
    var run = interview;
    var item = run.questions[run.index];
    var panelist = PANEL[item.panel];
    setDots(run.index + 1, run.questions.length);
    run.retakes = run.mode.retakes;
    run.card.querySelector(".qd-num").textContent = (run.index + 1) + " / " + run.questions.length;
    run.card.querySelector(".qd-label").textContent = item.label;
    run.card.querySelector(".jb-face").innerHTML = '<svg viewBox="0 0 48 48">' + panelist.face + '</svg>';
    run.card.querySelector(".jb-panelist p span").textContent = item.panel + " 담당";
    run.card.querySelector(".qd-card-main").scrollTop = 0;
    var title = run.card.querySelector(".qd-title");
    title.textContent = item.question;
    title.classList.remove("is-in");
    void title.offsetWidth;
    title.classList.add("is-in");
    title.focus({ preventScroll: true });
    takeTurn("ask");
    voice.speak(lead + item.question, function () { takeTurn("think"); }, panelist.pitch);
  }

  /* 누구 차례인지 화면에 표시하고 그 차례의 시간을 잰다. 시간이 다 되면 다음 차례로 저절로 넘어간다. */
  function takeTurn(turn) {
    var run = interview;
    var clock = run.card.querySelector(".jb-clock");
    var next = run.card.querySelector("[data-next]");
    var retake = run.card.querySelector("[data-retake]");
    var seconds = turn === "ask" ? 0 : run.mode[turn];
    var text = { ask: "면접관이 질문하고 있어요", think: "생각할 시간이에요. 녹화 전이에요", answer: "내 답변을 녹화하고 있어요" }[turn];
    voice.hush();
    run.turn = turn;
    run.card.setAttribute("data-turn", turn);
    run.card.querySelectorAll(".jb-turns li").forEach(function (li) {
      if (li.getAttribute("data-turn") === turn) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
    clock.classList.remove("is-ending");
    clock.querySelector("p span").textContent = text;
    next.textContent = turn !== "answer" ? "바로 답변하기" : run.index >= run.questions.length - 1 ? "면접 마치기" : "답변 마치기";
    retake.hidden = turn !== "answer" || run.retakes < 1;
    next.disabled = retake.disabled = turn === "answer"; // a double click must not skip the answer
    if (turn === "answer") {
      later(function () { next.disabled = retake.disabled = false; }, 900);
      startSegment(run);
      if (run.recorder.state === "inactive") run.recorder.start(1000); else if (run.recorder.state === "paused") run.recorder.resume();
    }
    runClock(run, seconds, function (left) {
      clock.querySelector("b").textContent = seconds ? clockText(left) : "";
      clock.querySelector(".jb-progress span").style.width = (seconds ? left / seconds * 100 : 0) + "%";
      clock.classList.toggle("is-ending", !!seconds && left <= 10);
    }, function () {
      if (turn === "answer") { leaveQuestion(false, "시간이 다 됐어요. 다음 질문이에요. "); return; }
      clock.querySelector("p span").textContent = "곧 녹화가 시작돼요";
      voice.speak("답변을 시작해 주세요.", function () { takeTurn("answer"); });
    });
  }
  function runClock(run, seconds, onTick, onDone) {
    var mine = generation;
    var clock = run.clock = {}; // the next turn replaces it, which stops this one
    var end = Date.now() + seconds * 1000;
    (function tick() {
      if (mine !== generation || run.clock !== clock) return;
      var left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      onTick(left);
      if (!seconds) return;
      if (left <= 0) onDone(); else later(tick, 250);
    })();
  }
  function leaveQuestion(stop, lead) {
    var run = interview;
    var buttons = run.card.querySelectorAll("button");
    run.clock = null;
    voice.hush();
    buttons.forEach(function (button) { button.disabled = true; });
    stopSegment(run).then(function () {
      if (interview !== run || run.finished) return;
      if (stop || run.index >= run.questions.length - 1) {
        if (run.recorder.state === "inactive") finishInterview(run); else run.recorder.stop();
        return;
      }
      if (run.recorder.state === "recording") run.recorder.pause();
      run.index += 1;
      buttons.forEach(function (button) { button.disabled = false; });
      showQuestion(lead || "");
    });
  }
  function finishInterview(run) {
    var mine = generation;
    if (run.finished) return;
    run.finished = true;
    run.clock = null;
    voice.hush();
    stopStream(run.stream);
    Promise.all(run.pending).then(function () { if (mine === generation) analyse(); });
  }
  /* 문항마다 답변 소리만 따로 녹음한다. 소리만 녹음하지 못하는 브라우저에서는 화질을 낮춘 영상으로 대신한다(전송 한도 25MB). */
  function startSegment(run) {
    var track = run.stream.getAudioTracks()[0].clone();
    var audio;
    try {
      audio = recorderFor(new MediaStream([track]), "audio");
      audio.recorder.start(1000);
    } catch (error) {
      console.warn("[AI Job Answer Segment]", error);
      audio = recorderFor(run.stream, "video", 400000);
      audio.recorder.start(1000);
    }
    var segment = { q_index: run.index, recorder: audio.recorder, startedAt: Date.now() };
    segment.done = new Promise(function (resolve) {
      audio.recorder.addEventListener("stop", function () {
        track.stop();
        run.segments.push({ q_index: segment.q_index, blob: audio.blob(),
                            duration: Math.max(1, Math.round((Date.now() - segment.startedAt) / 1000)) });
        resolve();
      });
    });
    run.segment = segment;
    run.pending.push(segment.done);
  }
  function stopSegment(run) {
    var segment = run.segment;
    run.segment = null;
    if (!segment) return Promise.resolve();
    if (segment.recorder.state !== "inactive") segment.recorder.stop();
    return segment.done;
  }

  /* ── 4. AI 결과표 ── */
  function csrf() {
    var input = root.querySelector("input[name='csrfmiddlewaretoken']");
    return input ? input.value : "";
  }
  async function post(url, body, headers) {
    var response = await fetch(url, {
      method: "POST", credentials: "same-origin", body: body,
      headers: Object.assign({ "X-CSRFToken": csrf() }, headers || {})
    });
    var data = await response.json().catch(function () { return {}; });
    if (!response.ok || !data.ok) throw new Error(data.error || "요청을 처리하지 못했어요.");
    return data;
  }
  async function transcribe(run, segment) {
    var form = new FormData();
    var extension = segment.blob.type.indexOf("mp4") >= 0 ? "m4a" : "webm";
    form.append("media", segment.blob, "answer-" + (segment.q_index + 1) + "." + extension);
    form.append("attempt", String(run.attempt));
    form.append("q_index", String(segment.q_index));
    form.append("duration", String(segment.duration));
    return (await post("/api/job/transcribe-answer/", form)).answer;
  }
  async function analyse() {
    var run = interview;
    var mine = generation;
    var segments = run.segments.filter(function (item) { return item.blob.size > 500; });
    if (!segments.length) {
      var silent = run.segments.length > 0;
      var none = showCard({
        step: 3, art: "alert",
        title: silent ? "답변 소리가 녹음되지 않았어요." : "아직 답변한 문항이 없어요.",
        sub: silent ? "마이크를 확인한 뒤 다시 면접을 진행해 주세요." : "한 문항이라도 답변하면 결과표를 볼 수 있어요.",
        body: '<div class="qd-actions"><button type="button" class="qd-btn primary" data-go>' +
          (silent ? "마이크부터 다시 확인" : "면접 다시 시작하기") + '</button></div>'
      });
      on(none, "[data-go]", silent ? askDeviceTest : askInterview);
      return;
    }
    var el = showCard({
      step: 4, num: 1, art: "report",
      title: "면접 보느라 고생하셨어요. 결과표를 만들고 있어요.",
      sub: "잠시만 기다려 주세요. 이 화면을 닫으면 결과를 볼 수 없어요.",
      body: '<p class="qd-line" data-now></p><div class="jb-progress"><span></span></div>'
    });
    function progress(text, part) {
      el.querySelector("[data-now]").textContent = text;
      el.querySelector(".jb-progress span").style.width = Math.round(part * 100) + "%";
    }
    try {
      for (var i = 0; i < segments.length; i += 1) {
        progress("답변을 글로 옮기고 있어요. (" + (i + 1) + " / " + segments.length + ")", (i + 0.3) / (segments.length + 1));
        // a retry after an error only sends the answers that are not written down yet
        if (!run.transcripts[segments[i].q_index]) run.transcripts[segments[i].q_index] = await transcribe(run, segments[i]);
        if (mine !== generation) return;
      }
      progress("직무와 경력 기준으로 AI가 평가하고 있어요.", (segments.length + 0.4) / (segments.length + 1));
      var data = await post("/api/job/analyze/", JSON.stringify({
        attempt: run.attempt, profile: { name: state.name || "게스트", region: state.region || "미입력" }
      }), { "Content-Type": "application/json" });
      if (mine !== generation) return;
      if (!data.result) throw new Error("AI 분석 결과가 비어 있어요.");
      state.remaining = data.remaining;
      showReport(data.result, run);
    } catch (error) {
      console.error("[AI Job Analysis]", error);
      if (mine !== generation) return;
      var failed = showCard({
        step: 4, num: 1, art: "alert",
        title: "결과표를 만들지 못했어요.",
        sub: esc(error.message || "잠시 뒤 다시 시도해 주세요."),
        body: '<p class="qd-line">녹음한 답변은 그대로 있으니 면접을 다시 보지 않아도 돼요.</p>' +
          '<div class="qd-actions"><button type="button" class="qd-btn primary" data-go>다시 시도</button></div>'
      });
      on(failed, "[data-go]", function () { analyse(); });
    }
  }
  function notes(title, items) {
    if (!Array.isArray(items) || !items.length) return "";
    return '<div><h3>' + title + '</h3><ul>' + items.map(function (item) { return '<li>' + esc(item) + '</li>'; }).join("") + '</ul></div>';
  }
  /* 왼쪽은 면접관의 질문, 오른쪽은 내 답변. */
  function talk(run, feedback) {
    return '<div class="jb-talk"><h3>면접관 질문과 내 답변</h3><ol>' + run.questions.map(function (item, index) {
      var answer = run.transcripts[index];
      var note = answer && feedback.filter(function (f) { return f.q_index === index; })[0];
      return '<li><div class="is-them"><b>AI 면접관 · ' + esc(item.label) + '</b><p>' + esc(item.question) + '</p></div>' +
        '<div class="is-me' + (answer ? "" : " is-empty") + '"><b>나' + (answer ? " · " + spell(answer.duration) : "") + '</b><p>' +
          (answer ? esc(answer.answer) : "답변하지 않았어요.") + '</p></div>' +
        (note ? '<p class="jb-note"><b>AI 의견 ' + esc(note.score) + ' / 5</b> ' + esc(note.feedback) + '</p>' : "") + '</li>';
    }).join("") + '</ol></div>';
  }
  function showReport(result, run) {
    var replay = run.replay;
    var scores = result.scores || {};
    var rows = [["전문 지식", scores.expertise], ["실무 대응력", scores.field_response], ["문제 해결력", scores.problem_solving],
                ["커뮤니케이션", scores.communication], ["성장 가능성", scores.growth_potential]];
    var el = showCard({
      step: 4, num: 2,
      title: (state.name ? esc(state.name) + "님의 " : "") + "AI 면접 결과표예요.",
      say: "AI 면접 결과표가 나왔어요. 점수와 의견을 확인해 주세요.",
      body: '<div class="jb-result"><div>' +
          '<div class="jb-grade"><b>' + esc(result.grade || "-") + '</b><span>등급 · ' + esc(result.overall_score || 0) + '점</span></div>' +
          '<dl class="jb-scores">' + rows.map(function (row) {
            var score = Number(row[1]) || 0;
            return '<div><dt>' + row[0] + '</dt><dd>' + score + ' / 5</dd><span class="jb-bar"><i style="width:' + score * 20 + '%"></i></span></div>';
          }).join("") + '</dl></div>' +
        '<div class="jb-notes">' +
          (result.summary ? '<div><h3>요약</h3><p>' + esc(result.summary) + '</p></div>' : "") +
          notes("강점", result.strengths) + notes("보완할 점", result.improvements) +
          (result.recommendation ? '<div><h3>채용 의견</h3><p>' + esc(result.recommendation) + '</p></div>' : "") +
        '</div></div>' +
        talk(run, result.question_feedback || []) +
        (replay ? '<details class="jb-replay"><summary>내 면접 영상 다시 보기</summary><video controls playsinline preload="metadata"></video></details>' : "") +
        '<p class="jb-small">결과는 테스트 분석용 초안이며 실제 채용 결과를 보장하지 않아요. 영상은 서버에 저장하지 않아서 이 화면을 닫으면 사라져요.</p>' +
        '<div class="qd-actions"><button type="button" class="qd-btn" data-again>다시 면접 보기</button>' +
          '<a class="qd-btn primary" href="/api/job/download-report/" download>PDF 결과표 받기</a></div>'
    });
    if (replay) el.querySelector(".jb-replay video").src = replay;
    on(el, "[data-again]", function () { askInterview(); });
  }

  /* ── 정리: 다시 시작하거나 화면을 떠날 때 카메라·녹화·임시 영상을 모두 끝낸다. ── */
  function cleanup() {
    generation += 1;
    voice.hush();
    timers.splice(0).forEach(function (id) { window.clearTimeout(id); });
    [testRecorder, interview, interview && interview.segment].forEach(function (item) {
      if (!item) return;
      try { if (item.recorder && item.recorder.state !== "inactive") item.recorder.stop(); } catch (e) { /* already stopped */ }
      stopStream(item.stream);
    });
    testRecorder = null;
    interview = null;
    root.querySelectorAll("video").forEach(function (video) {
      video.pause();
      video.srcObject = null;
      video.removeAttribute("src");
      video.load(); // lets go of the blob below before it is revoked
    });
    blobUrls.splice(0).forEach(function (url) { URL.revokeObjectURL(url); });
  }
  window.addEventListener("pagehide", cleanup);
  window.addEventListener("pageshow", function (event) { if (event.persisted) window.location.reload(); });

  startButton.addEventListener("click", function () {
    startButton.disabled = true;
    voice.speak(GREETING, function () {
      intro.classList.add("is-leaving");
      window.setTimeout(function () {
        intro.hidden = true;
        work.hidden = false;
        askCareer();
      }, 450);
    });
  });
})();
