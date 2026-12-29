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
        "effective_en": "December 29, 2026",
        "effective_ko": "2026년 12월 29일",
        "facts": [
            (
                "Scripts, folders, rehearsal history and recordings",
                "Stored on your device. They leave it only when you share, export or print them yourself.",
                "대본, 폴더, 연습 기록, 녹화 영상",
                "기기 안에 저장합니다. 이용자가 직접 공유하거나 내보내거나 인쇄할 때만 밖으로 나갑니다.",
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
                "Remote control",
                "Only if you use it. Two of your devices nearby connect directly over Wi-Fi or Bluetooth, encrypted, without an account or a server. iOS asks for local network access first, and the reading device asks you to allow each new remote. Only button presses, the script title and the time left are exchanged.",
                "리모컨",
                "이용자가 쓸 때만 동작합니다. 가까이 있는 이용자의 기기 두 대가 Wi-Fi나 블루투스로 직접, 암호화해 연결하며 계정이나 서버를 거치지 않습니다. iOS가 먼저 로컬 네트워크 접근을 묻고, 새 리모컨은 읽는 기기에서 허용해야 연결됩니다. 주고받는 것은 버튼 조작, 대본 제목, 남은 시간뿐입니다.",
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
        "effective_en": "December 29, 2026",
        "effective_ko": "2026년 12월 29일",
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
                "Photos and scanned paper attached to a document",
                "You pick photos in the system picker, so the app receives only those pictures and cannot see your library. The camera is used only while you scan paper. The pictures are stored on your device and go into the PDF of the document and into your backups.",
                "문서에 첨부한 사진과 스캔한 종이",
                "사진은 시스템 사진 선택 화면에서 고르므로 앱은 고른 사진만 받고 사진 보관함은 볼 수 없습니다. 카메라는 종이를 스캔하는 동안에만 씁니다. 사진은 기기 안에 저장되며 문서 PDF와 백업에 들어갑니다.",
            ),
            (
                "Hours you track",
                "Stored on your device. They leave it only as items of a document you send yourself.",
                "기록한 작업 시간",
                "기기 안에 저장하며, 이용자가 직접 보내는 문서의 항목으로만 밖으로 나갑니다.",
            ),
            (
                "Notifications",
                "Reminders about overdue and recurring invoices are created on your device by iOS, without a server. The app asks for permission when you first turn one on.",
                "알림",
                "기한이 지난 청구서와 정기 청구서 알림은 서버 없이 기기 안에서 iOS 알림으로 만듭니다. 처음 켤 때 허용을 묻습니다.",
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
