// 나랏일에 쓰는 표 (서버와 화면이 같이 쓴다): 자원 · 세계의 요충지 · 작전 카드 · 정책 · 문명 단계

/** 자원. era: 이 시대부터 쓸모를 안다 (그 전에는 지도에 '아직 쓸 줄 모르는 땅'으로 보인다) */
export const RES = {
  grain: { n: '곡식', color: '#f2b632', eff: '마을에 먹을거리가 날마다 쌓여요', era: 0 },
  wood: { n: '나무', color: '#4f9d69', eff: '집과 건물이 빨리 올라가요', era: 0 },
  salt: { n: '소금', color: '#cfe3ee', eff: '음식이 오래가고 사람들이 덜 아파요', era: 0 },
  horse: { n: '말', color: '#b9773f', eff: '군대가 훨씬 빨리 다녀요', era: 0 },
  iron: { n: '철', color: '#8f9bb0', eff: '나라의 힘이 세져요', era: 0 },
  gold: { n: '금', color: '#ffcf33', eff: '나라 곳간에 돈이 날마다 들어와요', era: 0 },
  spice: { n: '향료', color: '#e2703a', eff: '사람들이 즐거워하고 문화가 꽃펴요', era: 0 },
  coal: { n: '석탄', color: '#565a66', eff: '기술이 빨리 쌓여요', era: 4 },
  oil: { n: '석유', color: '#3f3a57', eff: '기술과 힘이 함께 올라요', era: 5 },
};

/** 나라의 본거지 자원 (빼앗기지 않는다). 없는 땅은 homeKind 로 정한다 */
export const HOME = {
  KR: 'iron', KP: 'iron', JP: 'gold', CN: 'spice', MN: 'horse', RU: 'wood', VN: 'grain', IN: 'spice', IR: 'salt', TR: 'grain', EG: 'grain', NG: 'iron', ZA: 'gold', IT: 'salt', GB: 'wood',
  US: 'grain', MX: 'spice', PE: 'gold', BR: 'wood', AU: 'iron', GE: 'iron', GA: 'wood',
};
export const homeKind = code => HOME[code] || ['grain', 'wood', 'salt', 'horse', 'iron', 'gold', 'spice'][[...code].reduce((s, c) => s * 7 + c.charCodeAt(0), 3) % 7];

/** 온 세계의 요충지 — 진짜 지구에서 그 자원으로 이름난 곳 [id, 이름, 자원, 위도, 경도] */
export const SITES = [
  ['manju', '만주 벌판', 'grain', 45.0, 125.5], ['yodong', '요동 철광', 'iron', 41.1, 123.0], ['sandong', '산둥 소금밭', 'salt', 37.1, 118.6], ['gobi', '고비 말목장', 'horse', 43.6, 107.2],
  ['kyushu', '규슈 탄광', 'coal', 33.5, 130.8], ['baikal', '바이칼 숲', 'wood', 53.5, 109.0], ['lena', '레나 강 금광', 'gold', 58.2, 114.3], ['sichuan', '쓰촨 비단골', 'spice', 30.6, 104.1],
  ['mekong', '메콩 삼각주', 'grain', 10.3, 105.8], ['java', '자바 향료밭', 'spice', -7.3, 110.0], ['borneo', '보르네오 유전', 'oil', 4.2, 114.1], ['hokkaido', '홋카이도 숲', 'wood', 43.4, 142.8],
  ['punjab', '펀자브 밀밭', 'grain', 31.0, 73.5], ['bengal', '벵골 논', 'grain', 24.4, 89.2], ['deccan', '데칸 금광', 'gold', 13.0, 78.3], ['khewra', '케우라 소금산', 'salt', 32.6, 73.0],
  ['samarkand', '사마르칸트 비단길', 'spice', 39.6, 66.9], ['ferghana', '페르가나 말목장', 'horse', 40.5, 71.5], ['basra', '페르시아만 유전', 'oil', 30.6, 47.7], ['baku', '바쿠 유전', 'oil', 40.4, 49.4],
  ['tuz', '투즈 소금 호수', 'salt', 38.7, 33.5], ['mesop', '메소포타미아 곡창', 'grain', 33.0, 44.5], ['cedar', '레바논 삼나무 숲', 'wood', 34.2, 36.0], ['hejaz', '아라비아 말목장', 'horse', 26.5, 41.0],
  ['nubia', '누비아 금광', 'gold', 20.8, 33.4], ['kaffa', '카파 커피 숲', 'spice', 7.5, 36.5], ['taoudeni', '사하라 소금길', 'salt', 22.7, -4.0], ['congo', '콩고 숲', 'wood', 0.5, 22.0],
  ['victoria', '빅토리아 호숫가 밭', 'grain', -2.6, 32.0], ['katanga', '카탕가 철광', 'iron', -10.7, 26.5], ['ashanti', '아샨티 금광', 'gold', 6.4, -1.9], ['etosha', '에토샤 소금벌', 'salt', -19.2, 16.0],
  ['danube', '다뉴브 밀밭', 'grain', 44.6, 27.0], ['lorraine', '로렌 철광', 'iron', 49.2, 6.0], ['ruhr', '루르 탄광', 'coal', 51.5, 7.3], ['hallstatt', '할슈타트 소금굴', 'salt', 47.5, 13.6],
  ['scandi', '스칸디나비아 숲', 'wood', 62.0, 14.5], ['andalus', '안달루시아 말목장', 'horse', 37.0, -5.6], ['ural', '우랄 철광', 'iron', 57.8, 59.6], ['provence', '프로방스 향초밭', 'spice', 43.9, 5.4],
  ['greatlakes', '오대호 철광', 'iron', 47.4, -92.6], ['plains', '대평원 말목장', 'horse', 43.5, -102.5], ['texas', '텍사스 유전', 'oil', 31.9, -101.9], ['california', '캘리포니아 금광', 'gold', 38.8, -120.6],
  ['appalachia', '애팔래치아 탄광', 'coal', 37.9, -81.4], ['cuba', '쿠바 사탕수수밭', 'spice', 22.2, -79.5], ['orinoco', '오리노코 유전', 'oil', 8.7, -64.0], ['laurentia', '북쪽 큰 숲', 'wood', 49.5, -84.5],
  ['potosi', '포토시 은산', 'gold', -19.6, -65.7], ['atacama', '아타카마 소금벌', 'salt', -23.5, -68.2], ['pampas', '팜파스 말목장', 'horse', -35.0, -62.5], ['minas', '미나스 철광', 'iron', -19.8, -43.6],
  ['pilbara', '필바라 철광', 'iron', -22.6, 118.2], ['kalgoorlie', '칼굴리 금광', 'gold', -30.7, 121.4], ['murray', '머리 강 밀밭', 'grain', -34.8, 142.5], ['papua', '파푸아 향료 숲', 'spice', -6.1, 145.2],
].map(([id, n, k, lat, lon]) => ({ id, n, k, lat, lon }));

