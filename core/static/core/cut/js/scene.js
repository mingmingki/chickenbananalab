// A text becomes scenes: where it is cut, and which drawn place goes with what is said. No screen and no files here.
import { sentences } from "@cut/spell";

// Words that tell where something happens. "=word" has to stand alone (only an ending such as 은, 에서 may follow), "~word" is only a weak hint.
const WORDS = {
  cafe: "카페|커피|라떼|라테|아메리카노|에스프레소|디저트|케이크|빵집|베이커리|브런치|바리스타|원두|찻집|coffee|cafe|café",
  restaurant: "고깃집|삼겹살|갈비|한우|맛집|식당|회식|외식|국밥|냉면|찌개|밥집|파스타|초밥|치킨|짜장|짬뽕|칼국수|라멘|돈가스|배달 음식|~메뉴|~맛있|~=점심|restaurant",
  kitchen: "요리|레시피|부엌|주방|냉장고|프라이팬|냄비|도시락|반찬|집밥|에어프라이어|전자레인지|밀가루|양념|설거지|볶아|볶음|끓여|끓인|구워|삶아|썰어|~재료|kitchen|recipe|cooking",
  market: "시장에|시장이|시장 골목|재래시장|전통시장|장보기|장을 보|채소|과일|떡볶이|붕어빵|호떡|장바구니|농산물|~물가",
  store: "편의점|마트|슈퍼마켓|과자|음료수|컵라면|삼각김밥|계산대|신상품|~할인|~=가격|~쇼핑",
  bar: "술집|칵테일|위스키|와인|맥주|=술|숙취",
  pojang: "포장마차|야식|소주|어묵|오뎅|노점|=안주",
  neon: "번화가|밤거리|네온|클럽|불금|간판이",
  street: "길거리|=거리|동네|상가|상권|~=길|~가게|~걸어|~걷다|~외출|street",
  alley: "골목|언덕길|달동네|돌담",
  crossing: "도심|퇴근길|출근길|사거리|횡단보도|빌딩|신호등|교차로|~도시|~서울|~교통|~사람들|city",
  busstop: "정류장|버스를 기다|버스가 안",
  bus: "버스",
  subway: "지하철|전철|subway",
  platform: "승강장|플랫폼에|지하철역|환승",
  station: "기차|=ktx|열차|간이역|train",
  airport: "공항|출국|입국|해외여행|면세점|여권|탑승|=유럽|~여행|airport|~travel",
  plane: "비행기|기내|승무원|항공권|기장|flight",
  apartments: "아파트|전세|월세|분양|청약|부동산|단지|집값|재건축|재개발|내 집 마련|주택|이웃|층간소음|~대출|~이사",
  living: "거실|소파|텔레비전|=tv|인테리어|청소기|=가족|=집에서|집안일|정리 정돈|~청소|~=집|~=집에|living room",
  bedroom: "침실|침대|잠을|잠이|잠들|=잠|수면|불면|이불|베개|기상|늦잠|꿀잠|알람|일어나자마자|아침에 일어|bedroom|sleep",
  studio: "원룸|자취|혼자 사|1인 가구",
  rooftop: "옥탑",
  kids: "아이 방|육아|=아기|유아|장난감|~어린이|~아이들|~아이가|~아이를|~아이와|돌잔치",
  bathroom: "욕실|화장실|샤워|목욕|양치|세수|스킨케어|머리를 감|치약|비누|세면대|탈모|~피부",
  office: "회사|사무실|직장|월급|업무|야근|출근|퇴근|동료|엑셀|보고서|노트북|이메일|연봉|재택|문서|칼퇴|~컴퓨터|~프로그램|~일하|~자동화|office|~work",
  boss: "사장님|대표님|임원|면접|창업|=사업|주식|투자|부자|재테크|저축|적금|~=돈|~=돈이|~성공|business|~money",
  meeting: "회의|미팅|발표|프레젠테이션|기획|협상|계약|매출|마케팅|거래처|~전략|~고객|meeting",
  newsroom: "뉴스|속보|방송|앵커|보도|유튜브|유튜버|라이브|구독자|기자|~소식|~채널|~조회수|news",
  court: "법원|재판|판사|변호사|소송|법률|판결|벌금|과태료|=법이|=법은|=법을|~신고",
  interrogation: "경찰|형사|수사|취조|범인|용의자|탐정|미스터리|사기꾼|사기를|범죄",
  hospital: "병실|입원|수술|환자|문병",
  ward: "병원|의사|간호사|진료|건강검진|검진|약국|증상|치료|=약을|~건강|~면역|hospital|doctor|~health",
  infirmary: "보건실|=감기|열이 나|독감",
  classroom: "교실|수업|학생|선생님|시험|공부|숙제|수능|학원|짝꿍|반 친구|~학교|~배우|classroom|~school|~study",
  corridor: "학교 복도|지각",
  schoolgate: "교문|입학|졸업|등교|하교|개학|새 학기",
  field: "운동장|축구|달리기|체육대회|야구|육상|마라톤|월드컵|football|soccer",
  gym: "체육관|농구|배구|배드민턴|탁구|태권도",
  library: "도서관|독서|서점|소설|작가|글쓰기|인문학|=책|=책을|책 한 권|library|~book",
  cafeteria: "급식|구내식당|식판|학식",
  science: "과학|실험|화학|발명|현미경|=연구|연구 결과|연구팀|~물질|~원리|science",
  music: "음악실|피아노|합창|악기|기타를|바이올린|~=음악|~노래",
  lecture: "대학|강의|교수|전공|장학금|캠퍼스|강연|세미나|강좌|자격증",
  roof: "학교 옥상|=옥상",
  park: "공원|벤치|산책|강아지|반려견|고양이|피크닉|나들이|소풍|자전거|~오후|park|~walk",
  hangang: "한강|강변|러닝|조깅|=강가",
  playground: "놀이터|그네|미끄럼틀|어릴 때|어린 시절|어렸을",
  parking: "주차|자동차|차량|운전|중고차|=차를|전기차|세차|기름값|~car",
  harbour: "항구|어시장|어부|배를 타|부두|수산|회를 먹|횟집",
  bridge: "대교|다리를 건|다리 위",
  construction: "공사|현장|건설|건축|시공|콘크리트|철근|크레인|안전모|굴착기|비계|타설|시멘트|토목|건물을 짓|작업자|감리|안전관리|거푸집|미장|방수|레미콘|construction|~concrete",
  karaoke: "노래방",
  stage: "콘서트|무대|공연|아이돌|가수|뮤지컬|축제|=k팝|케이팝|댄스|춤을|~팬들|concert",
  cinema: "영화|극장|팝콘|드라마|넷플릭스|배우가|시사회|movie",
  pcroom: "게임|피시방|=pc방|게이머|롤드컵|e스포츠|~컴퓨터|gaming",
  fitness: "헬스|근육|다이어트|스쿼트|아령|단백질|체중|살을 빼|살이 빠|살 빼|요가|필라테스|스트레칭|뱃살|~운동|workout|fitness",
  pool: "수영|물놀이|워터파크",
  fair: "놀이공원|롤러코스터|회전목마|놀이기구|관람차|데이트",
  camp: "캠핑|텐트|모닥불|글램핑|불멍|차박|camping",
  beach: "바다|해변|해수욕|파도|모래사장|서핑|바닷가|제주|해운대|~휴가|beach|ocean|~sea",
  island: "무인도|열대|하와이|몰디브|휴양지|야자수|=발리|=섬|=섬에",
  lighthouse: "등대",
  undersea: "바닷속|바다 속|물고기|잠수|심해|상어|고래|해녀|산호|다이빙|문어|거북이",
  lake: "호수|낚시|저수지|=강에",
  waterfall: "폭포|계곡",
  mountain: "등산|=정상|=산|=산에|산꼭대기|설악산|한라산|지리산|북한산|백두산|트레킹|~=도전|mountain|hiking",
  forest: "=숲|숲속|숲길|피톤치드|버섯|~나무|=자연|자연 속|forest",
  bamboo: "대나무|죽녹원",
  cherry: "벚꽃|봄꽃|벚나무|cherry blossom",
  meadow: "꽃밭|=꽃|=꽃이|튤립|풍차|정원|나비|들판|garden",
  hill: "=언덕|초원",
  country: "시골|농사|논밭|농부|할머니|할아버지|고향|마을 회관|밭에|밭을|농촌|귀농|외갓집|텃밭",
  desert: "사막|이집트|피라미드|낙타|오아시스",
  cave: "동굴|종유석",
  volcano: "화산|용암|공룡|마그마|멸종|지진",
  ruins: "유적|고대|문명|그리스|로마 제국|신화",
  castle: "=성|왕자|공주|동화|옛날 옛적|옛날 옛날",
  hall: "=왕|=왕이|임금|왕실|귀족|왕좌|여왕|황제",
  cathedral: "성당|교회|예배|결혼식|기도|신부님|결혼",
  hanok: "한옥|사극|양반|기와|명절|설날|추석|전통",
  hanokroom: "온돌|서당|한복|다도|전통차|선비",
  palace: "경복궁|궁궐|=궁|세종대왕|조선|고려|왕조|~역사",
  temple: "사찰|스님|부처|명상|템플스테이|=절에|=절에서|연등",
  village: "중세|상인들",
  tavern: "주막|여관|모험가|용사가",
  dungeon: "던전|감옥|해골|보물|괴물|유령|귀신|괴담|무서운|공포",
  wizard: "마법|주문을 외|물약|연금술|해리포터",
  magicwood: "요정|신비한|신비로운",
  skyisles: "천국|꿈속|꿈에서",
  spaceship: "우주선|외계인|로봇|인공지능|미래|=ai|=ai가|챗gpt|robot|~future",
  moonbase: "우주|달 탐사|로켓|행성|화성에|지구|별자리|천문|은하|블랙홀|space",
};
const END = "(?=(?:은|는|이|가|을|를|에|에서|에는|에도|의|도|로|으로|과|와|만|까지|부터|이나|나|처럼|보다|마다|입니다|이에요|예요|이야|이다|이란|이라는)?(?:[^가-힣a-z0-9]|$))", LATIN = /^[a-zé ]+$/;
const LIST = Object.entries(WORDS).map(([id, l]) => [id, l.split("|").map(w => { const weak = w[0] === "~"; if (weak) w = w.slice(1); const alone = w[0] === "="; if (alone) w = w.slice(1); const q = w.replace(/[.*+?^${}()]/g, "\\$&"); return { r: new RegExp(alone ? `(?<![가-힣a-z0-9])${q}${END}` : LATIN.test(w) ? `\\b${q}s?\\b` : q), n: (weak ? 0.8 : 3) + w.length * 0.35 }; })]);
/** The places that go with a text, the best first: [[id, points], …] */
export function where(text) { const t = text.toLowerCase(), out = []; for (const [id, l] of LIST) { let n = 0, at = 1e9; for (const w of l) { const m = w.r.exec(t); if (m) { n += w.n; at = Math.min(at, m.index); } } if (n) out.push([id, n - at * 0.004]); } return out.sort((a, b) => b[1] - a[1]); }

