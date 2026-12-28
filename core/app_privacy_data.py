"""What each iOS app does with the user's data, for /privacy/<slug>/ (core/utility_app_privacy.html).

Each fact is (what EN, what happens EN, what KO, what happens KO). Change it together with the app.
"""

APP_PRIVACY_POLICIES = {
    "converter": {
        "brand": "ABCHICKEND CONVERTER PRO",
        "effective_en": "December 23, 2026",
        "effective_ko": "2026년 12월 23일",
        "facts": [
            (
                "Photos, videos, sound and documents you choose",
                "Converted on your device. The app only sees the files you pick. Results stay in the app until you delete them.",
                "고른 사진, 영상, 소리, 문서",
                "기기 안에서 변환합니다. 앱은 이용자가 고른 파일만 볼 수 있고, 결과는 지울 때까지 앱 안에 남습니다.",
            ),
            (
                "Photos library",
                "Only used to add a result when you tap Save to Photos.",
                "사진 보관함",
                "이용자가 사진에 저장을 누를 때 결과를 넣는 데만 씁니다.",
            ),
        ],
    },
    "teleprompter": {
        "brand": "ABCHICKEND TELEPROMPTER PRO",
        "effective_en": "December 23, 2026",
        "effective_ko": "2026년 12월 23일",
        "facts": [
            (
                "Scripts and recordings",
                "Stored on your device.",
                "대본과 녹화 영상",
                "기기 안에 저장합니다.",
            ),
            (
                "Camera and microphone",
                "Used only on the recording screen and while the script follows your voice.",
                "카메라와 마이크",
                "녹화 화면과, 목소리를 따라 글이 움직이는 동안에만 씁니다.",
            ),
            (
                "Your voice",
                "When the script follows your voice, speech is recognised on your device and is not sent anywhere.",
                "목소리",
                "목소리를 따라 글이 움직일 때도 말소리는 기기 안에서 인식하며 밖으로 보내지 않습니다.",
            ),
            (
                "Photos library",
                "Only used to add a recording when you save it to Photos.",
                "사진 보관함",
                "녹화한 영상을 사진에 저장할 때만 씁니다.",
            ),
        ],
    },
    "invoice": {
        "brand": "ABCHICKEND INVOICE PRO",
        "effective_en": "December 23, 2026",
        "effective_ko": "2026년 12월 23일",
        "facts": [
            (
                "Your business, clients, documents and bank details",
                "Stored on your device. They leave it only when you send, print, export or back up a document yourself.",
                "사업자 정보, 거래처, 문서, 계좌 정보",
                "기기 안에 저장합니다. 이용자가 직접 문서를 보내거나 인쇄하거나 내보내거나 백업할 때만 밖으로 나갑니다.",
            ),
            (
                "Logo and signature",
                "Stored on your device and placed on your documents.",
                "로고와 서명",
                "기기 안에 저장하고 문서에 넣습니다.",
            ),
            (
                "Face ID or passcode lock",
                "Checked by iOS. The app never receives your face data or passcode.",
                "Face ID·암호 잠금",
                "iOS가 확인합니다. 앱은 얼굴 정보나 암호를 받지 않습니다.",
            ),
        ],
    },
    "voice": {
        "brand": "ABCHICKEND VOICE PRO",
        "effective_en": "December 27, 2026",
        "effective_ko": "2026년 12월 27일",
        "facts": [
            (
                "Recordings and sound files you open",
                "Stored on your device. They leave it only when you share, export or back them up yourself.",
                "녹음과 이용자가 연 소리 파일",
                "기기 안에 저장합니다. 이용자가 직접 공유하거나 내보내거나 백업할 때만 밖으로 나갑니다.",
            ),
            (
                "Microphone",
                "Used only while you record. Recording goes on while the screen is locked until you stop it.",
                "마이크",
                "녹음하는 동안에만 씁니다. 화면을 잠가도 이용자가 멈출 때까지 녹음을 이어 갑니다.",
            ),
            (
                "Speech, text and summaries",
                "Speech is turned into text, and texts are summarised and translated, on your device. Neither is sent to a server of ours or of a speech service. Language files are downloaded from Apple when needed.",
                "말소리, 받아쓴 글, 요약",
                "말소리를 글로 바꾸고, 요약하고, 번역하는 일은 기기 안에서 합니다. 말소리와 글을 저희 서버나 음성 인식 서버로 보내지 않습니다. 필요한 언어 파일은 Apple에서 내려받습니다.",
            ),
        ],
    },
    "drawing": {
        "brand": "ABCHICKEND DRAWING PRO",
        "effective_en": "December 27, 2026",
        "effective_ko": "2026년 12월 27일",
        "facts": [
            (
                "Drawings, layers and texts",
                "Stored on your device. They leave it only when you share, export or back them up yourself.",
                "그림, 레이어, 글자",
                "기기 안에 저장합니다. 이용자가 직접 공유하거나 내보내거나 백업할 때만 밖으로 나갑니다.",
            ),
            (
                "Photos you place in a drawing",
                "The app only receives the photos you pick, and keeps them inside the drawing.",
                "그림에 넣은 사진",
                "이용자가 고른 사진만 받아 그 그림 안에 저장합니다.",
            ),
            (
                "Photos library",
                "Only used to add a drawing or film when you save it to Photos.",
                "사진 보관함",
                "그림이나 영상을 사진에 저장할 때 결과를 넣는 데만 씁니다.",
            ),
        ],
    },
    "planner": {
        "brand": "ABCHICKEND PLANNER PRO",
        "effective_en": "December 27, 2026",
        "effective_ko": "2026년 12월 27일",
        "facts": [
            (
                "Events, tasks, goals, habits, journal notes, moods and focus times",
                "Stored on your device. They leave it only when you share, export or back them up yourself, or when you choose a folder for several devices.",
                "일정, 할 일, 목표, 습관, 일기와 기분, 집중 기록",
                "기기 안에 저장합니다. 이용자가 직접 공유하거나 내보내거나 백업할 때, 또는 여러 기기가 함께 쓸 폴더를 고른 때만 밖으로 나갑니다.",
            ),
            (
                "A folder for several devices",
                "Only if you turn it on. Each device keeps one file in the folder you choose, for example in your own iCloud Drive. We cannot see this folder.",
                "여러 기기가 함께 쓰는 폴더",
                "이용자가 켠 때만 씁니다. 이용자가 고른 폴더(예: 본인의 iCloud Drive)에 기기마다 파일 하나를 둡니다. 저희는 이 폴더를 볼 수 없습니다.",
            ),
            (
                "Events of Apple Calendar",
                "Read only after you connect the calendar, and only shown on your device. They are not changed or sent anywhere.",
                "Apple 캘린더 일정",
                "이용자가 캘린더를 연결한 뒤에만 읽어 기기 화면에 보여 줍니다. 일정을 바꾸거나 밖으로 보내지 않습니다.",
            ),
            (
                "Apple Reminders",
                "Read only when you choose to bring your lists over. They are copied into the app on your device and not changed in Apple Reminders.",
                "Apple 미리 알림",
                "이용자가 가져오기를 고른 때만 읽습니다. 기기 안의 앱으로 복사하며 Apple 미리 알림의 내용은 바꾸지 않습니다.",
            ),
            (
                "Notifications",
                "Created on your device by iOS, without a server.",
                "알림",
                "서버 없이 기기 안에서 iOS 알림으로 만듭니다.",
            ),
            (
                "Face ID or passcode lock",
                "Checked by iOS. The app never receives your face data or passcode.",
                "Face ID·암호 잠금",
                "iOS가 확인합니다. 앱은 얼굴 정보나 암호를 받지 않습니다.",
            ),
        ],
    },
}
