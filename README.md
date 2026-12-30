# FCguestsys · Team 8806 workshop sign-in

[![CI](https://github.com/catfem/FCguestsys/actions/workflows/ci.yml/badge.svg)](https://github.com/catfem/FCguestsys/actions/workflows/ci.yml)

The sign-in kiosk for the workshop of [FRC Team 8806](https://8806web.ctze.workers.dev/) (OLPDL, Our Lady of
Providence High School, Taipei). Students, mentors and visitors sign **in** and **out** by looking at a
webcam by the door. The kiosk greets them by name and shows how many hours they have put in this week.
Mentors run the admin panel: approve new members, read the hours per subteam, and correct the access log.

| Part | What it does | Where |
| --- | --- | --- |
| **Kiosk** | Live camera, recognition, greeting with role and hours, self-registration | `/` → `web/index.html` |
| **Admin panel** | Today in the workshop, people and face photos, hours, access log, maintenance | `/admin` → `web/admin.html` |
| **Core** | Open-source face detection and recognition, embedding index, access and workshop rules | `app/core`, `app/services` |

## What it does in the workshop

**Who is who.** Everyone is a *team member* or a *guest*, with a role:

| Kind | Roles | Extra fields |
| --- | --- | --- |
| Team member | Student, Mentor | Subteam (Marketing, Engineering, Programming & electrical), class or job |
| Guest | Visiting team, Sponsor, Parent, Alumni, Other visitor | Team or organisation, who they are visiting, reason for the visit, pass end time |

**Who is in.** The kiosk strip shows how many students, mentors and guests are in the workshop right now.
Everyone on the team is trained when they join, so nobody needs a mentor present to use the machines, and
the kiosk does not ask for one. `GET /api/kiosk/status` returns the same counts (no names) for a hallway
screen.

**Hours.** Visits are paired from the sign-in and sign-out events and counted in the workshop's time zone
(`Asia/Taipei`): today, this week (from Monday) and this season (from 1 September, or `FC_SEASON_START`).
Members see their own three numbers on the kiosk after signing in or out. The admin *Hours* page lists every
member with a bar for the season, tabs per subteam and for mentors, the team total, and a CSV export.

**In & out, and late nights.** The admin *In & out* page shows who is in the workshop right now (since when,
for how long), which team members are not, and the faces the kiosk did not recognise today. Anyone still
signed in after **00:00** (local time, `Asia/Taipei` = GMT+8) turns the page and the overview red: *"After
midnight: 2 people are still signed in"*, with a **Sign out** button per person. A watcher notes each late
night once per person, and the page keeps the last 30 days of them; the calendar marks those nights too.

**Closing time.** The workshop does not close on anyone. Before `FC_CLOSING_TIME` (00:00, midnight) the
kiosk header reads *"Open until midnight"*; after it, *"Open until everyone leaves"* while anyone is signed
in, and *"Closed"* once the last person has signed out. Signing in after closing time opens it again, and
`GET /api/kiosk/status` reports the same (`open`, `past_closing`). Whoever signs out properly gets every
hour they stayed. A closing time before 06:00 belongs to the night after that day: 00:00 closes the evening
before it, not the morning of that date.

Past closing time the **mentors still in the workshop get a notification** on their phone, from the
Android app: *"Past closing time (00:00): you and 2 others are still in."* "Still in" means an
account linked to its kiosk profile (admin panel: **Accounts → At the kiosk**) whose person is
signed in at the kiosk. When none of the linked mentors is in, every mentor and admin hears about who is
left, so a student is never there alone without anyone knowing. The app asks `GET /api/auth/alerts`
every 15 minutes and notifies once a night (again only if someone new comes in).

People who never sign out stay on the In & out page through the night, so a late stay is
visible, and are signed out at `FC_AUTO_SIGN_OUT_TIME` (06:00 by default). Their exit is recorded at
`FC_CLOSING_TIME` (00:00), or at midnight if they came in after closing, and marked *auto* in the log, so a
forgotten sign-out does not add a night of hours. Admins also have **Sign everyone out** on the overview,
and every manual change of "inside" is logged with the source *admin*.

**Several people at once.** A group can walk up together. The kiosk recognises up to
`FC_KIOSK_MAX_FACES` (5) faces in one frame and signs each person in or out on their own, with nobody
pressing anything. Each recognised person gets a card on the panel (photo, name, the decision and their
hours); someone it does not know gets a card asking *"guest or team member?"*. A card leaves the screen as
soon as its face leaves the camera, within about half a second, so the next person never reads someone
else's greeting. Standing in front of the kiosk does not sign anyone out again: the kiosk repeats its
decision until that person has been out of the camera's view for `FC_SCAN_COOLDOWN_SECONDS` (at least 5
seconds). Everyone the camera can see is recorded, including people walking past behind the person at the
kiosk, so point the camera where people face it only on their way in or out, or use *Entry only* and *Exit
only* at separate doors. `FC_MIN_FACE_SIZE` ignores faces far in the background.

**Several cameras.** One kiosk computer can use up to four webcams at once. Choose **Cameras** above the
preview, tick the webcams, give each one a name ("Front door") and say what it records: what the top of
the page says, *Entry only* or *Exit only*. So one camera can face people as they come in and another
face them as they leave, side by side on one screen. A paired kiosk screen keeps its cameras on the
server (below); any other kiosk keeps them in its own browser. Each camera
follows and names faces on its own. The panel shows one card per person, whichever camera saw them, and
registration photos are taken by the camera that saw the person. The access log, its CSV export and the
app show which camera recorded each entry and exit. Someone two cameras see at once is recorded once:
while a person stays in view of any camera, another camera only repeats the last decision. So an entry
camera and an exit camera whose views overlap cannot sign someone in and out on every scan. Each camera
adds about ten small detection requests a second for the server (with three or four cameras, about seven
each), so use a PC as the server. Several webcams on one USB controller may need separate ports or a
powered hub, and phones and tablets usually allow only one camera at a time.

**Several doors.** Every kiosk is a screen of the same server, so a workshop can have a kiosk at each
door, on its own computer or tablet, and any number of them. There is nothing to sync: someone who signs
in at the front door can sign out at the back door, and the other way round. Pair each one (**System →
Kiosk screens**, from the browser that will run it) and name it after its door: a camera without a name
of its own is recorded with the screen's name, so the access log shows which door was used. A paired
screen reports its webcams to the server and keeps its cameras there. Each kiosk shows only its own
cameras: one screen with three webcams shows all three, two screens show one each. Under **System →
Kiosk screens**, **Set up** chooses a screen's webcams, their names and what each records, from any
computer; the kiosk switches within half a minute, once nobody is at it. A kiosk on a device other than
the server needs the server on HTTPS to use its camera (see
[Using the camera from another device](#using-the-camera-from-another-device-https)). Cameras pointed at
rooms, which record who comes in and goes out, with hours by room and class attendance by team, are
planned in [docs/plans/rooms-and-map.md](docs/plans/rooms-and-map.md).

**Walking past.** Nobody has to stop and pose. The kiosk names people as they walk past, from a glance
toward the camera: as soon as a new face appears it scans, and it keeps scanning back to back (15–20
frames a second) while any face in view has no name yet, so the moment someone looks up is not missed.
Measured with a fake camera on a 4-core PC running both the server and the kiosk browser: the name was on
screen 0.07–0.17 s after the face detector (which looks ten times a second) first saw the face, so within
about 0.25 s of the face appearing. That held beside someone already standing there and at 2–3 m, and for a
quarter-second glance from someone walking past with their head turned, it came within 0.07 s of the
glance. Scans are 960 px wide, so faces farther away are still large enough, and each scan also looks at
640 and 400 px copies of the frame, where the noise of a dim room hides a face less. Once everyone in view has a name, it goes
back to a scan every 0.65 s, and after 4 s it stops hurrying for someone who never faces the camera.
For the best results:

- Put the camera at about eye height (1.5–1.6 m), on the path people walk, facing them as they come
  in, with the path 1–2.5 m away. A tablet's own camera at chest height sees the underside of chins.
- Light the faces from the front. A window or bright doorway behind the people leaves faces dark.
- Over Wi-Fi or a tunnel each scan also waits on the network: keep the kiosk on the workshop network,
  or run the browser on the server PC.

**Every face found is recorded.** When the kiosk draws a box on a face, that face ends up on record: a
registered person is signed in or out, and anyone else is saved as an unregistered face. The live box and
the scans look for faces at the same sizes, so a face with a box is always one a scan can name; a face too
small for a scan to name (under `FC_MIN_FACE_SIZE` in a 960 px scan) gets no box, and the kiosk asks the
person to come a little closer instead.

**Unregistered faces.** One scan that does not know a face proves little: someone walking past is often
caught turned away or blurred. So the kiosk saves a face it does not know once it has seen it clearly
(turned toward the camera, in focus) a few times over half a second, walking past or not, and logs a
refused entry, so mentors know who came in. A face never seen clearly is not saved: that photo would be no
use. It only asks *"guest or team member?"* once the person *stops* and it has seen them clearly several
times over a second, or they have stayed in view for 5 s; someone it has never seen clearly gets 2.5 s.
People walking past get no card. Every stranger in view gets their own saved face, and the card shows the
person the photo it kept. The same face seen again updates the saved one instead of adding another. Registering - at the kiosk
or later in the admin panel - can use the saved photos, so in a crowded doorway nobody has to point the
camera at the right person again; a kiosk registration from the saved photo also signs them in. Unregistered
faces are deleted after `FC_UNKNOWN_RETENTION_DAYS` (30) days.

**Learning from the kiosk camera.** Photos taken at registration rarely look the way the kiosk's own
camera sees people: other light, another angle, the dim workshop at night. So when the kiosk is *sure*
who someone is, it keeps that frame as an extra photo of theirs, and recognises them more easily in the
room's own conditions from then on. It only learns from a clear face (turned toward the camera, in focus)
of someone allowed in, matched at `FC_KIOSK_LEARN_SIMILARITY` (0.60) or more and well ahead of anyone else on
file (by 0.15, so a look-alike is never learned as someone else), only when the photos *registered* for
them agree (among registered photos alone, theirs are the closest), and only a look it does not have yet.
Without that last check one wrong photo could stick: once one person's face is kept as someone else's, it
matches that face best ever after.
It learns at most one photo per person every `FC_KIOSK_LEARN_MINUTES` (5) and keeps up to
`FC_KIOSK_LEARNED_SAMPLES` (100) per person: the more of the workshop's light, angles and expressions it
has seen, the more surely it knows someone. As each new photo must differ from all they have, learning
slows down by itself once their usual looks are covered. Once full, a new look replaces the learned photo
most like it, so they keep up with a haircut or new glasses. Registered photos are never replaced. A
learned photo takes about 8 KB (a small photo and its embeddings): 100 people with 100 each is about
80 MB. On the person's page the learned photos are listed apart, newest first, marked **Kiosk**; remove
any that is not them. Set `FC_KIOSK_LEARNED_SAMPLES=0` to turn learning off.

Measured with fake-camera clips of a registered person standing in a dark room: before, 2 of 11 scans
did not recognise her and the median similarity was 0.44 (the threshold was 0.40 then); after the kiosk had
learned one photo from a *different* dark clip, every scan recognised her, with a median of 0.64.

**Two recognition models, weighed together.** Every face is recognised by two models, SFace and
InsightFace's MobileFaceNet, and their scores are combined, 30% SFace and 70% MobileFaceNet
(`FC_FACE_MODELS`). Their mistakes are only partly the same, so together they are wrong less often than
either alone, mostly in the dim workshop at night. Measured with fake-camera clips of a registered person
standing in two dark rooms, with the kiosk's learning turned off: SFace alone did not recognise her in 6
of 26 scans; with both models, every scan did. Someone not registered stayed unknown in every scan. The
second model adds about 5 ms a face; walking past is still named as fast. See
[How recognition works](#how-recognition-works).

**Photos and screens cannot sign anyone in.** Holding up a friend's photo on a phone, or a printed one,
does not sign them in. Two small anti-spoofing networks look at each face together with what is around
it (the edge of a phone or of a sheet of paper, the screen's glare and pixels) and say how likely it is to
be a real face; their scores are weighed, 25% and 75% (`FC_LIVENESS_MODELS`). A face scoring below 0.5
(`FC_LIVENESS_THRESHOLD`), averaged over the person's last three scans, is not signed in: the kiosk shows
*"Photos and screens can't sign anyone in. Not signed in"* with no name, and after a second such scan the log
records a refusal, **Looks like a photo or a screen**, against the person it showed. Nothing is learned
from such a face, it is not saved as a stranger, and it cannot register at the kiosk. One dark or blurred
frame of a real person only delays them a moment: the next good frame lifts the average. Photos an admin
uploads in the admin panel are not checked. See [Photos and screens](#photos-and-screens) for how well it
works and how to try it.

**Teaching the kiosk a face it missed.** Sometimes the kiosk does not recognise someone who *is* registered -
a new angle, a hood, poor light - and saves them as an unregistered face. Each saved face says who it *may
be*: the registered person it looks most like, when that is close but below `FC_MATCH_THRESHOLD`. On the
*In & out* page, **This is Kai…** (or **This is…** and a search) adds the face's saved photos to that person
as more face samples, moves the visits the kiosk logged for it to them, and deletes the saved face. The kiosk
then knows them from that angle too: the more such photos a person has, the less often they are missed. A
face that looks like someone else on file asks first (see below). Choose carefully: the wrong person would be
recognised as them; the photos can be deleted again from that person's page. The app does the same under
**Who is it?**.

**Someone the kiosk keeps calling by another name.** When one person's own photos are too few or too
unlike them (taken in other light, with other glasses), their face can look more like someone else's
photos than their own, and the kiosk names them wrongly. These keep that from happening or lasting:

- **Two scans must agree.** Someone who is not in view yet is signed in or out only once two separate
  frames, within 3 seconds, name the same person (`FC_KIOSK_CONFIRM_SCANS`). The kiosk scans a face
  without a name back to back, so this adds well under a second; one odd frame (a turned head, a
  shadow) can no longer sign the wrong person in. While they stay in view, scans only repeat the first
  decision.
- A face almost as like two people as each other (the best less than `FC_MATCH_GAP`, 0.05, ahead of the
  next person) names neither. The kiosk shows no name and keeps looking, rather than signing the wrong
  person in; it is not taken for a stranger either.
- **Look-alikes need a clearer match.** Two people whose registered photos are already close to each
  other (within 0.10 of the threshold: siblings, people who look alike) are the pairs the kiosk mixes up.
  Naming either of them takes 0.05 more than `FC_MATCH_THRESHOLD` and a lead of 0.10 over everyone
  else; anything less is treated as too close to call. Everyone else is named as before.
- Add photos of them, best taken at the kiosk's own camera (their page, **Add photos** and the camera). If
  the kiosk would take those photos for someone else, the panel says who and asks first; say it is them.
  Their own photos are what tells the two apart. (Before, such photos were refused.)
- Photos the kiosk learned that look more like someone else's registered photos than their own person's
  are removed by themselves, at start-up and whenever photos are added. So once the right person has
  their photos, a photo of them the kiosk had kept as the other person's goes.

**Checking the names: the access log.** Each sign-in and sign-out the kiosk records keeps a small photo of
the face it saw (for `FC_ACCESS_PHOTO_DAYS`, 30 days) and who came second, and how close. The *Access log*
shows the face beside each name; click it to see it next to the person's photo on file. *Close calls*
lists the names given with less than 0.10 to spare, and a line above the log counts, for the last 30
days, how often the kiosk named someone and how often an admin marked it wrong: the real error rate of
your own kiosk. When a name is wrong, an admin clicks **Not them?**: the entry stops counting for that
person (their hours and whether they are in are worked out again), any photo the kiosk learned from it
is forgotten, and the face becomes an unregistered face, which can be registered or given to the right
person on the *In & out* page like any other (the entry moves with it).

**Registering a group.** When several new faces are in view, the kiosk offers *"We're on the team"* or
*"We're visiting"* under the list. Each person then gets the form in turn ("Person 2 of 4"), with their own
saved photo, so nobody has to step up to the camera. The details a group usually shares are filled in from
the previous form: class and subteam for team members, organisation, host and reason for guests; names, ID
numbers and team positions are not. *Skip this person* moves on, *Stop here* ends the round, and a summary
lists everyone registered and whether they are signed in. After any registration, *Register someone else*
starts the next form straight away (with the next unregistered face in view, or new photos).

**Calendar and points (prototype).** The *Calendar* shows each day of the month with how many team members
came in (and a bar), team days, and late nights; pick a day to see who came, when, for how long and the
points they earned, and who did not come. Mark a day as a **team day** (build day, kickoff, robot reveal).
*Points* is a leaderboard for the season, month or week, with the rules on the page:

| Points | For |
| --- | --- |
| +10 | each day in the workshop for at least 30 minutes |
| +2 | each full hour that day |
| +5 | extra on a team day |
| -5 | each time someone left without signing out |
| ± | awarded or deducted by a mentor, with a reason |

Members also see their season points on the kiosk after signing in or out.

**Classes.** The three subteams each have their own classes (CAD for engineering, APCS review for
programming, pitch practice for marketing), and some are for every team. Add them on the *Calendar*:
pick a day → **Add a class**, with a title, the teams it is for, the time, and whether it repeats
every week (until a date). A weekly class can be cancelled for one day (exam week, a holiday) and held
again. The calendar marks each day's classes; open one to see who came, by team:

- **Came** when the student was signed in during the class. **Late** if they came more than
  `FC_CLASS_GRACE_MINUTES` (10) after it started, **left early** if they left more than that before it
  ended.
- **Missed** when they were not in, and **can't come** when they said so beforehand (below), which
  counts as excused.
- Students of other teams who came anyway are counted apart, not as attendance.

A class counts the students of its teams who were active members when it ended, so a student who joins
in November is not missed for October.

**"I can't come."** A student taps a day in the app's calendar → **I can't come**, with a reason if they
like (today up to 90 days ahead; they can take it back). Mentors see it on that day of the calendar,
and the student's classes that day count as excused.

**Announcements.** *Messages → Announce* posts a notice to every team or to some subteams (*"Robot reveal
on Saturday: be in at 9:00"*). Students see the ones for their team in the app, and their phone
notifies them.

**Export data.** *System → Export data* (or *Export data* on the overview) downloads everything as
spreadsheet files in one ZIP: people, the whole access log, hours, attendance day by day with points,
the points leaderboard and awards, team days, late nights, member cards (with who wants which physical
card and its fee) and unregistered faces (no face photos).
Times are local, and the CSV files open in Excel with Chinese names intact. A copy is also saved every
morning, after the night's sign-outs, in `data/exports/`; the last 14 are kept and listed on the
System page.

**Backup and restore.** *System → Backup and restore* (admins only) downloads **everything** in one file
that can be restored: people with their face photos and embeddings, the access log, hours, points, team
days, messages, kiosk screens, linked phones and accounts (with their password hashes). Restore it there,
on the same server or a new one, or give it to the installer (`--restore`, see
[Reinstalling or moving to another computer](#reinstalling-or-moving-to-another-computer)). Restoring
replaces everything in the database with the backup; what was there is saved as a backup first, listed on
the same page, so a restore can be undone with one click. Faces are recognised again straight away. A
backup from an older version restores into a newer one (settings added since take their defaults, and a
newly added recognition model computes its embeddings from the photos); a newer one is refused by an older
server. One is also saved every morning in `data/backups/` and the last 7 are kept
(`FC_AUTO_BACKUP_DAYS`). Running the installer again saves one first, too. From a shell:
`python -m app.backup save`, `python -m app.backup restore FILE` and `python -m app.backup list`.
Keep backups as carefully as the server itself: whoever has one has every face photo.

**Android app.** [`android/`](android/README.md) has a native app for mentors' and admins' phones to
run the workshop through the server's API: who is in, people and face photos, approvals, hours, the
calendar, points, the scan log, accounts and the data export, plus a notification for the mentors still
in the workshop past closing time. A person's photos are downloaded only when **Show photos** is
tapped, to save mobile data. The kiosk stays in a browser. Install
[`8806-workshop.apk`](https://github.com/catfem/FCguestsys/releases/latest/download/8806-workshop.apk) from the latest release, tap **Scan QR code** and scan the code
from **Link my phone** in the admin panel (or type the server address and sign in). From then on
the app updates itself from the GitHub releases: on Android 12 and later without asking, while
nobody is using it ([App updates](android/README.md#app-updates)).

**iPhone and iPad app.** [`ios/`](ios/README.md) is the same app for iOS 17 and newer, written in
SwiftUI, with Liquid Glass on iOS 26: every screen of the Android app, student mode and the
notifications. CI builds `8806-workshop.ipa` and publishes it as an `ios-v*` release. The IPA is
not signed, because iOS installs only apps signed for the device: install it with AltStore,
SideStore or Sideloadly and your own Apple ID, or sign it with a developer account
([Install](ios/README.md#install-the-ipa-has-to-be-signed)). With a developer account the team can
also hand out a TestFlight link instead ([TESTFLIGHT.md](ios/TESTFLIGHT.md)). iOS checks for notifications only when
it lets the app run in the background, so they can come late ([what iOS allows](ios/README.md#notifications-and-what-ios-allows)).

**Phones by QR code.** No addresses or passwords to type on a phone:

- *Link my phone* (admin panel, under your name) shows a QR code that signs the app in as you, with
  the server's address and certificate in it.
- On a student's page, *Phones → Link a phone* shows a QR code for the student's own phone. The app
  then opens in **student mode** (below). The page lists the student's phones, and an admin can
  unlink any of them. Linking and unlinking students' phones is for admins.
- *Sign in with the app* on the admin panel's sign-in page shows a QR code instead of asking for a
  password. A mentor or admin whose app is signed in scans it (*More → Sign in on a computer*); the app
  says which browser and computer asked and whether it is on the workshop network, and signs that tab
  in as their account once they tap **Sign in**. The code lasts 2 minutes and only the page that showed
  it can use the approval.

Each code works once, for 10 minutes; the panel shows when it was used, and on which phone. See the
[Android README](android/README.md#linking-with-a-qr-code).

**Student mode.** A student's own phone shows only their own records, in four tabs. A phone gets
there from a mentor's QR code, or by signing in with the student's own login (below):

- **Home**: in or out (and when they last signed in or out, at which door), how many students,
  mentors and guests are in the workshop now, their hours today, this week and this season, their
  points, their next classes, the days they said they can't come, and the newest announcements. When a
  team website is linked, also their member card: a button to make or edit it on the website, one to
  open it, and how far their physical card is.
- **Calendar**: the month with their team's classes, coloured by whether they came, a bar on the days
  they were in, team days, and their season's classes (came, missed, can't come, late). Tap a day for
  its classes and **I can't come**.
- **Hours**: by week, their points (by day, from the mentors, and the rules), and every visit this
  season (when, how long, which door).
- **Messages**: announcements for their team, and their conversation with the mentors.

The phone checks every 15 minutes and notifies them when they sign in or out at the kiosk (if within
the last 2 hours, so an old one is never news), when they were signed out at closing time because they
forgot, when there is a new announcement for their team, and when a mentor answers.

**Messages.** A student writes to the mentors from the app on their own phone (*Ask the mentors* in
student mode). Each student has one conversation, which every mentor and admin can read and answer:
admin panel → **Messages** (the menu counts unread ones), or the app → **More → Messages**, or
**Messages** on the student's page. A mentor can also write first (**Write to a student**). The
answer appears on the student's phone; both apps check every 15 minutes and notify (*"Amy Lin
wrote"*, *"Ms. Chen answered"*), and *Seen* under a message means the other side has read it.
View-only accounts do not see messages. A student can send 10 messages in 10 minutes, each up to
1,000 characters. Deleting a student deletes their messages.

**Students' own logins.** A student can have a username and password of their own, for the team
website and the app. An admin makes one on the student's page (**Login → Make a login**) or for every
student at once (**Accounts → Logins for every student**, with a list of the temporary passwords to
hand out), or the student makes one in student mode (**Home → Your login**). The student chooses their
own password the first time they sign in, and can change the username and the password later, in the
app or on the website. Signing in to the app with it opens student mode on that phone, as a QR code
would; it never opens the admin panel. A new password signs out the student's other phones that signed
in with the old one, while phones linked by a mentor's QR code stay linked. Resetting the password or
turning the login off signs out every phone that signed in with it.

**The team website.** Team members can also sign in on the team website
([catfem/8806web](https://github.com/catfem/8806web), *Team sign-in*) with the same login, and see what
student mode shows: their hours, visits and points, the calendar with their classes and *I can't come*,
announcements, and their conversation with the mentors. They can change their username and password
there, and turn on a line on their member card that says whether they are in the workshop now.
Accounts and records stay on this server; the website keeps no passwords, hours or names. This server
opens one WebSocket to the website (`wss://<site>/api/hub/link`), so nothing here has to be opened to
the internet, and answers the website's requests over it; the website only passes them on. While this
server is off or unreachable, the website's sign-in page says sign-in isn't available right now and
checks again every 30 seconds. To set it up, as an admin:

1. Admin panel → **System → Team website**: check the address (`https://8806web.ctze.workers.dev`
   by default) and save. That makes the link key; copy it.
2. In Cloudflare: **Workers & Pages → the website → Settings → Variables and Secrets → Add**, type
   *Secret*, name `WORKSHOP_KEY`, the key as its value (or `npx wrangler secret put WORKSHOP_KEY` in the
   website's folder).
3. Back in the admin panel, turn on **Let people sign in on the website** and save. The state changes to
   *Connected* within a minute.

**New key** makes another key at once (the old one stops working), for when it may have leaked.

**Member cards.** Signed in on the website, members make their own member card (the page their NFC pin
or QR code opens, `m/?u=<name>`) in its card maker: nickname, names, role, a short bio, links to their
accounts, a style and, if they like, a photo. It is saved here and goes live at once: this server sends
every published card to the website, which keeps a copy so cards still open while the workshop is off.
The photo is cut square (at most 512 px) and saved again as a JPEG, which drops the camera's details.
The link name is chosen once (a tag may already open it; an admin can still change it on the person's
page). Members can also ask for a physical card of a kind the team makes. The admin panel's **Member
cards** page lists every card, who wants which physical card with its fee and who doesn't need one, and
the fees of cards not yet handed over; payments are not recorded. Mentors mark a physical card made,
then handed over (after that, the member can't change their choice). Admins set up the kinds and their
fees, and can take any card down (nobody checks a card before it goes live) and put it back.

**Accounts.** Everyone who uses the admin panel has their own account, with a role:

| Role | Can |
| --- | --- |
| **Admin** | Everything, plus people and their face photos (adding, changing, approving, deleting, saved faces, students' phones), accounts, kiosk screens, clearing the log and maintenance |
| **Mentor** | Run the workshop: sign people in and out, hours, points, team days, classes, announcements and messages. People and their photos are read only |
| **Viewer** | See every page and download exports, but change nothing (a parent rep, a teacher checking hours) |
| **Student** | Only their own records, in the app (student mode) and on the team website; never the admin panel (see *Students' own logins*) |

Admins add accounts under *Accounts*. Each new account gets a temporary password, which the person
replaces at their first sign-in. Resetting a password, changing a role or turning an account off signs
it out everywhere. The first admin comes from `FC_ADMIN_USERNAME` and `FC_ADMIN_PASSWORD`. If everyone
is locked out, run `python scripts/accounts.py reset <username>` on the server to print a new temporary
password.

The admin panel's sign-in lasts until its tab is closed (or 8 hours): reloading keeps it, a new tab or
window asks again. The phone apps stay signed in.

**Approval.** In `.env.example` new team members who register at the kiosk wait for an admin's approval
(`FC_REQUIRE_USER_APPROVAL=true`); until then the kiosk recognises them and says so. Guests get a pass for
24 hours (`FC_GUEST_PASS_HOURS`).

**Also:**

- Entry, exit or automatic direction: one kiosk that toggles, or one per door with `/?mode=in` and
  `/?mode=out`, or one webcam per direction on one kiosk (**Cameras**). A 15-second cooldown stops someone
  standing in front of the camera from bouncing in and out.
- Duplicate protection: a face that is already enrolled cannot be registered again under another name.
- Disabled people, pending members and expired guest passes are recognised but refused, with the reason
  shown and logged.
- Responsive down to phone width, no build step, no CDNs: fonts and the crest are served from `web/assets/`.

## Interface

The pages follow the team website: the scorpion crest on near-black, with a single 8806 blue.

- **Palette:** charcoal `#121316` with panels `#17191D`/`#1D2025`, 1px rules `#2C2E33`–`#5C5F67`, text
  `#F2F2F3`. 8806 blue `#2A6DF4` means *live* or *signed in*; red `#E5534B` is only for refusals,
  late-night alerts and destructive buttons, and comes with a diagonal hatch so it does not rely on colour alone.
  No gradients, glows or shadows.
- **Type:** Archivo (variable width) in its wide, heavy cuts for headlines, names and figures, as on the
  team site; Inter for text; JetBrains Mono for IDs, times and labels; Noto Sans TC for Chinese. All OFL
  and self-hosted in `web/assets/fonts/`.
- **Structure:** square corners and 1px rules instead of cards, asymmetric grids, a ruler under the kiosk
  masthead, crop marks around the 4:3 camera frame, numbered steps, and a perforated pass after
  registration.
- **Crest:** `web/assets/img/brand/` (see its README). Replace those files to rebrand for another team, and
  set `FC_TEAM_NUMBER`, `FC_TEAM_NAME` and the location names.

What the kiosk does to stay up unattended:

| Situation | Behaviour |
| --- | --- |
| Server unreachable | Scans back off 1 s → 2 s → … → 15 s; the footer shows the state and recovers on its own |
| Slow response | Each scan times out after 10 s; a late answer is dropped if the screen has moved on |
| Camera unplugged or busy | Shown on the camera frame; retried every 5 s and whenever a device is plugged in |
| Camera permission denied / page not on HTTPS | Explained in plain words with a retry button |
| Screen dimming | Requests a screen wake lock, again each time the tab becomes visible |
| Someone walks away mid-form | Unknown screen resets after 30 s, registration after 2 min of no typing |
| A mentor approves or disables someone | Takes effect on the very next scan, even within the repeat-scan cooldown |
| Who is in the shop | The workshop strip refreshes every 20 s, and after every scan |

And in the admin panel:

- Every page gets an `AbortController`; leaving a page cancels its requests, so a slow answer never paints
  over a newer page.
- Filters and search live in the URL (`#/people?view=students&q=林`), so reload and back keep them.
- An expired session sends you to sign-in with a notice instead of failing silently.
- The person editor asks before discarding unsaved edits or photos (Cancel, ×, Escape or backdrop), and
  saves only the fields that changed.
- Photos for an existing person upload one by one, so a single blurry photo doesn't fail the batch.
- The CSV exports (access log, hours) neutralise spreadsheet formulas in names.

## Languages

The kiosk and the admin panel are available in **Traditional Chinese (繁體中文)** and **English**,
switched with the EN | 繁中 control (kiosk masthead, admin sidebar and sign-in page). The team `.env`
defaults to Chinese.

| Which language a screen uses | First match wins |
| --- | --- |
| 1. URL | `/?lang=zh-Hant` (also `zh-TW`, `zh-HK`) pins a kiosk; not remembered |
| 2. The visitor's choice | Picking EN or 繁中 is remembered in that browser |
| 3. Server default | `FC_DEFAULT_LANGUAGE=zh-Hant` or `en` (or `install.sh --language zh-Hant`) |
| 4. Browser | `zh-TW`, `zh-HK`, `zh-Hant` → 繁體中文; anything else → English |

What is translated, and how:

- **All interface text** lives in `web/assets/js/i18n/en.js` and `zh-Hant.js` (Taiwan wording:
  簽到/簽退, 指導老師, 訪客證, 核准). `node scripts/check_i18n.mjs` (also run by `pytest`) fails if the two
  drift apart, a placeholder differs, or the HTML/JS uses a key that does not exist.
- **The location** has an English and a Chinese name (`FC_LOCATION_NAME`, `FC_LOCATION_NAME_ZH`); each
  screen shows the one for its language.
- **Server errors** carry a stable code next to the English text — `{"detail": …, "code":
  "face_registered", "params": {"name": "林怡君"}}` — and the browser shows the translated message.
  A test checks every code the API can return has a translation.
- **Refusal and sign-out reasons** in the access log are stored with a code (`disabled`, `pending`,
  `expired`, `closing`, `admin_sign_out`), so old and new log entries read correctly in either language.
  Older databases get the new columns automatically at start-up.
- **Dates, times and sorting** follow the language: 下午07:41, 12月1日星期二, and the People list in
  stroke-count order (王 吳 李 林 張 …) for Chinese.
- **Fonts:** Noto Sans TC (思源黑體) in three weights is self-hosted in `web/assets/fonts/cjk/` (7.2 MB, OFL),
  split by character range, so a browser downloads only the slices for characters on screen — usually a
  few hundred KB. Kiosks need no Chinese fonts installed and no internet.
- **CSV export** includes a UTF-8 byte-order mark, so Excel opens Chinese names correctly.

Adding a language means a new catalog file next to the two above plus one line in
`web/assets/js/lib/i18n.js`; the check script tells you which keys are missing.

## How recognition works

```
 browser webcam ──JPEG frame──▶ POST /api/kiosk/scan
                                   │
                                   ▼
                        ┌──────────────────────┐
                        │ YuNet face detector  │  → bounding box + 5 landmarks
                        └──────────┬───────────┘
                                   ▼
                        ┌──────────────────────┐
                        │ align & crop 112×112 │
                        └──────────┬───────────┘
              ┌────────────────────┴────────────────────┐
              ▼                                         ▼
   ┌──────────────────────┐                  ┌──────────────────────┐
   │ SFace embedding      │ 128-d            │ MobileFaceNet        │ 512-d
   └──────────┬───────────┘                  └──────────┬───────────┘
              └────────────────────┬────────────────────┘
                                   ▼
                        ┌──────────────────────┐
                        │ FaceIndex: weighted  │  → best person ≥ threshold?
                        │ similarity (30 / 70) │
                        └──────────┬───────────┘
                                   ▼
                        AccessService: rules → direction → AccessEvent
```

YuNet and SFace come from the [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo) (YuNet: MIT,
SFace: Apache-2.0). MobileFaceNet (`w600k_mbf.onnx`, trained on WebFace600K) comes from
[InsightFace](https://github.com/deepinsight/insightface)'s `buffalo_sc` pack, whose pretrained models are
licensed **for non-commercial research only**. All three run on the CPU through OpenCV's DNN module, so
you need no GPU and no dlib build. Each enrolled photo is stored as its embeddings (SFace's `float32[128]`,
and MobileFaceNet's `float32[512]` beside it) plus a small aligned face thumbnail for the admin panel.
Matching compares a frame against every stored sample at once (a single matrix-vector product), which
handles tens of thousands of samples easily.

**Weighing the two models.** Each model scores how alike two faces are (the cosine similarity of their
embeddings), but on its own scale: MobileFaceNet calls two different people 0.24 alike as rarely as SFace
calls them 0.40 alike. So each score is first put on SFace's scale, along the straight line through the
model's threshold (to 0.40) and a perfect match (to 1), and the similarity is the weighted average of
those. `FC_MATCH_THRESHOLD` and the margins built on it keep their meaning with any weights, and a face
compared with itself still scores 1. The weights and the thresholds were chosen on 3,000 simulated kiosk
faces of 34 people (photos made dark and noisy, blurred, small, turned, in coloured light). At 0.40:

| Models | Faces not recognised | Pairs of different people taken for the same person |
| --- | --- | --- |
| SFace alone | 84 | 11 of 54,192 |
| SFace 30% + MobileFaceNet 70% | 46 | 5 of 54,192 |

ArcFace (ResNet-100, Apache-2.0, from the ONNX Model Zoo) was tried as well: weighed with SFace at the
same strictness it recognised no more faces, and it costs 50 ms a face, so it is not used. Faces saved
before MobileFaceNet was turned on get its embedding from their thumbnail when the server starts, once.
Without `w600k_mbf.onnx` (download skipped or failed) the server logs a warning and recognises with SFace
alone; set `FC_FACE_MODELS=sface:1` to choose that.

**A third model?** Eleven more recognition models, trained in other ways, were weighed in with the two:
EdgeFace XXS, XS, S and Base, AdaFace IR-18 and IR-50 (trained on WebFace4M), AuraFace (ResNet-100), and
four small MobileNet-based ones. They were tested on two sets of frames made to look like the kiosk's
camera (dark and noisy, blurred, far, turned, coloured light): 1,300 frames of 30 people (faces from
face-api.js's sample photos) and 2,200 frames of 200 people from Labeled Faces in the Wild. Each frame was
named the way the kiosk names it (best person, threshold, gap), and every person was also left out in
turn to count strangers named as someone. A visit is three scans of one person in a random order, the
first scan that names someone deciding it: the kiosk scans a face it does not know back to back, and
takes it for a stranger only after three clear scans.

| Setup | Time a face | Threshold | One scan: missed | Visit: never named | Visit: wrong person | Visit: stranger named |
| --- | --- | --- | --- | --- | --- | --- |
| SFace 30% + MobileFaceNet 70% | 9 ms | 0.40 (the old default) | 1.8% / 4.6% | 0% / 0.01% | 0.08% / 0.11% | **9.2% / 12%** |
| SFace 30% + MobileFaceNet 70% | 9 ms | **0.50** | 4.3% / 13% | 0.10% / 0.27% | 0% / 0.08% | 0% / 0.33% |
| MobileFaceNet 60% + EdgeFace S 40% | 14 ms | 0.50 | 3.4% / 10% | 0.02% / 0.13% | 0% / 0.08% | 0% / 0.53% |
| + AdaFace IR-50 (20/50/30) | 46 ms | 0.50 | 4.3% / 10% | 0.07% / 0.14% | 0% / 0.10% | 0% / 0.35% |

(first set / second set.) At the old default a stranger who stayed for three scans was named as a
member about one time in ten. At 0.50 every kind of visit error is under 1 in 100 with the two models
already in use; a third model misses fewer single scans but takes half as long again to five times as
long and does no better over a visit, so none is used. Servers whose `.env` still says
`FC_MATCH_THRESHOLD=0.40` (the old default, written by the installers) switch to 0.50 at their next
update or installer run.

Checked end to end through the server itself (both models, 0.50, the kiosk's register and scan
endpoints, anti-spoofing off because the test faces are photos): 100 people registered with three
photos each and 100 others did not. Of 500 member visits, 498 were named right, 2 never named (0.4%)
and none named as someone else; of 500 stranger visits none was named as a member. One scan at a time,
members' clean frames went unnamed 0.5% of the time and their dark, blurred or far frames 23%, never
under a wrong name: those are the scans the kiosk repeats.

**The live face box** uses a second, lighter path so it can follow a moving face: about ten times
a second the kiosk sends a 640 px frame to `/api/kiosk/detect`, which runs only YuNet, on the frame and on
a 400 px copy (about 8 ms; its own detector instance, so a recognition scan never holds it up), and
returns the boxes. YuNet finds a small face at one size and misses it at another, so scans look at the
same sizes (and at 960 px for faces farther away) with the box's detection threshold: every face with a
box is found by the scan that names it. Between answers the box glides toward the newest one. While the
face moves, the box aims slightly ahead along its motion so it does not trail behind; while it stands
still, the box eases in gently so the detector's jitter of a pixel or two does not shake it. It fades out
half a second after the face leaves. With `prefers-reduced-motion`, the box jumps to each new position
instead of gliding.

**Recognition** runs on every face in a scanned frame (largest first, up to `FC_KIOSK_MAX_FACES`) and the
server decides for each person separately. The kiosk pairs each result with the box at the same place in
that frame, so names, colours and cards stay with the right faces, and a card lasts exactly as long as its
box: when the detector stops seeing a face for 0.6 s, its card goes. The server keeps, in memory, when it
last saw each person; someone seen again within `FC_SCAN_COOLDOWN_SECONDS` (at least 5 s) is still in front
of the camera and gets the same decision again, not the opposite one.

**The scan pace** follows who is in view. Nobody (as far as the detector can tell): one scan every 3
seconds, in case it missed someone. A face with no name yet: the detector's answer wakes the scanner at
once, and scans follow back to back (30 ms apart; the server needs about 20–40 ms for a 960 px frame) for
up to 4 seconds. Everyone named: a scan every 0.65 s. Each face in a scan also says whether it was `clear`:
YuNet's landmarks put the nose near the middle between the eyes (turned less than about 40°) and between
the eyes and the mouth, and the aligned crop keeps enough detail in its blurrier direction (walking smears
it sideways). Only clear unrecognised faces count toward taking someone for a stranger, and only clear ones
are saved, so the photos mentors see and teach the kiosk with are usable.

### Photos and screens

The anti-spoofing networks are MiniFASNetV2 and MiniFASNetV1SE from Minivision's
[Silent-Face-Anti-Spoofing](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing) (Apache-2.0).
`scripts/download_models.py` downloads their published PyTorch weights and turns them into ONNX files with
`scripts/minifasnet.py` (no PyTorch needed; the weights are read without running any code from the file,
and the result is checked against a known SHA-256). Each network sees the face box redrawn the way their
training's detector drew it, widened to a square 2.7 (V2) or 4 (V1SE) face boxes across, shrunk to 80 ×
80 pixels; the two take under 2 ms a face on the CPU. V1SE, which sees more of what is around the face, is
the better judge of a phone held up, so it counts 75%.

Measured on simulated kiosk frames (34 faces in six kinds of light and blur, three frames each), at the
defaults: 6% of real faces scored below 0.5 in a single frame, nearly all of them very dark or blurred
(averaging three scans makes a real person being refused rarer still); 85% of faces shown on a phone
screen and 65% of faces printed on paper were stopped. A large, sharp print held close enough to fill the
camera is the hardest case. Real rooms, cameras and phones differ, so **try it at your kiosk**: hold up a
registered person's photo on a phone, at the distance someone would, and look for the *Not signed in*
card; then check that real people, in the evening light too, still sign in at once. The System page shows
the models and the threshold. If real people are refused, lower `FC_LIVENESS_THRESHOLD` (say to 0.35); if
photos get through, raise it (say to 0.65). `FC_LIVENESS_MODELS=off` turns the check off.

The engine sits behind a small `FaceEngine` protocol (`app/core/engine.py`). You can swap in another
library by implementing `analyze(image) -> list[DetectedFace]`; recognition models and their weights are
described in `app/core/recognizers.py`.

## Quick start

### One script

There is one installer per system, and both do the same steps: check for Python 3.12+, create
`.venv`, install the packages, download and checksum the models, write `.env` with a random
`FC_SECRET_KEY` and an admin password (asked for, or generated and shown once), then start the real
server on a spare port to prove it works. Running one again is safe: it keeps your `.env`,
certificate and database. The settings, self-check, certificate and summary steps are shared code in
`scripts/install_helper.py`.

| | Windows 10/11 | Linux, macOS |
| --- | --- | --- |
| Installer | `install.cmd`, which runs `install.ps1` (Windows PowerShell 5.1 or PowerShell 7) | `install.sh` (bash) |
| Python | Uses the `py` launcher; offers to install Python 3.13 with `winget` if none is found | `python3.12` or newer from your package manager |
| Download | `git clone` if git is installed, otherwise the GitHub zip | `git clone` |
| Start at boot | `-Service`: a scheduled task that runs at start-up without anyone signed in, plus a firewall rule for private networks | `--service`: a systemd unit |
| Start by hand | Double-click `data\run-server.cmd` | The command the installer prints |

#### Windows

Double-click `install.cmd` in the project folder, or run it from a command prompt with options:

```bat
install.cmd -Https
```

The window stays open at the end so you can copy the admin password. `install.cmd` starts
`install.ps1` with `-ExecutionPolicy Bypass`, because by default Windows runs no `.ps1` files at all,
not even signed ones. The same from PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

**Running `.\install.ps1` itself** from the GitHub zip stops with *"A certificate chain processed, but
terminated in a root certificate which is not trusted by the trust provider"* (or *"…is not digitally
signed"*) when PowerShell's policy is `RemoteSigned`. Windows marks files unzipped from a download as
coming from the internet, and then runs them only with a signature from a certificate the PC trusts,
which the team's self-signed certificate is not until you trust it (below). Use `install.cmd` or the
command above instead, or unblock the file once and run it as before:

```powershell
Unblock-File .\install.ps1
```

On a PC without the code, this downloads it into `C:\fcguestsys` first:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/catfem/FCguestsys/main/install.ps1))) -Dir C:\fcguestsys -Https
```

For `-Service`, right-click `install.cmd` and choose **Run as administrator** (or run the command
above in PowerShell opened as administrator): Windows only lets administrators
register a task that runs before anyone signs in. The task runs as your account, logs to
`data\server.log`, and is removed with `Unregister-ScheduledTask -TaskName FCguestsys`. Running the
installer again stops the server while it updates the packages (Windows will not replace files that
are in use) and starts it again afterwards.

**If Windows still refuses** ("cannot be loaded… not digitally signed" or "…terminated in a root
certificate which is not trusted", also in the `install.cmd` window): a school or company computer
can require signed scripts through Group Policy,
which `-ExecutionPolicy Bypass` cannot override. `install.ps1` is signed with the team's own
certificate, `install-signing.cer`. It is self-signed, so Windows accepts the signature only after you
trust the certificate on that computer, once. First check it is the team's:

```bat
certutil -dump install-signing.cer
```

The line `Cert Hash(sha1)` must read `e13fdd8e97bf59d663ef16d6e2b48fd9cbae7c66` (older Windows prints
it with spaces). Then trust it for your Windows account (Windows asks you to confirm the first):

```bat
certutil -user -addstore Root install-signing.cer
```

```bat
certutil -user -addstore TrustedPublisher install-signing.cer
```

After that `install.ps1` runs under the `AllSigned` and `RemoteSigned` policies, also from the GitHub
zip. The certificate can only sign code: it cannot vouch for a website or issue other certificates.
Remove it with `certutil -user -delstore Root e13fdd8e97bf59d663ef16d6e2b48fd9cbae7c66` and the same
for `TrustedPublisher`. If the policy allows no scripts at all, or ignores certificates you add
yourself, ask whoever manages the computer.

#### Linux and macOS

```bash
./install.sh
```

On a machine without the code, the script clones it first:

```bash
curl -fsSL https://raw.githubusercontent.com/catfem/FCguestsys/main/install.sh | bash -s -- --dir ~/fcguestsys --https
```

#### Options

| Windows | Linux, macOS | What it does |
| --- | --- | --- |
| `-Https` | `--https` | Creates a self-signed certificate in `data/tls/` so tablets and other PCs can use their camera |
| `-Location "…"` | `--location "…"` | English name on the kiosk masthead, e.g. `"Our Lady of Providence High School · Robotics workshop"` |
| `-LocationZh "…"` | `--location-zh "…"` | Chinese name on the kiosk masthead, e.g. `"崇光高中 · 機器人工作室"` |
| `-ClosingTime 21:30` | `--closing-time 21:30` | When the workshop closes; forgotten sign-outs count until then |
| `-Language zh-Hant` | `--language zh-Hant` | Interface language when a browser has not chosen one: `auto`, `en` or `zh-Hant` |
| `-Demo` | `--demo` | Adds a demo team and three weeks of workshop visits (only into an empty database) |
| `-Restore FILE` | `--restore FILE` | Restores a backup: everyone, their face photos, the log, points and accounts (see below) |
| `-Service` | `--service` | Starts the server at boot (see the table above) |
| `-Start` | `--start` | Starts the server when the install finishes |
| `-PublicUrl https://…` | `--public-url https://…` | Publishes through a Cloudflare Tunnel: sets `FC_PUBLIC_URL` and makes kiosks need pairing (see [Deploying](#deploying)) |
| `-Yes` | `--yes` | Never asks; generates the admin password and prints it once |
| `-Dir`, `-Branch`, `-Repo` | `--dir`, `--branch`, `--repo` | Where to download to, and which branch or fork |

All options: `.\install.ps1 -Help` or `./install.sh --help`. Both installers download the `main`
branch when they are not run from inside the project.

#### Reinstalling or moving to another computer

1. On the old server, sign in as an admin and download a backup: *System → Backup and restore →
   Download backup*. (If it no longer starts, take the newest file in its `data/backups/` folder.)
2. Install on the new computer, or in a new folder, as above, and add the backup:

   ```bash
   ./install.sh --restore ~/Downloads/fcguestsys-backup-2026-12-04-2130.zip
   ```

   On Windows: `install.cmd -Restore C:\Users\mentor\Downloads\fcguestsys-backup-2026-12-04-2130.zip`.
   Or install without it and restore the file on the new server's System page.
3. Sign in with your accounts from the backup, with their own passwords. Pair the kiosk screens again if
   the address changed (`FC_KIOSK_ACCESS=paired`), and link phones again if the server's address or
   certificate changed.

Running the installer again in the same folder keeps the data; it saves a backup in
`data/backups/` (`…-before-install.zip`) before changing anything, just in case.

### Updating

The server updates itself from GitHub, to the newest commit on `main` whose tests passed (CI). An admin
sees it under *System → Updates*: the version running, the newest one, what changed, and **Update
now**. With automatic updates on (the default), it updates at night instead: from `FC_UPDATE_TIME`
(03:00) for two hours, once nobody is in and nobody has come or gone for 20 minutes. It asks GitHub
every `FC_UPDATE_CHECK_HOURS` (6) and again when that window opens.

An update:

1. saves a backup, `data/backups/…-before-update.zip`;
2. stops the server and updates the code: `git merge --ff-only` in a copy made with git, else that
   version's files from GitHub's zip (the files it replaces are kept in `data/update/previous/`). The
   data, the models, `.venv` and `.env` are never touched;
3. installs the Python packages when `requirements.txt` changed, and downloads any new face models;
4. starts the new version. The kiosk and the phones are without a server for about ten seconds.

When a step fails, or the new version stops or does not answer within two minutes, the old version comes
back by itself and the System page says why. The night update does not try that version again; it waits
for a newer one (an admin can still start it). Updates change only the code: the database gains new
tables and columns at start-up as always, and the old version still works with it.

The server is started by its launcher, `scripts/serve.py`, which runs it and starts it again after an
update. The installers set this up: on Windows the scheduled task and `data\run-server.cmd` (the
installer's `-Start` still runs uvicorn directly, so that window does not update itself), on Linux and
macOS the systemd service and `--start`. **A server installed before the launcher existed** starts
uvicorn directly and cannot restart itself: run the installer again once. Until then the System page
says so. By hand, start it the same way:

```bash
python scripts/serve.py app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers
```

It does not update, and the System page says why, when the code was changed on the server, another
branch is checked out, the copy has commits that are not on `main`, or git is missing for a copy made
with git. In Docker, build the image again instead (`docker compose build` then `docker compose up -d`).

From the server's shell (`apply` and `rollback` with the server stopped; the launcher does this itself):

```bash
python scripts/update.py check
```

```bash
python scripts/update.py status
```

```bash
python scripts/update.py apply
```

```bash
python scripts/update.py rollback
```

Everything an update did is written to `data/update/update.log`.

### By hand

Requires **Python 3.12+**.

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate
```

On Windows, in PowerShell, activate with `.venv\Scripts\Activate.ps1` instead, and use `copy .env.example .env` below.

```bash
pip install -r requirements.txt
```

```bash
python scripts/download_models.py
```

This fetches YuNet, SFace and MobileFaceNet into `models/`. MobileFaceNet's licence allows non-commercial
research only; add `--no-mobilefacenet` to skip it, and faces are recognised with SFace alone.

When Python cannot check a site's certificate (`certificate verify failed: unable to get local issuer
certificate`, common on a new Windows PC, which fetches missing root certificates only for its own
programs), the script tries again with the operating system's own certificate check, then with Mozilla's
list of certificates, then with `curl`, and last with PowerShell on Windows or `wget` elsewhere.
Certificates are always checked, and so is every file's SHA-256, whatever downloaded it. Files already
there are kept, so running it again only fetches what is missing.

```bash
cp .env.example .env   # then set FC_ADMIN_PASSWORD and FC_SECRET_KEY
```

Optional, to see the admin panel with realistic data — a fictional 13-person team (captain, students in
each subteam, a teacher and an industry mentor, a rookie waiting for approval, a visiting team, a
sponsor, a parent and a former member) with three weeks of weekday evenings, Wednesday programming nights and
Saturday build days, including one auto sign-out at closing. It adds no face photos and refuses to run on
a database that already has people:

```bash
python scripts/seed_demo.py
```

Names are Chinese or English to match `FC_DEFAULT_LANGUAGE`; pass `--lang en` or `--lang zh-Hant` to choose.

```bash
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```

To have it update itself, start it with `python scripts/serve.py` followed by the same arguments
instead of `uvicorn` (see [Updating](#updating)).

Open <http://localhost:8000> for the kiosk and <http://localhost:8000/admin> for the admin panel.
Interactive API docs are at <http://localhost:8000/docs>, from the workshop network only (through a
tunnel or from the internet, `/docs`, `/redoc` and `/openapi.json` answer `404`).

### Docker

```bash
docker build -t fcguestsys .
```

```bash
docker run -p 8000:8000 -v fcdata:/app/data -e FC_ADMIN_PASSWORD=change-me -e FC_SECRET_KEY=$(openssl rand -hex 32) fcguestsys
```

Backups are saved in the `fcdata` volume (`/app/data/backups`). To save one, or restore one, from the
shell (with `docker compose`, use `docker compose exec app` instead of `docker exec <container>`;
copy the file into the container first with `docker cp`):

```bash
docker exec <container> python -m app.backup save
```

```bash
docker exec <container> python -m app.backup restore --yes /app/data/backups/fcguestsys-backup-2026-12-04-2130.zip
```

Then restart the container so the server loads the restored faces.

### Using the camera from another device (HTTPS)

Browsers only allow camera access on `localhost` or over **HTTPS**. To use a tablet or another PC as the
kiosk, put the app behind a TLS reverse proxy (Caddy, nginx) or run uvicorn with a certificate:

```bash
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8443 --ssl-keyfile key.pem --ssl-certfile cert.pem
```

## Deploying

The server is one Python process, with the face models and the database, on a PC or mini-PC in the
workshop (Windows, Linux or macOS). How people reach it is your choice:

| Option | Reachable from | HTTPS for tablet cameras | What is exposed | Verdict |
| --- | --- | --- | --- | --- |
| **Workshop network only** (default) | The school or workshop Wi-Fi | Self-signed (`--https`); each device accepts it once | Nothing | Simplest and safest |
| **Host + Cloudflare Tunnel** | Anywhere, at e.g. `https://8806.example.org` | A real certificate, from Cloudflare | No open ports: the PC dials out to Cloudflare | **Recommended** for checking in from home or a phone |
| **Host + port forwarding** | Anywhere, at your public IP address | You get a certificate yourself (e.g. Caddy with a dynamic-DNS name) | An open port on the router, and your IP address | Works, with more to secure. School networks usually forbid it, and many home connections (CGNAT) cannot do it |
| **Cloudflare Pages** | — | — | — | **Not possible.** Pages serves static files and small JavaScript functions; this system needs Python, OpenCV with its face models, a database and a background job. The server already serves the pages itself |

### Cloudflare Tunnel, step by step

The workshop PC dials out to Cloudflare, so no port is opened on the router. `tunnel.sh` (Linux,
macOS) and `tunnel.cmd` (Windows) do the work: they install `cloudflared` when it is missing (winget on
Windows, Homebrew on macOS, otherwise Cloudflare's own build into `.tools/`, no admin rights needed),
start the tunnel, and check that API `GET` and `POST` requests reach the server through it. Wrangler is
not needed: it deploys Cloudflare Workers and Pages, not tunnels.

**Your own address.** This is how the server is published: the address stays the same, so phones
and kiosk screens keep finding it. You need a domain on Cloudflare; the free plan is enough.

1. In the Cloudflare dashboard, open **Zero Trust → Networks → Tunnels**, create a tunnel of type
   *Cloudflared*, and copy the install command it shows. It ends with the tunnel's token, `eyJ…`.
2. In the tunnel, add a **public hostname**: subdomain `8806`, your domain, service **HTTP** →
   `localhost:8000`. If you installed with `--https`, use **HTTPS** → `localhost:8000` and turn on
   *No TLS Verify* (the local certificate is self-signed).
3. On the workshop PC, with the server running, run `./tunnel.sh` (on Windows, `tunnel.cmd` in a
   Command Prompt run as administrator). It asks for the token (paste the whole install command from
   step 1, or the token alone; it is not shown as you paste) and the address. It finds the token in
   any of the dashboard's commands, with or without quotes, and checks it is whole the way
   `cloudflared` reads it; copy one line, not the steps that install `cloudflared`. Or give both at
   once:

   ```bash
   ./tunnel.sh --token eyJ... --url https://8806.example.org
   ```

   This installs `cloudflared` as a service that starts at boot (with `sudo` on Linux and macOS), sets
   `FC_PUBLIC_URL` and `FC_KIOSK_ACCESS=paired` in `.env`, and checks `GET` and `POST` through the
   address. Restart the server so it reads `.env` (kiosks reached through the tunnel need pairing even
   before that). `--foreground` runs the tunnel in the window instead of as a service, `--reinstall`
   replaces a tunnel installed before, and `--uninstall` removes it. (The installer's `--public-url`
   sets the same two settings.)
4. Open `https://8806.example.org/admin`, sign in, and add an account for every mentor under
   **Accounts**.
5. On each kiosk tablet, open `https://8806.example.org/admin`, sign in as an admin, and pair it under
   **System → Kiosk screens**. Then open `https://8806.example.org/`. The certificate is a real one, so
   the camera works without warnings. A screen that is not paired explains how to pair it instead of
   starting the camera.

From then on, `./tunnel.sh` on its own checks the server's tunnel (`FC_PUBLIC_URL`) and says how to
set it up again when it does not answer. To check any address: `./tunnel.sh --check
https://8806.example.org`.

**A quick tunnel, for a demonstration.** Without an account, `cloudflared` can give the server a
temporary address such as `https://brave-little-robot.trycloudflare.com`. It works only while its
window stays open and connected, and changes every time the tunnel starts (Cloudflare deletes old
ones), so phones linked to an earlier address need a new QR code and kiosk screens lose the server.
So quick tunnels are off: the server refuses requests to a `trycloudflare.com` address, with a page
that says so, and `tunnel.sh` does not start one, unless `.env` has

```bash
FC_ALLOW_QUICK_TUNNEL=true
```

Restart the server so it reads `.env`, then run `./tunnel.sh` (on Windows, double-click
`tunnel.cmd`). It prints the address. It also writes `FC_KIOSK_ACCESS=paired` to `.env`: restart the
server before you share the address, so that kiosk screens there need pairing. When the
demonstration is over, take the line out of `.env` and restart the server again.

The window says when `cloudflared` has connected to Cloudflare, and keeps checking the address every
minute while it runs. `cloudflared` connects out to port 7844: by default this script makes it use
HTTP/2 over TCP (`--protocol http2`), because QUIC, `cloudflared`'s own default, goes over UDP, which
many school and office networks block or drop without an error. If it still does not connect, the
network blocks port 7844 altogether; try another network, such as a phone's hotspot. A
`config.yml` in `~/.cloudflared` also stops quick tunnels (it is for a named tunnel): rename it.

| The check says | Meaning | Fix |
| --- | --- | --- |
| `403` from Cloudflare ("Just a moment…") | Cloudflare's bot check or a firewall rule stopped the request. Browsers get through; the Android app and scripts cannot | Turn off **Security → Bots → Bot Fight Mode** for the domain, or add a WAF custom rule that skips it when the URI path starts with `/api/` |
| `502` or `504` | The tunnel runs but cannot reach the server | Start the server; check the public hostname's service (`http://localhost:8000`) |
| `530`, error 1033 | No tunnel is connected for the address | Start `cloudflared`: the service, or `tunnel.sh` |
| `403`, "quick tunnels are off", on a `trycloudflare.com` address | The server refuses quick tunnels: `FC_ALLOW_QUICK_TUNNEL` is off, or the server started before it was turned on | Use the server's own address. For a demonstration, set `FC_ALLOW_QUICK_TUNNEL=true` in `.env` and restart the server |
| `530`, error 1033 or 1003, on a `trycloudflare.com` address | Nothing is connected to this quick address: its window was closed, the tunnel started again with a new address, or `cloudflared` cannot reach Cloudflare | Use the address the window printed last, and link phones again. If the window says `cloudflared` has not connected, the network blocks port 7844 |
| Error 1003, "Direct IP access not allowed", on your own name | The address was an IP number (such as `104.21.x.x`, what `ping` shows for the name), not the name | Use the name, `https://8806.example.org`: in the browser, in the app's server address and in `FC_PUBLIC_URL`. The firewall is not the cause: `cloudflared` only connects out, so leave the firewall on |
| Error 1014 | The name's DNS record points at a tunnel of another Cloudflare account | Delete the record and add the public hostname in the tunnel itself |
| Error 1016 | `cloudflared` cannot find the service | In the public hostname, the service is `http://localhost:8000` |

**The API from another website.** Pages on another site, such as the team website showing how many
people are in the workshop, can call the public API from the browser once their origin is listed:
`./tunnel.sh --allow-origin https://8806web.example.org` adds it to `FC_CORS_ORIGINS` (restart the
server). Only what needs no sign-in works from there (`/api/kiosk/status`, `/api/kiosk/config`,
`/api/health`): no page on another site, not even a sibling subdomain that the browser sends the
admin cookie to, can make changes. A server-side caller, such as a
Cloudflare Worker or a script, needs no CORS.

A second lock, optional: in **Zero Trust → Access → Applications**, add a self-hosted application for
`8806.example.org/admin` and `8806.example.org/api/admin` that lets in only the mentors' e-mail
addresses (one-time PIN). Leave the kiosk paths outside it. The Android app cannot answer Access's
e-mail PIN, so use this only if nobody uses the app.

**With Docker**, [`compose.yaml`](compose.yaml) runs the server and `cloudflared` together. Put
`TUNNEL_TOKEN=…` (from step 2), `FC_SECRET_KEY`, `FC_ADMIN_PASSWORD` and `FC_PUBLIC_URL` in `.env`,
point the public hostname at `http://app:8000`, and run `docker compose up -d`.

**What changes when the server is public**

- Cookies are marked `Secure` on every HTTPS request, so they never travel unencrypted. Plain HTTP on
  the workshop network keeps working.
- A request that arrives through the tunnel never counts as the server's own screen, even though
  `cloudflared` connects from the same PC.
- Kiosks need pairing for every request that comes through the tunnel (or any proxy), for every
  browser outside the local network, and whenever `FC_PUBLIC_URL` is set, whatever `FC_KIOSK_ACCESS`
  says: `open` only ever means open to the workshop network. Every tunnel, quick ones included, also
  writes `FC_KIOSK_ACCESS=paired` to `.env`. Scanning, registering and the live face box then answer
  only paired screens and the server's own monitor; everyone else gets `403`. A paired screen holds an HTTP-only cookie whose
  SHA-256 hash is stored; removing the screen revokes it. `/api/kiosk/config` and `/api/kiosk/status`
  stay public: settings and head counts, never names.
- Sign-in is throttled per address, but anyone can reach the page: use real passwords (10+ characters)
  and give viewers the *viewer* role.
- The first admin's password from `.env` (`FC_ADMIN_PASSWORD=change-me`, or the `admin` default) only
  works on the workshop network: whoever signs in with it chooses the new password, and through the
  tunnel that could be anyone. Sign in once at the workshop and choose a real password.
- Changes (`POST`, `PUT`, `PATCH`, `DELETE`) are refused when a page on another website made the
  browser send them, including a sibling subdomain such as `8806web.example.org`, which gets the
  admin cookie (it is the same "site"). Browsers say where a request comes from; the Android app
  and scripts are not affected.
- On the `FC_PUBLIC_URL` address, browsers are told to keep to HTTPS (`Strict-Transport-Security`).
  Not on the workshop network, where `--https` uses a self-signed certificate.
- The API docs (`/docs`, `/redoc`, `/openapi.json`) are only served on the workshop network.

## Configuration

All settings are environment variables with the `FC_` prefix (a `.env` file is read automatically). The
defaults below are the built-in ones; `.env.example` sets the team's values (Chinese interface, approval on).

**Team and workshop**

| Variable | Default | Description |
| --- | --- | --- |
| `FC_TEAM_NUMBER` | `8806` | Shown large on the kiosk masthead and in the admin sidebar |
| `FC_TEAM_NAME` | `OLPDL` | Short team name next to the number |
| `FC_APP_NAME` | `8806 Workshop` | Page title and API docs title |
| `FC_LOCATION_NAME` | `Our Lady of Providence High School · Robotics workshop` | Location shown in English |
| `FC_LOCATION_NAME_ZH` | `崇光高中 · 機器人工作室` | Location shown in Chinese |
| `FC_DEFAULT_LANGUAGE` | `auto` | `auto` follows each browser; `en` or `zh-Hant` sets the default (see [Languages](#languages)) |
| `FC_TIMEZONE` | `Asia/Taipei` | Time zone for closing time, "today" and "this week". Checked at start-up |
| `FC_CLOSING_TIME` | `00:00` | Closing time (24-hour, local; before 06:00 counts as that night). The workshop stays open until the last person signs out; the mentors still in are notified in the app |
| `FC_AUTO_SIGN_OUT` | `true` | Sign out people who never signed out, recorded at closing time |
| `FC_AUTO_SIGN_OUT_TIME` | `06:00` | When that happens: the end of the night, so late nights show first |
| `FC_UNKNOWN_RETENTION_DAYS` | `30` | Days an unrecognised face saved at the kiosk is kept unless registered |
| `FC_ACCESS_PHOTO_DAYS` | `30` | Days the face behind each kiosk sign-in and sign-out is kept for checking in the access log (0 keeps none) |
| `FC_AUTO_EXPORT_DAYS` | `14` | Daily data exports kept in `FC_EXPORT_DIR`; `0` turns the automatic export off |
| `FC_EXPORT_DIR` | `./data/exports` | Where the daily exports are saved |
| `FC_AUTO_BACKUP_DAYS` | `7` | Daily backups (everything, faces included) kept in `FC_BACKUP_DIR`; `0` turns the automatic backup off. Backups saved before a restore or an install are kept until you delete them |
| `FC_BACKUP_DIR` | `./data/backups` | Where backups are saved. Put it on another disk, or copy it off the server now and then, so a failed disk does not take the backups with it |
| `FC_SESSION_MAX_AGE_SECONDS` | `28800` | How long an admin stays signed in (`.env.example`: a day, for the app's alerts) |
| `FC_SEASON_START` | empty | First day of "season" hours, e.g. `2026-09-01`. Empty means 1 September of the school year |
| `FC_CLASS_GRACE_MINUTES` | `10` | Coming to a class more than this many minutes after it starts is *late*; leaving more than this before it ends is *left early* |

**Updates** (see [Updating](#updating))

| Variable | Default | Description |
| --- | --- | --- |
| `FC_AUTO_UPDATE` | `true` | Update at night when a new version passed its tests. The switch on the System page overrides it (saved in `data/update/settings.json`) |
| `FC_UPDATE_TIME` | `03:00` | When the night's update may start (local time); it may start until two hours later, once nobody is in |
| `FC_UPDATE_CHECK_HOURS` | `6` | How often the server asks GitHub for a new version (1 to 168) |
| `FC_UPDATE_REPO` | `catfem/FCguestsys` | Where updates come from (`owner/name`), for a fork |
| `FC_UPDATE_BRANCH` | `main` | The branch updates come from; the copy must be on it |
| `FC_UPDATE_DIR` | `./data/update` | What the updater saves: what is available, the last update, its log |

**Access and recognition**

| Variable | Default | Description |
| --- | --- | --- |
| `FC_ADMIN_USERNAME` | `admin` | Username of the first admin account, created when there are no accounts yet |
| `FC_ADMIN_PASSWORD` | `admin` | Its password. A placeholder or anything under 10 characters must be changed at first sign-in. Ignored once accounts exist |
| `FC_PUBLIC_URL` | empty | The `https://` address when published (e.g. through a Cloudflare Tunnel). Shown in the admin panel and the installer, and put in the phones' QR codes |
| `FC_TLS_CERT` | `./data/tls/cert.pem` | The HTTPS certificate the installer made (`--https`). Phone QR codes carry its SHA-256 so the app trusts the server without asking |
| `FC_KIOSK_ACCESS` | `open` | `paired`: only screens an admin paired (System → Kiosk screens) and the server's own screen can run the kiosk. `open` lets any browser on the local network run it; through a tunnel or proxy, from outside the local network, or with `FC_PUBLIC_URL` set, pairing is always needed |
| `FC_CORS_ORIGINS` | empty | Other websites whose pages may call the API from the browser, comma-separated (`https://…`, or `*`). Only what needs no sign-in works from there |
| `FC_SECRET_KEY` | random | Signs the admin session cookie. If unset, sessions reset on every restart |
| `FC_REQUIRE_USER_APPROVAL` | `false` | Team members who self-register at the kiosk start as *pending* until a mentor approves them (`true` in `.env.example`) |
| `FC_GUEST_PASS_HOURS` | `24` | Default guest pass length |
| `FC_SCAN_COOLDOWN_SECONDS` | `15` | Someone is recorded again only after being out of the camera's view this long (at least 5 seconds); until then the kiosk repeats its last decision |
| `FC_KIOSK_MAX_FACES` | `5` | Faces the kiosk recognises in one frame (1 to 10), largest first. Each person is signed in or out on their own |
| `FC_KIOSK_CONFIRM_SCANS` | `2` | Scans (separate frames, within 3 s) that must name the same person before they are signed in or out (1 to 5; 1: the first scan decides) |
| `FC_KIOSK_LEARNED_SAMPLES` | `100` | Extra photos per person the kiosk learns from its own camera when it is sure who someone is (0 to 2000, about 8 KB each; 0 turns learning off). Marked **Kiosk** on the person's page |
| `FC_KIOSK_LEARN_MINUTES` | `5` | At most one learned photo per person this often (0 to 1440) |
| `FC_KIOSK_LEARN_SIMILARITY` | `0.60` | A frame is learned only from a match at least this similar (never below `FC_MATCH_THRESHOLD`). Lower learns more often |
| `FC_REGISTRATION_SAMPLES` | `5` | Photos taken at kiosk registration |
| `FC_DATABASE_URL` | `sqlite:///./data/fcguestsys.db` | Any SQLAlchemy URL (SQLite, PostgreSQL, …) |
| `FC_MODELS_DIR` | `./models` | Where the ONNX models live |
| `FC_FACE_MODELS` | `sface:0.3,mobilefacenet:0.7` | Recognition models and how much each counts (see [Weighing the two models](#how-recognition-works)). `sface:1` recognises with SFace alone. A model whose file is missing is left out with a warning |
| `FC_LIVENESS_MODELS` | `minifasnetv2:0.25,minifasnetv1se:0.75` | Anti-spoofing networks and how much each counts (see [Photos and screens](#photos-and-screens)). `off` turns the check off. A network whose file is missing is left out with a warning |
| `FC_LIVENESS_THRESHOLD` | `0.5` | Faces scoring below this (0 to 1, averaged over a person's last three scans) are taken for a photo or a screen and not signed in |
| `FC_MATCH_THRESHOLD` | `0.50` | Minimum similarity to accept a match (on SFace's scale, whatever the models). Higher means stricter |
| `FC_MATCH_GAP` | `0.05` | The best person must be this far ahead of the next to be named; a face closer to two people than that is named neither. Learned photos that look this much more like someone else are removed. 0 turns it off |
| `FC_DETECTION_SCORE_THRESHOLD` | `0.85` | Minimum detector confidence in a full-size frame (the live box, and scans at 640 and 400 px, use the lower of this and 0.7) |
| `FC_MIN_FACE_SIZE` | `60` | Ignore faces narrower than this many pixels (too far away) |

**Tuning tip:** SFace's reference threshold is 0.363. The default of 0.50 is much stricter: on two test
sets it keeps strangers, wrong names and people never named each under 1 visit in 100 (see
[A third model?](#how-recognition-works)). Lower it (to 0.46 at the least) if enrolled people often have
to wait for a name; raise it if strangers are still matched. Enrolling several samples per person, in the workshop's own lighting, matters more than the
threshold. If people arrive already wearing safety glasses, enrol one photo with them on.

## API

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/kiosk/config` | – | Kiosk settings: team, location names, closing time, policy |
| `POST` | `/api/kiosk/detect` | – | `image` (small frame) → face boxes only, largest first. No recognition, nothing stored; the kiosk calls it ~10×/s to keep the box on the face |
| `GET` | `/api/kiosk/status` | – | Who is in the workshop, as counts only: students, mentors, guests, `open` (before closing time or anyone in), `past_closing`, `closes_at` |
| `POST` | `/api/kiosk/scan` | – | `image` + `mode` (`auto`/`in`/`out`) + `capture` → `faces`: recognition, decision, member hours and points, and `clear` (frontal and in focus) for every face (largest first), plus workshop status. The top-level fields repeat the largest face for older clients. With `capture`, each clear unrecognised face is saved once |
| `GET` | `/api/kiosk/captures/{token}/photo` | – | The face just saved (only for 30 minutes) |
| `POST` | `/api/kiosk/register` | – | Profile fields (incl. `role`, `subteam`) + `images[]`, or `capture_token` to use the saved face → new guest or team member |
| `GET` | `/api/kiosk/access` | – | Whether this browser may run the kiosk (`FC_KIOSK_ACCESS`) |
| `GET` | `/api/kiosk/cameras` | – | This screen's cameras: `managed` (a paired screen), `device` (its name), `cameras` (`key`, `label`, `name`, `mode` `kiosk`/`in`/`out`, `used`) |
| `POST` | `/api/kiosk/cameras/report` | – | `{"webcams": [{key, label}], "using": [...]}`: the webcams a paired screen sees and uses. A screen with no cameras set up yet keeps the ones it uses; after that a report only adds webcams. Unpaired kiosks store nothing |
| `PUT` | `/api/kiosk/cameras` | paired screen | `{"cameras": [{key, label, name, mode, used}]}`: the kiosk's own **Cameras** choice (1 to 4 used) |
| `POST` | `/api/auth/login` · `/logout` | – | Admin session. `forget_on_close: true` (the admin panel) makes the cookie end with the browser. A student's own login needs `device_name` (the apps send it) and links that phone instead: student mode, the student in `student`; without it, 403 `student_login` |
| `GET` | `/api/auth/session` | – | Who is signed in: username, name, role, whether the password must change |
| `POST` | `/api/auth/password` | account | Change your own password (ends your other sessions). A student with a temporary password who sends `device_name` then gets student mode on that phone |
| `POST` | `/api/auth/link-code` | account | A QR code that signs a phone in as you: `payload`, `server`, `expires_in` |
| `GET` | `/api/auth/link-code/{id}` | account | Whether a code you showed was used (`used`, `expired`, `device_name`) |
| `POST` | `/api/auth/link` | – | The app uses a code (`code`, `device_name`): signed in as the account, or the student's phone cookie (student mode). Throttled like sign-in |
| `POST` | `/api/auth/qr-signin` | – | The sign-in page asks to be signed in by the app: `id`, `secret`, `payload` (`fcguestsys://signin?c=…`), `expires_in` (120 s; 5 at a time per address) |
| `POST` | `/api/auth/qr-signin/look` | mentor | `{"code"}`: which browser and system asked, and whether from the workshop network |
| `POST` | `/api/auth/qr-signin/approve` | mentor | `{"code"}`: sign that page in as you |
| `POST` | `/api/auth/qr-signin/{id}` | – | `{"secret"}`: the page asks whether it was approved (`waiting`, `signed_in` with the session, `expired`) |
| `GET` | `/api/student/me` | student's phone | The student this phone is linked to: name, member ID, subteam, whether they are in, unread answers (`unread_messages`, `latest_reply`), `latest_announcement`, `last_passage` (their last sign-in or sign-out) |
| `GET` | `/api/student/home` | student's phone | The app's first screen in one answer: `me`, `workshop` (how many are in), `hours`, `points`, `next_classes`, `absences`, `announcements`, `timezone`, and `member_card` (null without a linked team website) |
| `GET` | `/api/student/hours` · `/points` | student's phone | Their hours (today, week, season, by week) / their points (by day, mentors' awards, the rules) |
| `GET` | `/api/student/visits?before=` | student's phone | This season's visits, newest first, a page at a time (`before`: the oldest visit's start) |
| `GET` | `/api/student/calendar?month=` · `/classes` | student's phone | The month with their team's classes, their hours and the days they can't come / their classes: upcoming, this season's with whether they came, and the totals |
| `GET` | `/api/student/announcements` | student's phone | The announcements for every team or their own |
| `GET/POST` | `/api/student/absences` | student's phone | The days from today they said they can't come / say so: `{"day", "reason"}` (today up to 90 days ahead; again for the same day changes the reason) |
| `DELETE` | `/api/student/absences/{id}` | student's phone | They can come after all |
| `GET/POST` | `/api/student/messages` | student's phone | The conversation with the mentors (reading marks their answers read) / write to them: `{"body"}`, up to 1,000 characters, 10 per 10 minutes |
| `POST` | `/api/student/unlink` | student's phone | The student unlinks their phone |
| `GET/POST/PATCH` | `/api/student/login` | student's phone | Their own login (`username`, null when none yet; `must_change_password`) / make one: `{"username", "password"}` / change it: `{"current_password", "username", "new_password"}` (a new password signs out their other phones that signed in with the old one) |
| `POST` | `/api/admin/people/{id}/link-code` | admin role | A QR code that links an active student's phone |
| `GET` | `/api/admin/people/{id}/phones` | admin | The phones linked to a student |
| `DELETE` | `/api/admin/people/{id}/phones/{link}` | admin role | Unlink one |
| `GET/POST` | `/api/admin/people/{id}/login` | admin role | A student's own login (`username`, `last_login_at`, …) / make one, with a temporary password and a username made from their name |
| `POST` | `/api/admin/accounts/students` | admin role | A login for every active student without one; the answer has the temporary passwords, once |
| `GET/PUT` | `/api/admin/website` | admin role | The link to the team website: `url`, `enabled`, `key`, `status` (connected or not, since when, requests answered, the last error) / save `{"url", "enabled"}` |
| `POST` | `/api/admin/website/key` | admin role | A new link key; the old one stops working at once |
| `GET` | `/api/admin/member-cards` | any account | Every member card (`person_id`, `full_name`, `card_id`, `nickname`, `hidden`, `physical`: kind, `fee`, `state`), the kinds, `totals` (`wanted`, `made`, `handed_over`, `fees_open`) and the website's address |
| `PATCH` | `/api/admin/member-cards/{person_id}` | admin role | Take a card down or put it back: `{"hidden"}` |
| `PUT` | `/api/admin/member-cards/{person_id}/physical` | mentor | A physical card's state: `{"state": "wanted" \| "made" \| "handed_over" \| null}` (null cancels it) |
| `GET` | `/api/admin/member-cards/{person_id}/photo` | any account | The card's photo (JPEG) |
| `POST/PUT` | `/api/admin/member-cards/kinds[/{id}]` | admin role | Add or change a kind of physical card: `{"name_en", "name_zh", "fee", "note_en", "note_zh", "active"}` |
| `GET` | `/api/admin/messages` | mentor | Every student's conversation, newest first, with unread counts |
| `GET/POST` | `/api/admin/people/{id}/messages` | mentor | One student's conversation (reading marks the student's messages read) / answer: `{"body"}`, signed with your name |
| `GET/POST` | `/api/admin/accounts` | admin role | List or add accounts (the answer includes a temporary password) |
| `PATCH/DELETE` | `/api/admin/accounts/{id}` | admin role | Change role, turn off or on, delete |
| `POST` | `/api/admin/accounts/{id}/reset-password` | admin role | New temporary password |
| `GET` | `/api/admin/kiosk-devices` | admin | Paired kiosk screens |
| `POST/DELETE` | `/api/admin/kiosk-devices[/{id}]` | admin role | Pair the calling browser as a kiosk / remove one (and its cameras) |
| `PATCH` | `/api/admin/kiosk-devices/{id}` | mentor | `{"name", "cameras": [{id, used, name, mode}]}`: rename a screen, set up its cameras |
| `GET` | `/api/admin/stats` · `/system` | admin | Overview numbers (incl. workshop status, team hours this week), engine and policy info |
| `GET` | `/api/admin/hours` | admin | Today, this week and this season per team member, with days attended |
| `GET` | `/api/admin/presence` | admin | Who is in now, members not in, unregistered faces today, late nights |
| `GET/DELETE` | `/api/admin/captures[/{id}]` · `/{id}/photo` | admin (admin role to delete) | Unregistered faces |
| `POST` | `/api/admin/captures/{id}/register` | admin role | Create a person from a saved face |
| `POST` | `/api/admin/captures/{id}/assign` | admin role | `{"person_id"}`: the saved face is someone already registered; its photos become theirs (the list's `suggestion` says who it may be) |
| `GET` | `/api/auth/alerts` | account | What the app should notify this account about (`closing`: past closing time, who is still in; `messages`: students' unread messages) |
| `GET` | `/api/admin/calendar?month=` · `/calendar/{date}` | admin | Attendance per day; who came and who did not; each day's classes (with attendance counts) and who can't come |
| `GET/POST` | `/api/admin/classes` | mentor to change | Every class / add one: `{"title", "subteams", "day", "start_time", "end_time", "weekly", "until", "place", "note"}` (no subteams: every team) |
| `GET/PUT/DELETE` | `/api/admin/classes/{id}` | mentor to change | One class / change it / delete it |
| `POST/DELETE` | `/api/admin/classes/{id}/skips[/{day}]` | mentor | Cancel one day of a weekly class (`{"day"}`) / hold it again |
| `GET` | `/api/admin/classes/{id}/attendance?day=` | admin | Who came to that class that day, by team: came, late, left early, missed or can't come; students of other teams apart |
| `GET` | `/api/admin/absences?start=&end=` | admin | The days students said they can't come (from today unless `start` is given) |
| `GET/POST` | `/api/admin/announcements` | mentor to post | Every announcement / post one: `{"body", "subteams"}` (no subteams: every team) |
| `DELETE` | `/api/admin/announcements/{id}` | mentor | Delete one |
| `PUT/DELETE` | `/api/admin/calendar/{date}/team-day` | admin | Mark or unmark a team day |
| `GET` | `/api/admin/points?period=` | admin | Leaderboard for `season`, `month` or `week`, with rules |
| `POST/DELETE` | `/api/admin/points/adjustments[/{id}]` | admin | Award or deduct points by hand |
| `GET` | `/api/admin/export` | admin | Everything as CSV files in one ZIP |
| `GET` | `/api/admin/exports` · `/exports/{name}` | admin | The automatic daily exports |
| `GET` | `/api/admin/backup` | admin role | A backup of everything, faces and accounts included (ZIP) |
| `GET` | `/api/admin/backups` · `/backups/{name}` | admin role | Backups kept on the server (daily, before a restore, before an install) |
| `POST` | `/api/admin/backups/restore` · `/backups/{name}/restore` | admin role | Replace everything with an uploaded or a kept backup; what was there is saved first |
| `GET` | `/api/admin/update` | admin role | The version running, the newest one that passed CI, what changed, the last update |
| `POST` | `/api/admin/update/check` | admin role | Ask GitHub again now (at most once a minute) |
| `PATCH` | `/api/admin/update` | admin role | `{"auto": true}`: update automatically at night, or not |
| `POST` | `/api/admin/update` | admin role | Update now: the server saves a backup, stops, updates and starts again |
| `GET/POST` | `/api/admin/people` | admin (admin role to create) | List (filters: `q`, `type`, `status`, `inside`) / create with images, role, subteam |
| `GET/PATCH/DELETE` | `/api/admin/people/{id}` | admin (admin role to change) | Read / update any field / delete. Mentors may change only `is_inside` (sign in or out), which is logged |
| `POST` | `/api/admin/people/{id}/samples` | admin role | Add face samples |
| `GET/DELETE` | `/api/admin/samples/{id}[/image]` | admin (admin role to delete) | Sample thumbnail / delete sample |
| `GET/DELETE` | `/api/admin/events` | admin | Paginated access log (`close=true`: close calls and names marked wrong; each entry has `has_photo`, `runner_up_name`/`_similarity`, `mistaken_name`) / clear |
| `GET` | `/api/admin/events/{id}/photo` | admin | The face the kiosk saw for this entry (kept `FC_ACCESS_PHOTO_DAYS`) |
| `GET` | `/api/admin/events/accuracy?days=30` | admin | How often the kiosk named someone (`named`), was marked wrong (`wrong`), and close calls (`close`) |
| `POST` | `/api/admin/events/{id}/wrong-person` | admin role | "Not them": the entry no longer counts for that person, the face learned from it is forgotten, the face becomes an unregistered face |
| `POST` | `/api/admin/maintenance/sign-out-everyone` | admin | Sign out everyone still inside (logged as an admin sign-out) |
| `POST` | `/api/admin/maintenance/purge-expired-guests` | admin | Delete expired guests |
| `POST` | `/api/admin/maintenance/reload-index` | admin | Rebuild the in-memory index |

In the *Auth* column, *admin* means any signed-in account. Viewers can only read (`GET`). Every change
needs a mentor or admin. *Mentor* endpoints (messages) need a mentor or admin even to read. *Admin role* endpoints, clearing the log, deleting expired guests and reloading
the index need an admin. Kiosk endpoints marked – are limited to paired screens when
`FC_KIOSK_ACCESS=paired`, through a tunnel or proxy, and from outside the local network; the
exceptions are `config`, `status` and `access`.

## Project structure

```
app/
  main.py              App factory: wiring, middleware, static pages, closing-time watcher
  config.py            Settings (FC_* environment variables)
  backup.py            python -m app.backup save | restore FILE | list
  database.py          SQLAlchemy engine / sessions, additive schema upgrades
  models.py            Person (role, subteam), FaceSample, AccessEvent
  schemas.py           Pydantic request/response models
  security.py          Login throttling
  core/                ── Face recognition core (no web or DB code)
    engine.py          FaceEngine protocol + OpenCV YuNet/SFace(/MobileFaceNet) engine
    recognizers.py     Recognition models and how their scores are weighed together
    liveness.py        Anti-spoofing: photos and screens held up to the camera
    index.py           In-memory similarity index
    service.py         Detect → embed → match helpers
    imaging.py         Image decode/encode, embedding (de)serialisation
  services/            ── Business rules
    people.py          Enrolment, duplicate checks, CRUD, purge, stats
    access.py          Access rules, direction, cooldown, access log
    team.py            Roles per kind, member-only fields, who is in the workshop
    attendance.py      Visits from events, hours per day/week/season, end-of-night sign-out
    captures.py        Unrecognised faces saved at the kiosk; register from them
    corrections.py     The face behind each sign-in, close calls, "Not them?" corrections
    presence.py        Who is in now and who is not; late nights after 00:00
    ledger.py          Calendar (per-day attendance, team days) and points
    export.py          Everything as CSV files in a ZIP; the daily automatic export
    backup.py          Backups that can be restored (faces included); the daily backup
    updates.py         The server updating itself: what is available, Update now, at night
    accounts.py        Admin-panel accounts and roles, scrypt password hashes, temporary passwords
    kiosk_devices.py   Paired kiosk screens (FC_KIOSK_ACCESS=paired) and each one's cameras
  api/                 ── HTTP routers
    kiosk.py  auth.py  admin.py  deps.py
web/
  index.html           Kiosk markup and view templates
  admin.html           Admin shell
  assets/css/          fonts.css, fonts-cjk.css, base.css (design system), kiosk.css, admin.css
  assets/fonts/        Archivo, Inter, JetBrains Mono; cjk/ Noto Sans TC slices (woff2, OFL)
  assets/img/          ruler and perforation SVG tiles; brand/ team crest and icons
  assets/js/i18n/      en.js, zh-Hant.js — every interface string
  assets/js/lib/       api (timeouts, cancellation), camera, dom, format, i18n, ui, wakelock
  assets/js/kiosk/     main (state machine), feeds (one per webcam), cameras (choosing webcams), scanner,
                       tracker (live face box), tracks, overlay, views
  assets/js/admin/     main (router, session), auth (roles, password), overview, presence, people,
                       person-editor, calendar, points, hours, log, accounts, system
install.sh, install.ps1      One-file installers for Linux and macOS, and for Windows
install.cmd                  Runs install.ps1 whatever the PowerShell execution policy is
install-signing.cer          The certificate install.ps1 is signed with (public half only)
tunnel.sh, tunnel.cmd        Publish through a Cloudflare Tunnel (installs cloudflared; scripts/tunnel.py)
compose.yaml                 Docker: the server plus a Cloudflare Tunnel
android/                     Native Android admin app (Java, no libraries), build.sh, release scripts
ios/                         iPhone and iPad app (SwiftUI), build.sh, screenshots.sh, strings.py
scripts/install_helper.py    Install steps both installers share (.env, self-check, HTTPS, summary)
scripts/accounts.py          List accounts, or reset a password, from the server's terminal
scripts/download_models.py   Fetch the ONNX models
scripts/fetch.py             Downloads that survive certificate problems (OS check, certifi, curl, ...)
scripts/serve.py             The launcher: runs the server, installs updates between runs
scripts/update.py            check | apply | rollback | status: updates from GitHub (CI must pass)
scripts/minifasnet.py        Turn the anti-spoofing networks' PyTorch weights into ONNX (no PyTorch)
scripts/seed_demo.py         Demo team and three weeks of visits (--lang en|zh-Hant)
scripts/check_i18n.mjs       Checks the two language catalogs against each other and the code
scripts/check_format.mjs     Checks that the pages show times in the workshop's time zone from any browser
scripts/check_tracks.mjs     Checks the kiosk's face tracks: walk-by naming, when a face is a stranger
.github/workflows/           CI (lint, tests, translations, installers), the Android APK and the iOS IPA
docs/plans/                  Ideas written down for later: a map of the workshop, sign-ins by room
tests/                 API tests run against a fake engine; integration tests use the real models
```

## Development

```bash
pip install -r requirements-dev.txt
```

```bash
pytest
```

```bash
ruff check . && ruff format --check .
```

The API tests swap in a deterministic fake engine, so they run without the models. The integration tests in
`tests/test_engine_integration.py` use the real models with OpenCV sample photos, and are skipped when the
models are not downloaded.

## Security & privacy notes

The [privacy policy](PRIVACY.md), in English and 中文, says in plain words what the system keeps,
who sees it, how long it stays and how to have it deleted; both apps link to it from Settings.
Keep it true when the system changes what it stores.

- Faces are stored as numeric embeddings plus a small face thumbnail. Both are kept only in your database.
  Thumbnails are visible only to logged-in admins.
- Every admin-panel user has their own account and role. Passwords are stored as scrypt hashes; sessions
  are signed, `SameSite=Strict`, HTTP-only cookies, `Secure` over HTTPS, and end when the password, role
  or account changes. Failed logins are throttled per client.
- **Phone QR codes** sign a phone in, so treat them like a password: each works once, for 10 minutes,
  and is stored only as a hash, and using one is throttled like a password. A student's phone holds a
  random token (hashed in the database) that reads only that student's own records (hours, visits,
  points, classes, the days they can't come, their messages), the announcements for their team, and
  how many people are in, never another student's name or records; mentors see every linked phone
  and can unlink it, and turning the student off locks it out.
- **The team website** never sees a password hash, a face or another student's records. It passes a
  sign-in on to this server over the link; when this server accepts it, the website gives the browser
  a random session token (cookie `__Host-session`, HTTP-only, 30 days) and keeps only its SHA-256 with
  the account's number and `session_version`. Every page asks this server again with those, so a
  changed password or a turned-off login ends website sessions too. Wrong passwords from the website are
  throttled here per address and username, and by the website per address. The link is a WebSocket
  this server opens, signed with the key (HMAC-SHA256 of a timestamp, used once), and switching it off
  in the admin panel ends it.
- Responses include a strict Content-Security-Policy and other hardening headers.
- **Photos and screens** held up to the camera are refused (see [Photos and screens](#photos-and-screens)),
  but no check on an ordinary camera stops everything: a large, sharp print can get through. For
  high-security doors, use an IR or depth camera. Treat this system as a sign-in book and hours counter,
  not as the lock on the machine room.
- **Backups** hold every face photo and embedding and the accounts' password hashes. Only admins can
  download or restore them. Keep the files somewhere only the people who run the system can read, and
  delete old ones you no longer need; the daily ones on the server are rotated (`FC_AUTO_BACKUP_DAYS`).
- The kiosk endpoints are open to the screen in the workshop by design (anyone at the kiosk can
  register). Keep `FC_REQUIRE_USER_APPROVAL=true` so new team members are vetted. From the internet
  (a tunnel, a proxy or a forwarded port) only paired screens can scan faces and see names, whatever
  `FC_KIOSK_ACCESS` says; set it to `paired` to require pairing on the workshop network too. `/api/kiosk/status` returns counts only.
- **Unregistered faces:** the kiosk saves the face of anyone it does not recognise when it asks "guest or
  team member?", shows them the photo, and says it is deleted after `FC_UNKNOWN_RETENTION_DAYS` days unless
  they register. Only admins can see older ones. Shorten the period if your school asks.
- **Everyone in view counts:** the kiosk recognises every face in the frame (up to `FC_KIOSK_MAX_FACES`),
  not only the person at the screen, and logs them. Mount the camera so that it sees the doorway, not the
  room, or set `FC_KIOSK_MAX_FACES=1` for one person at a time. Unrecognised faces are saved once the
  kiosk has seen them clearly for half a second, people walking past included, so every face it finds is
  on record; every stranger in a frame is saved, so a group can register from their own photos.
- The kiosk also keeps frames of registered people from its own camera (up to 100 each by default) (see *Learning from the
  kiosk camera*), stored like their registered photos and deleted with them; `FC_KIOSK_LEARNED_SAMPLES=0`
  turns this off.
- Most of the team are minors. Tell students and parents what is stored (a face embedding, a small
  thumbnail, sign-in times) and who can see it, follow the school's rules and Taiwan's Personal Data
  Protection Act, and delete people who leave the team.
- *Purge expired guests* removes visitors whose pass has ended.

## Contributing and security

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). CI runs the linters, the tests with the
real face models, the translation check and the installer checks on every pull request. Every change
to the Android app that reaches main is published as a GitHub release with the APK
([`.github/workflows/android.yml`](.github/workflows/android.yml)), and every change to the iOS app
as an `ios-v*` release with the unsigned IPA ([`.github/workflows/ios.yml`](.github/workflows/ios.yml)).

Found a security problem? Please report it privately, as described in [SECURITY.md](SECURITY.md).

## License

MIT License (Modified): the code is under the MIT License; the design, other non-code material and the
team's name, logo and photos are not covered. See [LICENSE](LICENSE). The face models are downloaded, not
included, and have their own licences:
YuNet MIT, SFace Apache-2.0, and MobileFaceNet (InsightFace) **non-commercial research only**. See
[models/README.md](models/README.md).