const FIRST = (t, l) => { for (const [v, r] of l) if (r.test(t)) return v; return null; };
/** What a text says about the time of day, the season and the weather. null: nothing. */
export function when(text) {
  const t = text.toLowerCase(), weather = FIRST(t, [[1, /(?<![가-힣])비가 (?:오|옵|올|왔|내|온|와|쏟|그)|(?<![가-힣])비 (?:오|옵|올|왔|내리|온)|빗소리|빗길|빗방울|장마|소나기|폭우|우산|태풍|\brain/], [2, /(?<![가-힣])눈이 (?:오|옵|올|왔|내|온|와|쌓)|(?<![가-힣])눈 (?:오|옵|왔|내리|온|덮)|첫눈|함박눈|폭설|눈사람|눈길|눈밭|눈썰매|\bsnow/], [3, /안개|미세먼지|황사|\bfog/], [0, /맑은 날|화창|햇살|햇볕|\bsunny/]]);
  const hour = FIRST(t, [[2, /한밤|밤늦|(?<![가-힣])밤(?:하늘|거리|바다|길|비|공기|산책|바람|골목|눈)|야경|야간|심야|새벽|자정|야근|달빛|별이 (?:빛|쏟|보)|(?<![가-힣])밤(?:에|이|은|을|의|마다|까지|부터|새|새도록)?(?![가-힣])|\bnight/], [1, /저녁|노을|해질|해 질|해가 질|석양|황혼|퇴근|\bevening|\bsunset/], [0, /아침|점심|한낮|대낮|정오|출근|오전|오후|\bmorning|\bnoon/]]);
  const season = weather === 2 ? 3 : FIRST(t, [[3, /겨울|크리스마스|성탄|연말|한파|스키|영하|\bwinter|\bchristmas/], [0, /벚꽃|새 학기|입학|봄날|봄꽃|봄바람|(?<![가-힣])봄(?:에|이|은|의)?(?![가-힣])|\bspring/], [2, /가을|단풍|낙엽|추석|\bautumn/], [1, /여름|휴가|폭염|무더위|열대야|해수욕|\bsummer/]]); return { hour, season, weather };
}

