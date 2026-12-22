# Privacy policy · 隱私權政策

For the 8806 Workshop app (iPhone, iPad and Android) and the FCguestsys workshop server.
Effective 10 December 2026. [中文版在下方](#中文)

## In short

- FCguestsys is the sign-in book of FRC Team 8806 (OLPDL, Our Lady of Providence High School,
  Taipei). A camera at the workshop door recognises people and records when they come and go. The
  app is how mentors run it and how students see their own hours.
- Everything is kept on the team's own server, a computer in the workshop. The app talks only to
  the server you connect it to. Nothing is sent to us as app makers, to advertisers or to analytics
  services. There are no ads and no tracking.
- If the team links the server to its website, members can also sign in there. The website passes
  their requests to the server and keeps none of their records.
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
  text), for mentors and for students who have their own login; which phones are linked to which
  student; which kiosk screens are paired.
- **Member cards:** the address of a member's card on the team website, and whether the member
  lets it show when they are in the workshop. A member who makes their own card on the website
  also has here what they typed on it (nickname, names, role, a short bio, links to their
  accounts) and the photo they chose for it, if any, plus the kind of physical card they asked
  for. The photo is cut square and saved again, which drops the details a camera adds (such as
  where it was taken). Nobody checks a card before it goes live; an admin can take one down.
- **Technical logs:** the server computer's logs record the time, address and page of requests,
  for fixing problems.

## What the app keeps on the phone

The server's address and its certificate fingerprint, the sign-in (in the iPhone's Keychain, or
the Android app's private storage), and settings such as language and time zone. Notifications are
made on the phone itself by asking the server; there is no push service. You choose which photos
the app may use; it saves to the photo library only what you ask it to.

## The team website

A team can link its server to its website (for 8806, [8806web.ctze.workers.dev](https://8806web.ctze.workers.dev),
which runs on Cloudflare Workers). The link is off until an admin turns it on, and the server makes
the connection to the website, never the other way round. While it is on:

- Members sign in on the website with their own login. The website asks the server for what the
  app's student mode shows (their own hours, visits, points, classes, "I can't come" notes and
  messages, and the announcements) and passes it to the browser without keeping it. Passwords are
  checked by the server.
- For each sign-in, the website keeps a fingerprint (SHA-256) of a random code held in a cookie,
  the account number, and when the sign-in ends (after 30 days, or on signing out). To slow down
  password guessing it counts wrong passwords per address, keeping the address only as a hash, for
  10 minutes; the server gets the visitor's address for the same reason.
- A member who turns it on lets their member card show whether they are in the workshop now, since
  when, and their hours this season, to anyone with the card's link. It is off until they turn it
  on, and the website forgets it whenever the link is down.
- A member card someone made on the website is a public page: anyone with its link sees what
  they put on it, and its photo. The website keeps a copy of each card (and its photo) so cards
  open while the server is off, and drops it when the member deletes the card, an admin takes it
  down or turns the member off. The kind of physical card they asked for stays on the server.
- Faces, face data and kiosk photos never go to the website. A card's photo is one the member
  uploads for the card; it is never used to recognise anyone.

The website's own [privacy page](https://8806web.ctze.workers.dev/privacy/) covers the rest of the site.

## Other companies involved

- **Cloudflare**, only if the team publishes its server on the internet through a Cloudflare
  Tunnel, or links it to the team website: requests between the phone or browser and the server
  then pass through Cloudflare, under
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
  A student who signs in on the team website sees the same there.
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
- Unlinking a phone (in the app) ends its link; the student can link again with a new QR code, or
  by signing in with their own login. A new password ends the other sign-ins made with the old one,
  on phones and on the website.
- Sign-ins on the team website: 30 days, or until you sign out.
- A member card: until its owner deletes it, or until they are deleted. Deleting the card keeps
  its address theirs, so an NFC tag never opens someone else's card.

## Your choices

Ask a mentor of your team to:

- show you what the system keeps about you, or correct it;
- delete your face photos. The kiosk then cannot recognise you, so it cannot record your hours;
- delete you from the system altogether.

Students with their own login can change their username and password themselves, in the app or
on the team website, and turn their member card's status on or off there. They make, change or
delete their own member card there too.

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

適用於「8806 工作室」App（iPhone、iPad、Android）與 FCguestsys 工作室伺服器。自 2026 年 12 月 10 日起生效。

### 重點

