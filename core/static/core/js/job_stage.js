/* AI건설 구인구직 영상 면접: AI 수량산출처럼 화면 전체에서 한 번에 카드 한 장씩 진행한다.
   프로필(경력·직무·이름) → 장비 확인(5초 녹화) → 영상 면접(5문항) → AI 결과표.
   질문마다 음성만 따로 녹음해 /api/job/transcribe-answer/ 로 글로 옮기고 /api/job/analyze/ 로 평가한다.
   전체 영상은 이 브라우저에서 다시 보기로만 쓴다. */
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
  var INTRO_QUESTION = "소개 1분 스피치입니다. 본인의 경력, 강점, 지원 직무와 연결해서 1분 정도로 답변해 주세요.";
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

  // 직무 × 경력별 면접 질문. 1분 자기소개 뒤에 앞의 네 문항을 묻는다.
  var questionBank = {
    "공사": {
      "신입": [
        "현장에 처음 투입되었을 때, 도면·시방서·작업지시서 중 어떤 순서로 확인하고 작업을 준비하겠습니까?",
        "철근 배근 검측 전에 반드시 확인해야 하는 항목을 피복, 정착·이음, 간격, 개구부 보강 기준으로 설명해 주세요.",
        "콘크리트 타설 전 현장에서 확인해야 할 준비사항을 레미콘, 펌프카, 타설구획, 진동다짐 기준으로 말해 주세요.",
        "협력업체 작업자가 도면과 다르게 시공하려고 할 때 신입 현장기사로서 어떻게 보고하고 조치하겠습니까?",
        "작업 중 안전 위험요소를 발견했을 때 즉시 해야 할 조치와 보고 순서를 설명해 주세요."
      ],
      "중견": [
        "골조 공정이 지연될 때 원인을 인력, 자재, 장비, 선행공정, 도면 이슈로 나누어 어떻게 분석하겠습니까?",
        "현장에서 설계변경이 발생했을 때 도면 반영, 협력업체 지시, 공정 영향 검토를 어떤 순서로 처리하겠습니까?",
        "반복 품질하자가 발생했을 때 원인 파악부터 재발방지대책까지 실무적으로 어떻게 정리하겠습니까?",
        "공정, 품질, 안전 요구사항이 서로 충돌할 때 현장관리자로서 어떤 기준으로 우선순위를 정하겠습니까?",
        "협력업체 작업 지연이 전체 공정에 영향을 줄 때 회의, 지시, 기록, 보고를 어떻게 진행하겠습니까?"
      ],
      "시니어": [
        "현장 전체 공정이 지연될 위험이 있을 때 만회공정표를 어떤 기준으로 만들고 어떤 리스크를 먼저 통제하겠습니까?",
        "골조 사이클을 단축하기 위해 형틀, 철근, 설비매립, 타설 순서를 어떻게 조정할 수 있습니까?",
        "발주처, 감리, 협력업체 의견이 충돌할 때 현장 책임자 입장에서 의사결정 기준을 설명해 주세요.",
        "중대 품질·안전 이슈가 발생했을 때 본사 보고, 현장 조치, 대외 대응을 어떤 순서로 진행하겠습니까?",
        "후배 현장기사에게 공사관리 실무를 교육한다면 가장 먼저 가르칠 기준과 습관은 무엇입니까?"
      ]
    },

    "공무": {
      "신입": [
        "공무 업무에서 도급계약서, 내역서, 도면, 시방서를 각각 어떤 목적으로 확인하는지 설명해 주세요.",
        "기성청구를 준비할 때 물량, 사진대지, 검측서류, 세금계산서 중 어떤 자료가 필요한지 말해 주세요.",
        "설계변경 요청이 들어왔을 때 신입 공무 담당자로서 가장 먼저 확인해야 할 자료는 무엇입니까?",
        "협력업체에서 추가공사비를 요청했을 때 근거자료를 어떻게 받아야 한다고 생각합니까?",
        "공문 작성 시 제목, 근거, 요청사항, 첨부자료를 어떻게 정리해야 하는지 설명해 주세요."
      ],
      "중견": [
        "설계변경이 발생했을 때 계약금액, 공기, 물량, 단가 영향을 어떤 순서로 검토하겠습니까?",
        "기성청구에서 발주처와 협력업체 물량이 다를 때 어떻게 대조하고 조정하겠습니까?",
        "공사비 증액 근거자료를 만들 때 도면, 사진, 회의록, 지시서, 내역서를 어떻게 연결하겠습니까?",
        "정산 단계에서 누락을 줄이기 위해 어떤 체크리스트를 운영하겠습니까?",
        "발주처 문서 대응에서 법적·계약적 리스크를 줄이기 위한 핵심 기준은 무엇입니까?"
      ],
      "시니어": [
        "프로젝트 공무 책임자로서 설계변경, 클레임, 정산 리스크를 사전에 관리하는 체계를 설명해 주세요.",
        "대규모 증액 이슈가 발생했을 때 발주처 설득자료를 어떤 논리로 구성하겠습니까?",
        "공기연장 클레임을 준비할 때 일정표, 지연사유, 책임소재, 비용영향을 어떻게 입증하겠습니까?",
        "협력업체 정산과 발주처 정산이 충돌할 때 손실을 줄이는 협상 전략을 설명해 주세요.",
        "현장 공무팀을 운영할 때 문서관리와 비용관리 기준을 어떻게 표준화하겠습니까?"
      ]
    },

    "견적/예산": {
      "신입": [
        "도면을 보고 수량산출을 시작할 때 도면목록, 축척, 범례, 일반사항 중 무엇을 먼저 확인하겠습니까?",
        "콘크리트, 철근, 거푸집 수량을 산출할 때 각각 어떤 기준과 단위를 사용해야 합니까?",
        "견적 내역서에서 품명, 규격, 단위, 수량, 단가를 확인할 때 자주 발생하는 실수는 무엇입니까?",
        "협력업체 견적서를 비교할 때 단순 총액 외에 어떤 항목을 봐야 합니까?",
        "수량 누락을 발견했을 때 원인을 추적하고 기록하는 방법을 설명해 주세요.",
        "실행예산이 무엇이고 도급내역, 실행내역, 협력업체 계약이 어떻게 연결되는지 설명해 주세요.",
        "공사비를 관리할 때 직접공사비, 간접비, 일반관리비를 어떻게 구분합니까?",
        "월별 원가보고 자료를 볼 때 예산, 실적, 잔여금액 중 어떤 항목을 확인해야 합니까?",
        "협력업체 계약금액이 실행예산을 초과할 때 어떤 자료를 먼저 확인하겠습니까?",
        "견적·예산 담당자로서 숫자 오류를 줄이기 위한 본인만의 검토 방법을 설명해 주세요."
      ],
      "중견": [
        "입찰 견적 검토 시 도면 누락, 물량 오류, 특기시방, 현장조건 리스크를 어떻게 체크하겠습니까?",
        "협력업체 견적 비교표를 만들 때 포함범위, 제외범위, 단가조건, 지급조건을 어떻게 정리하겠습니까?",
        "단가 적정성을 판단할 때 실적단가, 물가자료, 협력업체 견적, 현장조건을 어떻게 비교하겠습니까?",
        "견적 단계에서 VE 가능 항목을 찾는 기준과 보고 방식을 설명해 주세요.",
        "짧은 입찰기간 안에 견적 정확도를 높이기 위한 우선순위와 검토 루틴을 설명해 주세요.",
        "실행예산 편성 시 도급내역, 견적자료, 협력업체 계약, 현장조건을 어떤 순서로 반영하겠습니까?",
        "원가 초과가 예상될 때 물량, 단가, 공법, 공기, 간접비 중 어떤 기준으로 원인을 분석하겠습니까?",
        "잠정실행과 본실행의 차이를 어떻게 관리하고 보고하겠습니까?",
        "월별 원가회의에서 핵심적으로 보고해야 할 지표와 리스크를 설명해 주세요.",
        "VE 또는 설계변경이 예산에 미치는 영향을 어떻게 검토하고 기록하겠습니까?"
      ],
      "시니어": [
        "대형 프로젝트 입찰 견적 총괄 시 가장 먼저 리스크로 보는 항목과 검토 체계를 설명해 주세요.",
        "견적금액과 실행예산 사이 차이가 클 때 원인을 어떻게 분해하고 의사결정하겠습니까?",
        "협력업체 견적이 비정상적으로 낮을 때 어떤 리스크를 검토하고 어떻게 대응하겠습니까?",
        "수량산출 자동화 또는 BIM 기반 견적을 실무에 도입한다면 어떤 검증 절차가 필요합니까?",
        "견적·예산팀 후배에게 가장 먼저 가르칠 수량산출 검토 기준은 무엇입니까?",
        "프로젝트 전체 실행예산을 총괄할 때 초기 편성 단계에서 가장 중요하게 보는 리스크는 무엇입니까?",
        "현장 원가율이 악화될 때 본사와 현장이 함께 판단해야 할 원인과 조치안을 설명해 주세요.",
        "잠정실행, 본실행, 준공정산까지 이어지는 예산관리 체계를 어떻게 표준화하겠습니까?",
        "대규모 증액·감액 이슈가 손익에 미치는 영향을 경영진에게 어떻게 보고하겠습니까?",
        "견적·예산 조직을 운영할 때 후배들에게 강조할 원가관리 기준은 무엇입니까?"
      ]
    },

    "BIM": {
      "신입": [
        "Revit 모델에서 레벨, 그리드, 패밀리, 파라미터가 왜 중요한지 설명해 주세요.",
        "BIM 모델에서 수량을 추출할 때 모델링 기준과 도면 기준을 어떻게 비교해야 합니까?",
        "도면과 모델이 다를 때 신입 BIM 담당자로서 어떻게 확인하고 보고하겠습니까?",
        "Dynamo 자동화를 처음 적용한다면 어떤 반복작업부터 자동화해보고 싶습니까?",
        "모델링 속도와 정확도 중 실무에서 어떤 기준으로 균형을 잡아야 한다고 생각합니까?"
      ],
      "중견": [
        "BIM 모델 기반 수량산출을 실무에 적용할 때 모델 품질검토 절차를 설명해 주세요.",
        "Revit 파라미터 표준화가 수량산출과 공정관리에서 중요한 이유를 설명해 주세요.",
        "도면 변경이 발생했을 때 모델, 수량, 시트, 산출표를 어떻게 동기화하겠습니까?",
        "Dynamo로 수량산출 자동화를 만든다면 입력값, 필터링, 검증값을 어떻게 설계하겠습니까?",
        "현장 실무자가 BIM 결과를 신뢰하게 만들기 위해 어떤 검증자료를 함께 제공하겠습니까?"
      ],
      "시니어": [
        "프로젝트 BIM 운영 기준을 수립할 때 모델링 범위, LOD, 파라미터, 산출기준을 어떻게 정하겠습니까?",
        "BIM 수량과 기존 엑셀 산출 수량이 다를 때 원인 분석과 최종 판단 기준을 설명해 주세요.",
        "BIM 자동화를 현장 원가·공정·품질 업무와 연결한다면 어떤 순서로 구축하겠습니까?",
        "모델 품질이 낮은 프로젝트에서 BIM 활용도를 높이기 위한 현실적인 운영 전략을 설명해 주세요.",
        "BIM 조직 또는 자동화 팀을 운영할 때 기술개발과 실무적용 사이 균형을 어떻게 잡겠습니까?"
      ]
    }
  };

  var state = { career: "", field: "", name: "", region: "" };
  var interview = null;      // the running interview: stream, recorder, questions, answers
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
    function speak(text, onDone) {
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
  function recorderFor(stream, mode) {
    var mime = mimeFor(mode);
    var recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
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

  /* ── 3. AI 영상 면접 ── */
  function askInterview() {
    cleanup();
    var el = showCard({
      step: 3, num: 1, art: "person",
      title: "이제 실전 면접을 시작할게요.",
      say: "이제 실전 면접을 시작할게요. 1분 자기소개와 직무 질문까지 모두 다섯 문항이에요.",
      body: '<ul class="jb-facts">' +
          '<li>1분 자기소개와 직무 질문까지 모두 5문항이에요.</li>' +
          '<li>질문을 읽어 드린 뒤 답변 녹음을 시작해요. 카메라를 보며 말로 답해 주세요.</li>' +
          '<li>답변이 끝나면 ‘다음 질문’을 눌러 주세요.</li></ul>' +
        '<div class="qd-actions"><button type="button" class="qd-btn primary glow" data-go>면접 시작하기</button></div>'
    });
    on(el, "[data-go]", function (value, button) {
      button.disabled = true;
      voice.hush();
      openCamera(getReady, askInterview);
    });
  }
  function buildQuestions() {
    var group = questionBank[state.field] || questionBank["공사"];
    return [INTRO_QUESTION].concat(group[state.career] || group["중견"]).slice(0, 5);
  }
  function getReady(stream) {
    var box = camera(stream, true);
    interview = { stream: stream, box: box, recorder: null, questions: buildQuestions(), index: 0,
                  segment: null, segments: [], pending: [], transcripts: {}, startedAt: 0, replay: null, video: null };
    var el = showCard({
      step: 3, num: 2, cam: box,
      title: "10초 뒤에 첫 질문이 나와요.",
      sub: "카메라를 보고 자세를 편하게 잡아 주세요.",
      body: '<div class="qd-actions"><button type="button" class="qd-btn" data-go>바로 시작하기</button></div>'
    });
    play(box);
    var begin = countdown(box, 10, beginInterview);
    on(el, "[data-go]", function () { begin(); });
  }
  function beginInterview() {
    var mine = generation;
    var run = interview;
    var full;
    try { full = recorderFor(run.stream, "video"); } catch (error) {
      cleanup();
      cameraFailed(error, askInterview);
      return;
    }
    run.recorder = full.recorder;
    run.startedAt = Date.now();
    full.recorder.addEventListener("stop", function () {
      stopStream(run.stream);
      if (mine !== generation) return;
      run.video = full.blob();
      run.replay = blobUrl(run.video);
      Promise.all(run.pending).then(function () { if (mine === generation) analyse(); });
    });
    full.recorder.start(1000);
    showQuestion();
  }

  /* 면접 중에는 카드와 카메라를 그대로 두고 질문만 바꾼다. */
  function showQuestion() {
    var run = interview;
    var total = run.questions.length;
    var last = run.index >= total - 1;
    var question = run.questions[run.index];
    if (run.index === 0) {
      run.card = showCard({
        step: 3, num: 1, cam: run.box, dots: [1, total], say: false, title: "",
        body: '<span class="jb-rec" data-rec><i></i><span></span></span>' +
          '<div class="qd-actions jb-actions-left"><button type="button" class="qd-btn link" data-stop>여기까지 답하고 끝내기</button>' +
          '<button type="button" class="qd-btn primary" data-next></button></div>'
      });
      run.card.querySelector(".qd-title").classList.add("jb-question");
      play(run.box);
      on(run.card, "[data-next]", next);
      on(run.card, "[data-stop]", function () { leaveQuestion(true); });
    }
    setDots(run.index + 1, total);
    run.card.querySelector(".qd-num").textContent = (run.index + 1) + " / " + total;
    run.card.querySelector(".qd-label").textContent = labelOf(FIELDS, state.field);
    run.card.querySelector(".qd-card-main").scrollTop = 0;
    var title = run.card.querySelector(".qd-title");
    title.textContent = question;
    title.classList.remove("is-in");
    void title.offsetWidth;
    title.classList.add("is-in");
    if (run.index) title.focus({ preventScroll: true });
    var rec = run.card.querySelector("[data-rec]");
    var nextButton = run.card.querySelector("[data-next]");
    rec.classList.remove("is-on");
    rec.lastElementChild.textContent = "질문을 읽어 드리고 있어요";
    nextButton.textContent = "바로 답변하기";
    nextButton.disabled = false;

    function answerNow() {
      var mine = generation;
      voice.hush();
      startSegment(run, question);
      rec.classList.add("is-on");
      nextButton.textContent = last ? "면접 마치기" : "다음 질문";
      nextButton.disabled = true; // a double click on "바로 답변하기" must not skip the answer
      later(function () { nextButton.disabled = false; }, 900);
      var from = Date.now();
      var at = run.index;
      (function clock() {
        if (mine !== generation || !run.answering || run.index !== at) return;
        var s = Math.floor((Date.now() - from) / 1000);
        rec.lastElementChild.textContent = "답변 녹음 중 " + String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
        later(clock, 500);
      })();
    }
    function next() {
      if (run.answering) leaveQuestion(false); else run.answerNow();
    }
    run.answering = false;
    run.answerNow = function () { if (!run.answering) { run.answering = true; answerNow(); } };
    run.next = next;
    voice.speak(question, run.answerNow);
  }
  function leaveQuestion(stop) {
    var run = interview;
    var buttons = run.card.querySelectorAll("button");
    run.answering = false;
    buttons.forEach(function (button) { button.disabled = true; });
    voice.hush();
    stopSegment(run).then(function () {
      if (interview !== run) return;
      if (stop || run.index >= run.questions.length - 1) {
        if (run.recorder.state !== "inactive") run.recorder.stop();
        return;
      }
      run.index += 1;
      buttons.forEach(function (button) { button.disabled = false; });
      showQuestion();
    });
  }
  function startSegment(run, question) {
    var track = run.stream.getAudioTracks()[0];
    if (!track) { run.segmentFailed = true; return; }
    try {
      track = track.clone();
      var audio = recorderFor(new MediaStream([track]), "audio");
      var segment = { index: run.index, recorder: audio.recorder, startedAt: Date.now() };
      segment.done = new Promise(function (resolve) {
        audio.recorder.addEventListener("stop", function () {
          track.stop();
          run.segments.push({ q_index: segment.index, question: question, blob: audio.blob(),
                              duration: Math.max(1, Math.round((Date.now() - segment.startedAt) / 1000)) });
          resolve();
        });
      });
      audio.recorder.start(1000);
      run.segment = segment;
      run.pending.push(segment.done);
    } catch (error) {
      console.warn("[AI Job Answer Segment]", error);
      run.segmentFailed = true; // analyse() then uses the sound of the whole video
      track.stop();
    }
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
  async function transcribe(segment) {
    var form = new FormData();
    var extension = segment.blob.type.indexOf("mp4") >= 0 ? "m4a" : "webm";
    form.append("media", segment.blob, "answer-" + (segment.q_index + 1) + "." + extension);
    form.append("q_index", String(segment.q_index));
    form.append("question", segment.question);
    form.append("duration", String(segment.duration));
    return (await post("/api/job/transcribe-answer/", form)).answer;
  }
  async function analyse() {
    var run = interview;
    var mine = generation;
    var segments = run.segments.filter(function (item) { return item.blob.size > 500; });
    if (!segments.length && run.segmentFailed && run.video && run.video.size > 500) {
      segments = [{ q_index: 0, question: "전체 영상면접 답변 — 질문 순서: " + run.questions.join(" / "),
                    duration: Math.max(1, Math.round((Date.now() - run.startedAt) / 1000)), blob: run.video }];
    }
    if (!segments.length) {
      var none = showCard({
        step: 3, art: "alert", title: "답변 소리가 녹음되지 않았어요.",
        sub: "마이크를 확인한 뒤 다시 면접을 진행해 주세요.",
        body: '<div class="qd-actions"><button type="button" class="qd-btn primary" data-go>마이크부터 다시 확인</button></div>'
      });
      on(none, "[data-go]", function () { askDeviceTest(); });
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
        if (!run.transcripts[segments[i].q_index]) run.transcripts[segments[i].q_index] = await transcribe(segments[i]);
        if (mine !== generation) return;
      }
      progress("직무와 경력 기준으로 AI가 평가하고 있어요.", (segments.length + 0.4) / (segments.length + 1));
      var data = await post("/api/job/analyze/", JSON.stringify({
        profile: { name: state.name || "게스트", region: state.region || "미입력", career: state.career, field: state.field },
        answers: segments.map(function (item) { return run.transcripts[item.q_index]; })
      }), { "Content-Type": "application/json" });
      if (mine !== generation) return;
      if (!data.result) throw new Error("AI 분석 결과가 비어 있어요.");
      showReport(data.result, run.replay);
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
  function showReport(result, replay) {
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