/** Cuts a text into scenes. A new line always begins a new one; short sentences go together with their neighbour. */
export function scenes(text, most = 60) {
  const out = []; for (const l of text.replace(/\r\n?/g, "\n").split("\n")) {
    const s = sentences(l, 80).map(x => x.text), on = []; for (const x of s) { const z = on[on.length - 1]; if (z && (z.length < 14 || x.length < 12) && z.length + x.length < 46) on[on.length - 1] = z + " " + x; else on.push(x); } out.push(...on);
  } return tight(out, most, s => s.length, (a, b) => a + " " + b);
}
/** Nothing that was written gets lost: when there are too many scenes, the shortest neighbours become one. */
export function tight(l, most, long, both) {
  while (l.length > most) { let k = 0; for (let i = 1; i + 1 < l.length; i++) if (long(l[i]) + long(l[i + 1]) < long(l[k]) + long(l[k + 1])) k = i; l.splice(k, 2, both(l[k], l[k + 1])); } return l;
}

// When nothing in the text tells a place: pictures that go with nearly everything.
const PLAIN = ["park", "crossing", "cafe", "hangang", "street", "living", "library", "apartments"], NIGHT = ["neon", "hangang", "crossing", "street"];
/** One drawn background for every scene. `eyes(id)` tells how many views a place has. */
export function plan(list, eyes, was = []) {
  const all = where(list.join(" ").slice(0, 3000)), found = list.map(where), seen = {}, out = []; let hour = null, season = null, weather = null, last = null, stay = 0, plain = 0;
  list.forEach((t, i) => {
    const w = when(t); if (w.hour != null) hour = w.hour; if (w.season != null) { season = w.season; if (w.season !== 3 && weather === 2) weather = null; } if (w.weather != null) weather = w.weather || null; let id = found[i][0]?.[0], sure = !!id;
    // Nobody named a place here: the story stays where it was, or where it is going to be.
    if (!id) { if (last && stay < 2) { id = last; stay++; } else { const next = found.slice(i + 1).find(x => x.length)?.[0][0], best = all.find(x => x[0] !== last)?.[0]; id = (next !== last && next) || best || (hour === 2 ? NIGHT : PLAIN)[plain++ % (hour === 2 ? NIGHT : PLAIN).length]; stay = 0; } } else stay = 0;
    const n = Math.max(1, eyes(id)), eye = seen[id] ?? (was[i]?.id === id ? was[i].eye : 0); seen[id] = (eye + 1) % n; last = id; out.push({ id, eye: eye % n, hour, season, weather, style: 0, sure });
  }); return out;
}