- FCguestsys 是 FRC 8806 隊（OLPDL，台北天主教崇光高級中學）的簽到簿。工作室門口的相機會辨識人臉，並記錄大家進出的時間。指導老師用這個 App 管理系統，學生用它查看自己的時數。
- 所有資料都存放在團隊自己的伺服器上，也就是工作室裡的一台電腦。App 只會連線到你指定的伺服器。資料不會傳給我們（App 的開發者），也不會傳給廣告商或分析服務。沒有廣告，也沒有追蹤。
- 如果團隊把伺服器連結到團隊網站，隊員也可以在網站上登入。網站只把他們的要求轉給伺服器，不保存他們的任何紀錄。
- 系統裡大多數人是未滿 18 歲的學生。他們的姓名和臉部資料都視為敏感資料。

### 誰負責

FCguestsys 是開放原始碼：任何團隊都能架設自己的伺服器，由架設伺服器的團隊負責上面的資料。8806 工作室的資料由 FRC 8806 隊和它的指導老師負責。App 只會連線到你選擇的伺服器（掃描伺服器上的 QR 碼，或輸入它的位址）。

### 伺服器保存的資料

- **人員：** 姓名；隊員或訪客；隊員的身分是學生或指導老師、小組、班級或職稱、備註；訪客要拜訪誰、來訪原因，以及通行證到期時間。
- **臉部照片和臉部資料：** 登記時拍的照片（由指導老師在 App 或管理面板拍攝，或在簽到機上拍攝）；簽到機確定認出某人時另外保留的照片（預設每人最多 100 張，每 5 分鐘最多一張）；以及辨識模型從這些照片算出的數值。這些只用於在簽到機上辨識人。辨識在伺服器本機上進行，照片不會傳給任何辨識服務。
- **未辨識的臉：** 簽到機看到不認識的臉時，會保存照片，讓管理員指認是誰。
- **進出紀錄：** 簽到和簽退的時間、哪一台相機看到；時數和到訪次數由這些紀錄算出。午夜後還在工作室的人。
- **每次簽到的臉部照片：** 簽到機替某人簽到或簽退時看到的臉（一張小照片）、它有多確定，以及第二像的是誰，讓管理員檢查它有沒有認對人，認錯時可以更正。
- **團隊事務：** 積分、課程和出席（由簽到紀錄算出）、「我不能來」的請假和原因、學生與指導老師之間的訊息，以及公告。
- **帳號和手機：** 指導老師的帳號，以及有自己登入帳號的學生的帳號：使用者名稱、角色和密碼（以 scrypt 雜湊保存，不存原文）；哪些手機連結到哪位學生；哪些簽到機螢幕已配對。
- **隊員名片：** 隊員在團隊網站上的名片網址，以及隊員是否允許名片顯示他在工作室裡。隊員在網站上自己做名片時，這裡也會保存他填寫的內容（暱稱、姓名、身分、簡短介紹、他的帳號連結）、他為名片選的照片（如果有），以及他申請的實體名片種類。照片會裁成正方形並重新存檔，相機加上的資訊（例如拍攝地點）會被移除。名片上線前沒有人審核；管理員可以把名片下架。
- **技術記錄：** 伺服器電腦的記錄檔會保存請求的時間、位址和頁面，用來排除問題。

### App 在手機上保存的資料

伺服器的位址和憑證指紋、登入狀態（iPhone 存在鑰匙圈，Android 存在 App 的私有儲存空間），以及語言、時區等設定。通知由手機自己向伺服器查詢後產生，沒有推播服務。App 可以使用哪些照片由你決定；只有你要求時，App 才會把檔案存進照片圖庫。

### 團隊網站

