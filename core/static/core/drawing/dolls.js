/* ABCHICKEND DRAWING 웹판 - 자세 인형과 3D 사물의 이름표. 순서는 dolls.bin 안의 번호와 같다(만든 파일이라 손으로 고치지 않는다). */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {};
  // [이름, 한국어, 영어]. 사물은 뒤에 [어느 칸, 본래 색, 앉을 수 있는지]가 더 있다.
  AB.dollNames = {
  kinds: [
    ["man","남자","Man"], ["woman","여자","Woman"], ["child","어린이","Child"], ["small","큰 머리","Big head"]
  ],
  hands: [
    ["loose","편하게","Relaxed"], ["open","펼친 손","Open hand"], ["fist","주먹","Fist"], ["point","가리키기","Pointing"]
  ],
  poses: [
    ["stand","서 있기","Standing"], ["relaxed","편한 자세","At ease"], ["hips","허리에 손","Hands on hips"], ["walk","걷기","Walking"], ["run","달리기","Running"], ["jump","뛰어오르기","Jumping"],
    ["sit","앉기","Sitting"], ["floor","바닥에 앉기","On the floor"], ["kneel","무릎 꿇기","Kneeling"], ["squat","쪼그려 앉기","Squatting"], ["think","생각하기","Thinking"], ["cross","팔짱","Arms crossed"],
    ["cheer","환호하기","Cheering"], ["wave","손 흔들기","Waving"], ["point","가리키기","Pointing"], ["phone","휴대폰 보기","On the phone"], ["punch","주먹 지르기","Punch"], ["kick","발차기","Kick"],
    ["guarded","싸울 준비","On guard"], ["sword","칼 들기","With a sword"], ["sneak","살금살금","Sneaking"], ["fall","떨어지기","Falling"], ["lie","눕기","Lying"], ["side","옆으로 눕기","On the side"],
    ["fly","날기","Flying"], ["hug","두 팔 벌리기","Open arms"], ["bow","인사하기","Bowing"], ["dance","춤추기","Dancing"]
  ],
  duos: [
    ["talk","이야기하기","Talking"], ["hug","껴안기","Hugging"], ["hands","손잡고 걷기","Hand in hand"], ["dance","함께 춤추기","Dancing together"], ["fight","싸우기","Fighting"],
    ["swords","칼싸움","Sword fight"]
  ],
  bones: [0,1,2,4,5,7,8,10,11,13,14],
  shelves: [
    ["hand","손에 드는 것","For the hand"], ["home","집","Home"], ["school","학교와 일터","School and work"], ["street","길거리","Street"], ["outside","야외","Outdoors"], ["sport","운동","Sport"],
    ["music","음악","Music"], ["wonder","판타지","Fantasy"]
  ],
  things: [
    ["sword","검","Sword",0,8014382,0], ["katana","일본도","Katana",0,3812926,0], ["shield","방패","Shield",0,4088744,0], ["bow","활","Bow for arrows",0,null,0], ["staff","마법 지팡이","Magic staff",0,10251478,0],
    ["umbrella","우산","Umbrella",0,14043196,0], ["phone","휴대폰","Phone",0,3356477,0], ["book","책","Book",0,4095902,0], ["cup","컵","Cup",0,16052714,0], ["bag","손가방","Handbag",0,12088894,0],
    ["balloon","풍선","Balloon",0,15029067,0], ["flowers","꽃다발","Bunch of flowers",0,15765414,0], ["mike","마이크","Microphone",0,null,0], ["bat","야구 방망이","Baseball bat",0,14265975,0],
    ["racket","테니스 라켓","Tennis racket",0,4088744,0], ["torch","횃불","Burning torch",0,null,0], ["chair","의자","Chair",1,13803626,1], ["stool","둥근 의자","Stool",1,13803626,1],
    ["armchair","안락의자","Armchair",1,8231558,1], ["sofa","소파","Sofa",1,9414328,1], ["table","탁자","Table",1,13803626,0], ["round","둥근 탁자","Round table",1,13803626,0],
    ["bed","침대","Bed",1,10336726,1], ["lamp","스탠드 조명","Floor lamp",1,15786692,0], ["shelf","책장","Bookcase",1,null,0], ["plant","화분","House plant",1,14998731,0],
    ["door","문","Door",1,12158032,0], ["fridge","냉장고","Fridge",1,15330542,0], ["washer","세탁기","Washing machine",1,null,0], ["toilet","변기","Toilet",1,null,1],
    ["tub","욕조","Bathtub",1,16514040,0], ["telly","텔레비전","Television",1,null,0], ["bear","곰 인형","Teddy bear",1,12159582,0], ["desk","학교 책상","School desk",2,14265975,0],
    ["office","사무용 의자","Office chair",2,4878245,1], ["laptop","노트북","Laptop",2,null,0], ["board","칠판","Blackboard",2,null,0], ["piano","그랜드 피아노","Grand piano",2,null,1],
    ["skeleton","뼈 모형","Skeleton",2,null,0], ["microscope","현미경","Microscope",2,null,0], ["easel","이젤","Easel",2,null,0], ["bike","자전거","Bicycle",3,4165260,1],
    ["scooter","스쿠터","Motor scooter",3,6006688,1], ["car","자동차","Car",3,13649982,0], ["van","승합차","Van",3,15263455,0], ["taxi","택시","Taxi",3,15906354,0], ["bus","버스","Bus",3,3964100,0],
    ["bench","공원 벤치","Park bench",3,11565899,1], ["light","가로등","Street lamp",3,null,0], ["vending","자판기","Vending machine",3,14041135,0], ["bin","쓰레기통","Rubbish bin",3,6261362,0],
    ["cart","음식 수레","Food cart",3,14041135,0], ["suitcase","여행 가방","Suitcase",3,14916155,0], ["wheelchair","휠체어","Wheelchair",3,4091806,1], ["sickbed","병원 침대","Hospital bed",3,10275032,0],
    ["digger","굴착기","Digger",3,15905582,0], ["stairs","계단","Stairs",3,13617853,0], ["box","종이 상자","Cardboard box",3,13081187,1], ["tree","나무","Tree",4,null,0],
    ["cherry","벚나무","Cherry tree",4,null,0], ["pine","전나무","Fir tree",4,null,0], ["palm","야자수","Palm tree",4,null,0], ["bush","덤불","Bush",4,null,0], ["stone","바위","Rock",4,11710630,1],
    ["tent","텐트","Tent",4,14715452,0], ["fire","모닥불","Campfire",4,null,0], ["boat","나룻배","Rowing boat",4,5215160,0], ["parasol","파라솔","Beach umbrella",4,15033165,0],
    ["lounger","선베드","Sun lounger",4,6271172,0], ["fence","울타리","Fence",4,12158810,0], ["cat","고양이","Cat",4,14916181,0], ["ball","농구공","Basketball",5,14715452,0],
    ["football","축구공","Football",5,null,0], ["hoop","농구 골대","Basketball hoop",5,null,0], ["goal","축구 골대","Football goal",5,null,0], ["weights","벤치 프레스","Bench press",5,4095952,0],
    ["treadmill","러닝머신","Treadmill",5,4095952,0], ["ring","권투 링","Boxing ring",5,13189178,0], ["guitar","기타","Guitar",6,13205823,0], ["drums","드럼","Drum kit",6,12729147,1],
    ["stand","스탠드 마이크","Microphone stand",6,null,0], ["violin","바이올린","Violin",6,null,0], ["throne","왕좌","Throne",7,10366778,1], ["chest","보물 상자","Treasure chest",7,null,0],
    ["barrel","나무통","Barrel",7,null,1], ["brazier","화로","Bowl of fire",7,null,0], ["banner","깃발","Flag on a pole",7,10366778,0], ["fountain","분수","Fountain",7,null,0],
    ["crystals","수정","Crystals",7,8373482,0], ["dragon","용","Dragon",7,null,0], ["horse","회전목마","Carousel horse",7,16183266,1], ["rover","월면차","Moon car",7,null,0],
    ["robot","로봇","Robot",7,9224406,0]
  ]
  };
})();