// ---- photos and moving backgrounds instead of drawn places
/** Words that only tell the time say little about what a photo should show. What a photo is named after counts most. */
const WHENS = new Set("아침 점심 저녁 새벽 밤 봄 여름 가을 겨울 오늘 하루".split(" "));
/** One photo for every scene, and a second one for a scene that takes long. photos: [{id, name, group, words, fits}] */
export function planPhotos(list, photos) {
  const all = where(list.join(" ").slice(0, 3000)).slice(0, 4), used = new Map(), P = photos.map(x => ({ x, fits: new Set((x.fits || "").split(" ").filter(Boolean)), words: (x.words || "").split(" ").filter(w => w.length > 1).map(q => [q, WHENS.has(q) ? 1 : 2.2 + q.length * 0.4 + (x.name.includes(q) ? 2.4 : 0)]) })); let last = null;
  const best = (t, hits, w, skip) => {
    let top = null, n = -1e9, turn = 0; for (let i = 0; i < t.length; i++) turn = (turn * 31 + t.charCodeAt(i)) % 9973; // among equals another text takes another photo
    for (const [k, { x, fits, words }] of P.entries()) {
      if (skip?.has(x.id)) continue; let s = 0; hits.forEach(([id, v], i) => { if (fits.has(id)) s = Math.max(s, Math.min(v, 3.2) * (i ? 0.7 : 1)); }); for (const [q, n] of words) if (t.includes(q)) s += n; const sure = s > 1; if (!sure) { all.forEach(([id, v], i) => { if (fits.has(id)) s = Math.max(s, 0.9 - i * 0.15); }); if (last && x.group === last.group) s += 0.12; if (fits.has("any")) s += 0.55; }
      if (w.hour === 2 && fits.has("night")) s += 0.9; if (w.hour === 1 && fits.has("evening")) s += 0.9; if (w.weather === 1 && fits.has("rain")) s += 2.2; if (w.season === 3 && fits.has("winter")) s += 1.2; if (w.season === 2 && fits.has("autumn")) s += 1.2; if (w.season !== 3 && w.weather !== 2 && fits.has("winter")) s -= 1.5; if (w.hour === 0 && fits.has("night")) s -= 1.2;
      s -= (used.get(x.id) || 0) * 4 + ((k * 7919 + turn) % 997) * 0.001; if (s > n) { n = s; top = { x, sure }; }
    } return top;
  };
  return list.map(t => { const hits = where(t), w = when(t), a = best(t.toLowerCase(), hits, w); if (!a) return { id: null, more: null, sure: false }; used.set(a.x.id, (used.get(a.x.id) || 0) + 1); const b = best(t.toLowerCase(), hits, w, new Set(used.keys())), more = b && b.sure && b.x.group === a.x.group ? b.x.id : null; last = a.x; return { id: a.x.id, more, sure: a.sure }; });
}
/** Which moving background goes with which place, and which with a mood when no place is named. */
const MOVES = { stars: "moonbase camp cave", clouds: "park hill skyisles plane airport roof rooftop playground kids", sea: "beach island lighthouse harbour hangang bridge", water: "undersea pool lake waterfall bathroom", field: "country meadow field", firefly: "forest magicwood bamboo wizard mountain", petals: "cherry", embers: "dungeon volcano ruins", code: "pcroom interrogation", circuit: "science", plexus: "office meeting spaceship", globe: "station subway platform", news: "newsroom court", chart: "boss apartments", plan: "construction parking", wood: "cafe restaurant tavern hanokroom", gingham: "kitchen market cafeteria", board: "classroom corridor schoolgate", note: "library lecture", curtain: "stage cinema hall", sound: "music karaoke", moon: "hanok palace temple bedroom castle village", brick: "bar alley", bulbs: "pojang fair busstop", bokeh: "crossing street bus", shade: "living studio", waves: "desert", stripes: "store", focus: "gym fitness", hearts: "cathedral", crumple: "ward hospital infirmary" };
/** The same place again and again: something that is like it takes turns. */
const TURN = { moon: ["stars", "silk"], clouds: ["sunray", "field"], sea: ["clouds", "water"], water: ["sea"], wood: ["bokeh", "sunray"], gingham: ["wood", "dots"], plexus: ["facets", "globe"], chart: ["plexus", "flow"], plan: ["facets", "honey"], news: ["globe", "plexus"], board: ["note", "shade"], note: ["shade", "board"], shade: ["sunray", "silk"], bokeh: ["beams", "bulbs"], field: ["clouds", "sunray"], firefly: ["sunray", "stars"], code: ["circuit", "grid"], circuit: ["honey", "plexus"], sound: ["beams", "neon"], curtain: ["beams", "bulbs"], brick: ["bulbs", "neon"], focus: ["sunburst", "halftone"], crumple: ["shade", "waves"], petals: ["clouds", "sunray"], stars: ["moon", "aurora"] };
const MOVE = Object.fromEntries(Object.entries(MOVES).flatMap(([id, l]) => l.split(" ").map(p => [p, id]))), MOOD = { clear: ["flow", "facets", "plexus", "waves"], fun: ["sunburst", "shapes", "halftone", "stripes", "dots"], news: ["news", "globe", "chart", "plexus"], calm: ["sunray", "silk", "bokeh", "shade", "clouds"], comic: ["focus", "halftone", "dots", "zigzag"], big: ["smoke", "neon", "beams", "warp"] };
/** One moving background for every scene: [{id, set}]. A background stays while the text stays at a place. */
export function planLive(list, mood, sets) {
  const out = []; let k = 0, last = null; const count = {}, turn = {};
  list.forEach(t => { const w = when(t), hit = where(t).map(x => MOVE[x[0]]).find(Boolean); let id = w.weather === 1 ? "rain" : w.weather === 2 ? "snow" : hit, sure = !!id; if (!id && w.season === 2 && last !== "leaves") id = "leaves"; if (!id) { const l = MOOD[mood] || MOOD.clear; id = l[k++ % l.length]; if (id === last) id = l[k++ % l.length]; } if (hit === id && TURN[id]) { const l = [id, ...TURN[id]], n = (turn[id] = (turn[id] ?? -1) + 1); id = l[n % l.length]; } const n = sets(id), set = ((count[id] = (count[id] ?? -1) + 1)) % n; last = id; out.push({ id, set, sure }); }); return out;
}