團隊可以把伺服器連結到自己的網站（8806 的網站是 [8806web.ctze.workers.dev](https://8806web.ctze.workers.dev)，在 Cloudflare Workers 上執行）。連結預設關閉，要由管理員開啟；而且是由伺服器主動連到網站，網站不會連進伺服器。連結開啟時：

- 隊員用自己的登入帳號在網站上登入。網站向伺服器取得 App 學生模式顯示的內容（自己的時數、到訪、積分、課程、請假和訊息，以及公告），直接傳給瀏覽器，不會保存。密碼由伺服器核對。
- 每一次登入，網站只保存存在 Cookie 裡的一組隨機代碼的指紋（SHA-256）、帳號編號，以及登入何時結束（30 天後，或登出時）。為了防止有人猜密碼，網站會依位址計算密碼錯誤的次數，位址只以雜湊值保存 10 分鐘；伺服器也會收到訪客的位址，用途相同。
- 隊員自己開啟後，他的隊員名片會向任何拿到名片連結的人顯示他現在是否在工作室、從什麼時候開始，以及本賽季的時數。在他開啟之前都是關閉的；連結中斷時，網站就會刪除這項狀態。
- 隊員在網站上做的名片是公開頁面：任何拿到連結的人都能看到他放上去的內容和照片。網站會保存每張名片（和照片）的副本，讓伺服器關閉時名片仍能打開；隊員刪除名片、管理員下架名片或停用該隊員時，網站就會刪除副本。他申請的實體名片種類只保存在伺服器上。
- 臉部、臉部資料和簽到機拍的照片從不會傳到網站。名片照片是隊員自己為名片上傳的，不會用來辨識任何人。

網站其他部分的說明，請見網站自己的[隱私權政策](https://8806web.ctze.workers.dev/zh/privacy/)。

### 相關的其他公司

- **Cloudflare：** 只有在團隊透過 Cloudflare Tunnel 把伺服器公開到網際網路，或把它連結到團隊網站時才會用到。這時手機或瀏覽器和伺服器之間的請求會經過 Cloudflare，適用 [Cloudflare 的隱私權政策](https://www.cloudflare.com/privacypolicy/)。
- **GitHub：** Android App，以及從團隊 GitHub 發布頁面安裝的 iPhone App，會不時詢問 GitHub 有沒有新版本；伺服器也會為了自己的更新這樣做。GitHub 只會看到提出詢問的裝置位址。
- **Apple 和 Google** 依照它們自己的政策提供 App（TestFlight、App Store，或手機本身）。TestFlight 版本不會向 GitHub 詢問更新。

### 誰能看到什麼

- 在伺服器上有帳號的團隊指導老師和管理員：檢視者只能查看；指導老師可以修改；管理員另外管理帳號和備份。
- 學生連結的手機只會顯示該學生自己的時數、到訪、積分、課程、請假和訊息、團隊公告，以及工作室裡有多少人（只有人數，沒有姓名）。學生在團隊網站登入後，看到的也是同樣的內容。
- 簽到機螢幕會顯示剛剛認出的人的姓名。

### 保存多久

- 未辨識的臉：30 天後刪除，除非管理員已經登記。
- 每次簽到或簽退保留的臉部照片：30 天後刪除。
- 伺服器電腦上的每日備份（全部資料，包括臉部）和每日匯出（表格，不含照片）：保留最近 7 份備份和最近 14 份匯出，較舊的會刪除。
- 其他資料：保存到指導老師或管理員刪除為止。刪除一個人時，會立即刪除他的臉部照片和臉部資料、積分、訊息、請假和手機連結。簽到記錄會保留他過去簽到時的姓名，直到管理員清除記錄；在那之前做的備份，也會保有他的資料，直到這些備份被取代。
- 在 App 中解除手機連結後，連結就結束；學生可以用新的 QR 碼，或用自己的登入帳號重新連結。改密碼後，其他用舊密碼登入的手機和網站都會登出。
- 團隊網站上的登入：30 天，或直到你登出。
- 隊員名片：保存到本人刪除，或本人被刪除為止。刪除名片後，名片網址仍然屬於他，所以 NFC 標籤永遠不會打開別人的名片。

### 你的選擇

請你的團隊指導老師：

- 讓你查看系統保存的關於你的資料，或更正它；
- 刪除你的臉部照片。之後簽到機就認不出你，也就無法記錄你的時數；
- 把你從系統中完全刪除。

有自己登入帳號的學生，可以在 App 或團隊網站上自己更改帳號和密碼，也可以在網站上開啟或關閉隊員名片的狀態，以及製作、修改或刪除自己的隊員名片。

家長可以代替孩子提出同樣的要求。指導老師同意團隊使用這套系統；團隊會在成員加入時說明。你隨時可以停止使用 App：從手機刪除 App，就會刪除它在手機上保存的資料。

### 兒童

系統中的學生通常是 13 到 18 歲。這個 App 不是為 13 歲以下的兒童設計的，TestFlight 也不允許他們使用。團隊只收集經營工作室所需的資料，不會分享，也不會用於其他用途。

### 變更與聯絡

本政策變更時，新版本會取代這一頁，並在最上方註明日期；變更的歷史保存在這個儲存庫中。關於你的資料的問題，請洽你的團隊指導老師。關於 App 的問題，請[提出 issue](https://github.com/catfem/FCguestsys/issues)（請不要在那裡張貼個人資料）。