/** 작전 카드: 돌격은 방패를, 방패는 활을, 활은 돌격을 이긴다 */
export const CARDS = {
  charge: { n: '돌격', beats: 'shield', color: '#ff6b5b', d: '방패 줄을 뚫는다' },
  bow: { n: '활', beats: 'charge', color: '#3ddc97', d: '달려오는 적을 막는다' },
  shield: { n: '방패', beats: 'bow', color: '#4cc9f0', d: '화살을 막아 낸다' },
};
export const CARD_KEYS = Object.keys(CARDS);
/** 1 이김 · 0 비김 · -1 짐 */
export const versus = (a, b) => (a === b ? 0 : CARDS[a]?.beats === b ? 1 : -1);

/** 오늘의 정책 (현실 하루 한 번, 석 장 가운데 하나). good/bad: 화면에 보일 좋은 점·아쉬운 점 */
export const POLICY = {
  farm: { n: '논밭 넓히기', icon: '🌾', good: '먹을거리가 넉넉해진다', bad: '기술이 조금 더디다' },
  school: { n: '배움터 열기', icon: '📚', good: '기술이 빨리 쌓인다', bad: '곳간 돈이 든다' },
  lowtax: { n: '세금 깎기', icon: '🙂', good: '모두의 기분이 좋아진다', bad: '곳간에 덜 들어온다' },
  hightax: { n: '세금 더 걷기', icon: '💰', good: '곳간이 빨리 찬다', bad: '사람들이 투덜댄다' },
  drill: { n: '군사 훈련', icon: '⚔️', good: '싸움에서 힘이 세진다', bad: '사람들이 고단하다' },
  wall: { n: '성벽 쌓기', icon: '🏯', good: '요충지를 잘 지킨다', bad: '곳간 돈이 든다' },
  road: { n: '큰길 닦기', icon: '🗺️', good: '군대가 빨리 다닌다', bad: '곳간 돈이 든다' },
  feast: { n: '온 나라 잔치', icon: '🎉', good: '기분과 문화가 오른다', bad: '먹을거리가 든다' },
  market: { n: '큰 장 열기', icon: '🛍️', good: '돈이 돌고 이웃과 가까워진다', bad: '싸울 힘이 조금 준다' },
  doctor: { n: '의원 보내기', icon: '🩺', good: '아픈 사람이 줄어든다', bad: '곳간 돈이 든다' },
  invent: { n: '발명 대회', icon: '💡', good: '무언가를 새로 알아낼 수 있다', bad: '곳간 돈이 든다' },
  envoy: { n: '이웃에 사절 보내기', icon: '🕊️', good: '모든 이웃과 가까워진다', bad: '싸울 힘이 조금 준다' },
};

/** 문명 지수의 일곱 갈래 */
export const AXES = [['tech', '기술'], ['people', '사람'], ['wealth', '살림'], ['culture', '문화'], ['power', '힘'], ['land', '자원'], ['joy', '행복']];
export const AXIS_W = { tech: 0.26, people: 0.14, wealth: 0.15, culture: 0.13, power: 0.1, land: 0.12, joy: 0.1 };
/** 문명 단계: 지수 50점마다 하나 */
export const LEVELS = ['모닥불', '움집', '돌도끼', '씨앗', '토기', '마을', '청동', '성읍', '무쇠', '왕국', '성곽', '나침반', '증기', '전등', '도시', '전파', '반도체', '위성', '궤도', '별'];
export const levelOf = v => Math.max(0, Math.min(LEVELS.length - 1, Math.floor(v / 50)));