// ---- a song that goes with the text
/** What a group of songs is about. What a song is called and how it sounds counts as well. */
const TUNES = {
  event: /생일|축하|결혼|웨딩|돌잔치|환갑|칠순|개업|오픈 (?:행사|이벤트)|설날|추석|명절|새해|크리스마스|성탄|연말|시상식|운동회|졸업|입학/g, cafe: /카페|커피|라떼|디저트|베이커리|빵집|브런치|와인|재즈|식당|맛집|레스토랑/g, news: /뉴스|소식|속보|경제|금리|부동산|전세|월세|대출|주식|환율|물가|정책|과학|상식|법률|법원|법안|제도|세금|통계|안전/g,
  trip: /여행|바다|제주|(?<!전)기차|비행기|캠핑|등산|벚꽃|단풍|휴가|해변|산책로|드라이브/g, rest: /명상|요가|호흡|스트레칭|수면|불면|잠이|잠을|숙면|마음을 비/g, calm: /편지|책을|독서|위로|조용|차분|가을비|창밖/g, lofi: /공부|코딩|새벽|야근|과제|집중/g, up: /운동|헬스|달리기|러닝|다이어트|축구|야구|농구|파티|신나|댄스|도전/g,
  work: /회사|제품|서비스|면접|발표|현장|공사|시공|콘크리트|건축|공장|사무실|업무|고객|스타트업|직장/g, touch: /엄마|아빠|어머니|아버지|부모님|할머니|할아버지|추억|그리움|그리운|고마워|고맙|사랑해|이별|눈물/g, grand: /역사|전설|우주|영웅|우승|올림픽|월드컵|탐험|정복|신화/g, fun: /웃긴|웃음|실수|몰래|황당|엉뚱|장난|개그|꿀잼/g, dark: /범죄|사건|미스터리|귀신|공포|괴담|실종|범인|수상한|무서운 이야기/g,
  old: /조선(?!소)|한복|국악|전통|궁궐|옛날|임금|왕이|고려 ?시대|신라(?!면)|한옥/g, kids: /아기|아이들|어린이|유아|동화|공룡|유치원|숫자 놀이|그림책/g, bright: /산책|주말|일상|강아지|고양이|쇼핑|봄날|봄꽃|봄바람|소풍|청소|요리|집밥|브이로그/g,
};
const FITS = { clear: ["bright", "work", "news"], fun: ["fun", "bright", "up"], news: ["news", "work"], calm: ["calm", "rest", "cafe"], comic: ["fun", "up"], big: ["grand", "up"] };
/** Songs for one occasion: only when the text tells of it. */
const ONLY = { m122: /생일|돌잔치/, m123: /결혼|웨딩/, m124: /설날|추석|명절|새해|한복/, m125: /크리스마스|성탄|연말/, m126: /새해|카운트/, m127: /시상식|수상자|상을 받|트로피/, m128: /운동회|체육대회/, m129: /개업|오픈/, m133: /부동산|전세|월세|아파트|집값|대출/, m132: /경제|금리|주식|환율|물가|대출/, m134: /과학|상식|우주|실험/, m135: /속보/, m136: /안전|현장|산재/, m109: /벚꽃|봄날|봄꽃|봄바람/, m110: /제주/, m111: /유럽|골목/, m113: /사막|별빛|별자리|밤하늘/, m114: /단풍|가을|(?<!전)기차/, m50: /첫눈|겨울|크리스마스/, m49: /한옥|전통/, m85: /공장|기계/, m84: /건축|설계|건물/, m29: /현장|공사|콘크리트|일하는/, m86: /약속|신뢰/, m37: /졸업/, m92: /엄마|어머니|부엌|집밥/, m93: /아기|걸음/, m148: /강아지/, m146: /공룡/, m147: /자장|잠든 아기/, m89: /우승/, m116: /(?<![가-힣])비가? (?:오|옵|온|올|왔|와|내)|빗소리|빗방울|장마|우산/, m119: /와인/, m118: /빵/ };
/** Words in the names of songs that say nothing about a text. */
const DULL = /^(?:오늘의|이야기|시작|하루|작은|좋은|우리|우리의|함께|마지막|끝까지|느린|오래된|만드는|보기|위로|다시|빛의|깊은|하는|제일|시간)$/;
/** The song for a text: what it is about first, then the mood. Another text of the same kind gets another song. */
export function planSong(text, mood, songs) {
  const t = text.toLowerCase(), about = {}, l = FITS[mood] || FITS.clear; for (const g in TUNES) about[g] = Math.min(3, (t.match(TUNES[g]) || []).length) * 2 + (l.includes(g) ? 1.6 - l.indexOf(g) * 0.4 : 0); let turn = 0, top = null, n = -1; for (let i = 0; i < t.length; i++) turn = (turn * 31 + t.charCodeAt(i)) % 9973;
  songs.forEach((s, i) => { let v = about[s.group] || 0; if (ONLY[s.id]) v += ONLY[s.id].test(t) ? 2.4 : -2.4; for (const w of s.name.split(/[\s,]+/)) if (w.length > 1 && !DULL.test(w) && t.includes(w)) v += 0.9; v += ((i * 7919 + turn) % 997) * 0.0007; if (v > n) { n = v; top = s; } }); return top?.id || null;
}

