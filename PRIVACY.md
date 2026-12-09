# Privacy policy · 隱私權政策

For the 8806 Workshop app (iPhone, iPad and Android) and the FCguestsys workshop server.
Effective 6 December 2026. [中文版在下方](#中文)

## In short

- FCguestsys is the sign-in book of FRC Team 8806 (OLPDL, Our Lady of Providence High School,
  Taipei). A camera at the workshop door recognises people and records when they come and go. The
  app is how mentors run it and how students see their own hours.
- Everything is kept on the team's own server, a computer in the workshop. The app talks only to
  the server you connect it to. Nothing is sent to us as app makers, to advertisers or to analytics
  services. There are no ads and no tracking.
- Most people in the system are students under 18. Their names and faces are treated as sensitive.

## Who is responsible

FCguestsys is open source: any team can run its own server, and the team that runs a server is
responsible for the data on it. For the 8806 workshop, that is FRC Team 8806 and its mentors. The
app connects only to the server you choose (by scanning a QR code from it, or typing its address).

## What the server keeps

- **People:** name; member or guest; for members, student or mentor, subteam, class or job, notes;
  for guests, whom they visit, why, and when their pass ends.
- **Face photos and face data:** photos taken when someone is registered (by a mentor in the app
  or the admin panel, or at the kiosk), more photos the kiosk keeps when it recognises someone with
  certainty (up to 100 a person by default, at most one every 5 minutes), and the numbers the recognition models compute from these photos. They
  are used only to recognise people at the kiosk. Recognition runs on the server itself; photos
  are not sent to any recognition service.
- **Unrecognised faces:** when the kiosk sees a face it does not know, it saves the photo so an
  admin can say who it is.
- **Comings and goings:** when someone signed in or out, and which camera saw them; hours and visits
  are worked out from these. Who was still in after midnight.
- **The face behind each sign-in:** a small photo of the face the kiosk saw when it signed someone
  in or out, how sure it was, and who it looked like next, so admins can check that it named the
  right person and correct it when it did not.
- **Team life:** points, classes and who came (worked out from sign-ins), "I can't come" notes with
  their reason, messages between students and mentors, and announcements.
- **Accounts and phones:** usernames, roles and passwords (stored as scrypt hashes, never as
  text); which phones are linked to which student; which kiosk screens are paired.
- **Technical logs:** the server computer's logs record the time, address and page of requests,
  for fixing problems.

## What the app keeps on the phone

The server's address and its certificate fingerprint, the sign-in (in the iPhone's Keychain, or
the Android app's private storage), and settings such as language and time zone. Notifications are
made on the phone itself by asking the server; there is no push service. You choose which photos
the app may use; it saves to the photo library only what you ask it to.

## Other companies involved

- **Cloudflare**, only if the team publishes its server on the internet through a Cloudflare
  Tunnel: requests between the phone and the server then pass through Cloudflare, under
  [Cloudflare's privacy policy](https://www.cloudflare.com/privacypolicy/).
- **GitHub:** the Android app, and iPhone copies installed from the team's GitHub releases, ask
  GitHub now and then whether a new version is out; the server does the same for its own updates.
  GitHub sees the address of the device asking, nothing else.
- **Apple and Google** deliver the app (TestFlight, the App Store, or the phone itself) under
  their own policies. The TestFlight copy does not ask GitHub for updates.

## Who can see what

- Mentors and admins of the team, with accounts on its server: viewers can only look; mentors can
  make changes; admins also manage accounts and backups.
- A student's linked phone shows only that student's own hours, visits, points, classes, "I can't
  come" notes and messages, the team's announcements, and how many people are in (counts, no names).
- The kiosk screen shows the name of the person it has just recognised.

## How long it is kept

- Unrecognised faces: deleted after 30 days, unless an admin registers them.
- The face photo kept with each sign-in or sign-out: deleted after 30 days.
- Daily backups (everything, faces included) and daily exports (tables, no photos) on the server
  computer: the last 7 backups and the last 14 exports are kept; older ones are deleted.
- Everything else: until a mentor or admin deletes it. Deleting a person deletes at once their face
  photos and face data, points, messages, "I can't come" notes and phone links. The sign-in log
  keeps their name next to past sign-ins until an admin clears the log, and backups made before
  still hold them until those backups are replaced.
- Unlinking a phone (in the app) ends its link; the student can link again with a new QR code.

## Your choices

Ask a mentor of your team to:

- show you what the system keeps about you, or correct it;
- delete your face photos. The kiosk then cannot recognise you, so it cannot record your hours;
- delete you from the system altogether.

Parents can ask for the same on behalf of their child. Mentors agree to the system's use for the
team; the team tells members about it when they join. You can stop using the app at any time:
deleting it from your phone deletes what it keeps there.

## Children

Students in the system are usually 13 to 18. The app is not meant for children under 13, and
TestFlight does not allow them. The team collects only what it needs to run the workshop, does not
share it, and does not use it for anything else.

## Changes and contact

When this policy changes, the new version replaces this page, with its date at the top; the
history of changes is kept in this repository. Questions about your data: the mentors of your
team. Questions about the app: [open an issue](https://github.com/catfem/FCguestsys/issues)
(please do not post personal data there).

---

## 中文

適用於「8806 工作室」App（iPhone、iPad、Android）與 FCguestsys 工作室伺服器。自 2026 年 12 月 6 日起生效。

### 重點

- FCguestsys 是 FRC 8806 隊（OLPDL，台北天主教崇光高級中學）的簽到簿。工作室門口的相機會辨識人臉，並記錄大家進出的時間。導師用這個 App 管理系統，學生用它查看自己的時數。
- 所有資料都存放在團隊自己的伺服器上，也就是工作室裡的一台電腦。App 只會連線到你指定的伺服器。資料不會傳給我們（App 的開發者），也不會傳給廣告商或分析服務。沒有廣告，也沒有追蹤。
- 系統裡大多數人是未滿 18 歲的學生。他們的姓名和臉部資料都視為敏感資料。

### 誰負責

FCguestsys 是開放原始碼：任何團隊都能架設自己的伺服器，由架設伺服器的團隊負責上面的資料。8806 工作室的資料由 FRC 8806 隊和它的導師負責。App 只會連線到你選擇的伺服器（掃描伺服器上的 QR 碼，或輸入它的位址）。

### 伺服器保存的資料

- **人員：** 姓名；隊員或訪客；隊員的身分是學生或導師、小組、班級或職稱、備註；訪客要拜訪誰、來訪原因，以及通行證到期時間。
- **臉部照片和臉部資料：** 登記時拍的照片（由導師在 App 或管理面板拍攝，或在簽到機上拍攝）；簽到機確定認出某人時另外保留的照片（預設每人最多 100 張，每 5 分鐘最多一張）；以及辨識模型從這些照片算出的數值。這些只用於在簽到機上辨識人。辨識在伺服器本機上進行，照片不會傳給任何辨識服務。
- **未辨識的臉：** 簽到機看到不認識的臉時，會保存照片，讓管理員指認是誰。
- **進出紀錄：** 簽到和簽退的時間、哪一台相機看到；時數和到訪次數由這些紀錄算出。午夜後還在工作室的人。
- **每次簽到的臉部照片：** 簽到機替某人簽到或簽退時看到的臉（一張小照片）、它有多確定，以及第二像的是誰，讓管理員檢查它有沒有認對人，認錯時可以更正。
- **團隊事務：** 積分、課程和出席（由簽到紀錄算出）、「我不能來」的請假和原因、學生與導師之間的訊息，以及公告。
- **帳號和手機：** 使用者名稱、角色和密碼（以 scrypt 雜湊保存，不存原文）；哪些手機連結到哪位學生；哪些簽到機螢幕已配對。
- **技術記錄：** 伺服器電腦的記錄檔會保存請求的時間、位址和頁面，用來排除問題。

### App 在手機上保存的資料

伺服器的位址和憑證指紋、登入狀態（iPhone 存在鑰匙圈，Android 存在 App 的私有儲存空間），以及語言、時區等設定。通知由手機自己向伺服器查詢後產生，沒有推播服務。App 可以使用哪些照片由你決定；只有你要求時，App 才會把檔案存進照片圖庫。

### 相關的其他公司

- **Cloudflare：** 只有在團隊透過 Cloudflare Tunnel 把伺服器公開到網際網路時才會用到。這時手機和伺服器之間的請求會經過 Cloudflare，適用 [Cloudflare 的隱私權政策](https://www.cloudflare.com/privacypolicy/)。
- **GitHub：** Android App，以及從團隊 GitHub 發布頁面安裝的 iPhone App，會不時詢問 GitHub 有沒有新版本；伺服器也會為了自己的更新這樣做。GitHub 只會看到提出詢問的裝置位址。
- **Apple 和 Google** 依照它們自己的政策提供 App（TestFlight、App Store，或手機本身）。TestFlight 版本不會向 GitHub 詢問更新。

### 誰能看到什麼

- 在伺服器上有帳號的團隊導師和管理員：檢視者只能查看；導師可以修改；管理員另外管理帳號和備份。
- 學生連結的手機只會顯示該學生自己的時數、到訪、積分、課程、請假和訊息、團隊公告，以及工作室裡有多少人（只有人數，沒有姓名）。
- 簽到機螢幕會顯示剛剛認出的人的姓名。

### 保存多久

- 未辨識的臉：30 天後刪除，除非管理員已經登記。
- 每次簽到或簽退保留的臉部照片：30 天後刪除。
- 伺服器電腦上的每日備份（全部資料，包括臉部）和每日匯出（表格，不含照片）：保留最近 7 份備份和最近 14 份匯出，較舊的會刪除。
- 其他資料：保存到導師或管理員刪除為止。刪除一個人時，會立即刪除他的臉部照片和臉部資料、積分、訊息、請假和手機連結。簽到記錄會保留他過去簽到時的姓名，直到管理員清除記錄；在那之前做的備份，也會保有他的資料，直到這些備份被取代。
- 在 App 中解除手機連結後，連結就結束；學生可以用新的 QR 碼重新連結。

### 你的選擇

請你的團隊導師：

- 讓你查看系統保存的關於你的資料，或更正它；
- 刪除你的臉部照片。之後簽到機就認不出你，也就無法記錄你的時數；
- 把你從系統中完全刪除。

家長可以代替孩子提出同樣的要求。導師同意團隊使用這套系統；團隊會在成員加入時說明。你隨時可以停止使用 App：從手機刪除 App，就會刪除它在手機上保存的資料。

### 兒童

系統中的學生通常是 13 到 18 歲。這個 App 不是為 13 歲以下的兒童設計的，TestFlight 也不允許他們使用。團隊只收集經營工作室所需的資料，不會分享，也不會用於其他用途。

### 變更與聯絡

本政策變更時，新版本會取代這一頁，並在最上方註明日期；變更的歷史保存在這個儲存庫中。關於你的資料的問題，請洽你的團隊導師。關於 App 的問題，請[提出 issue](https://github.com/catfem/FCguestsys/issues)（請不要在那裡張貼個人資料）。