/** Texts to begin with. */
export const SAMPLES = [
  ["동네 카페", "비 오는 날 가기 좋은 카페", "비 오는 날이면 꼭 생각나는 카페가 있어요.\n골목 끝, 간판도 작은 집입니다.\n문을 열면 갓 볶은 원두 냄새가 먼저 반겨요.\n창가에 앉아 빗소리를 들으며 따뜻한 라떼를 마시면 한 주의 피로가 풀립니다.\n오늘 퇴근길에 한번 들러 보세요."],
  ["꿀팁 세 가지", "잠이 잘 오는 습관 3가지", "잠이 안 와서 새벽까지 뒤척이시나요?\n첫째, 자기 한 시간 전에는 침대에서 휴대폰을 보지 마세요.\n둘째, 커피는 점심까지만 마시는 게 좋아요.\n셋째, 아침에 일어나는 시간을 똑같이 맞춰 보세요.\n오늘 밤부터 하나씩 해 보세요. 몸이 먼저 알아봅니다."],
  ["현장 이야기", "겨울 콘크리트, 이것만은", "겨울 현장에서 콘크리트를 칠 때 가장 무서운 건 추위입니다.\n굳기 전에 얼어 버리면 강도가 제대로 나오지 않습니다.\n그래서 타설 전에 거푸집의 눈과 얼음부터 치웁니다.\n친 다음에는 천막을 덮고 안을 따뜻하게 지킵니다.\n기온은 사무실에서도 기록으로 남겨 두세요."],
  ["여행 하루", "혼자 떠난 바다 여행", "새벽 기차를 타고 혼자 바다를 보러 갔습니다.\n역에서 내리자마자 짠 바람이 불어왔어요.\n점심은 시장 골목에서 먹은 칼국수 한 그릇.\n해가 질 때쯤 등대까지 천천히 걸었습니다.\n아무것도 하지 않은 하루가 제일 오래 남네요."],
];
