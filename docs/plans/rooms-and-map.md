# Plan: rooms, a map of the workshop, and class attendance by team

Status: on hold (December 2026), to be looked at again later. Rooms are for checking who goes into a
specific room, not for classes: classes and attendance by team are built on the calendar instead, from
the workshop's own sign-ins (see "Classes" in the README). What this plan builds on already works:
several webcams per kiosk (see "Several cameras" in the README), a kiosk at each door (below), and paired
kiosk screens keeping their cameras on the server (steps 1 and 2).

## The idea

The kiosks record whether someone is in the workshop. Cameras pointed at rooms would also record who is
in which room: who came in, and who went out, and when. From that come two kinds of numbers:

- **Hours by room and by team:** how long each person spent in each room, and how many hours each
  team's room was used. A programmer who spends the afternoon helping in the engineering room counts
  there.
- **Class attendance by team:** for each class held in a room, who came, grouped by team, who was late
  or left early, and who from the class's teams didn't come.

Each team sets all of this up for its own workshop in the admin panel: doors, a map, rooms, which team
each room belongs to, cameras and classes. Nothing is specific to one team. A team with one kiosk and no
rooms sees no change.

Example, Team 8806: a kiosk at the front door and one at the back door, a common area, and three team
rooms (marketing, engineering, programming), each with one camera pointed at the room.

## Doors: a kiosk at each (works today)

Every kiosk is a screen of the same server, so there is nothing to sync. Someone who signs in at the
front door is "in" for the back door's kiosk at once and can sign out there. With both kiosks on "Entry
and exit", people can come in by either door and leave by either (`test_kiosks_at_two_doors_share_who_is_in`).

To add a kiosk at another door:

- Open the server's address in a browser on the second computer or tablet. A device other than the
  server needs the server on HTTPS to use its camera (the installers' `--https`).
- Pair it (System → Kiosk screens, from that browser) and name it after its door ("Back door"). A
  camera without a name of its own is recorded with the screen's name, so the access log, the export
  and the app show which door each entry and exit went through.
- Its cameras are kept on the server: chosen at the kiosk (**Cameras**) or under System → Kiosk screens
  → **Set up**, from any computer. Each kiosk shows only its own cameras.
- Each kiosk needs the workshop network to reach the server. A kiosk that can't reach it records
  nothing until it is back.

Still planned: the access log and hours page showing who uses which door.

## Each team sets it up

All of this is set up in the admin panel:

- **Groups.** Subteams become a list each team edits, with a name in English and in Traditional
  Chinese. Today they are fixed in code (marketing, engineering, programming); those three become the
  default list.
- **Map.** One floor plan per floor: upload a picture of the plan (PNG or JPEG) or start from a blank
  grid. A building with several floors has several plans.
- **Rooms.** Drawn on the plan as rectangles or outlines. Each has a name, a kind (common area, or a
  group's room) and the groups it belongs to. A team can have any number of rooms.
- **Cameras.** Paired kiosks already report their webcams, and the admin panel lists them under each
  screen with a name and what each records (step 2). Next, each one is placed on the map with an arrow
  for the way it looks, and given a job: workshop entry, workshop exit, both (a door kiosk), or a room.
- **Classes.** A class is a room, a time (once, or every week) and the groups it is for: "Programming
  class, Tuesdays 19:00 to 21:00, programming room, for programming".

The map is drawn with SVG in plain JavaScript, like the rest of the admin panel (no library).

## Room cameras: who goes in and who comes out

One camera per room, pointed at the room, records both directions:

- **In:** the first time it recognises someone, they came into the room at that time.
- **Out:** when it hasn't seen them for a while (10 minutes by default, set per room), they went out
  at the time it last saw them. If another room's camera or a kiosk sees them first, they went out
  then.
- Shorter gaps don't end a visit: someone who looks down at a bench for five minutes is still in.

So the camera must see each person's face every few minutes:

- Point it the way people face. In a classroom, that's from the front (above the screen or the
  whiteboard). In a workshop room, it's from the side most people face as they work.
- If the door is on the camera's side of the room, people leaving walk toward it. With the door's area
  marked on the camera's picture, a face that walks into that area and disappears went out at once,
  instead of after the wait.
- A room is bigger than a doorway. Scans are 960 px wide today, and a face must be at least 60 px wide
  (`FC_MIN_FACE_SIZE`), so an ordinary webcam (a 70 to 80° view) recognises people within about 1.5 to
  2 m. Room cameras should send full-size frames instead: 1920 px reaches about 3 m, and a 4K webcam
  about 6 m. They only need to scan every few seconds, not every second like a door, and they need no
  live face boxes. That keeps the work for the server in the same range as a door kiosk.
- Anti-spoofing works less well on small, distant faces. Check it with the real cameras; room cameras
  may need a lower threshold.

## Room cameras: signing in and alerts

- **Registered, allowed in, not signed in:** signed in at once. They got past the kiosk without being
  recorded. The access log names the room camera, and their hours start then.
- **Signed out in the last few minutes:** not signed back in. They may be walking out past the
  camera.
- **Not registered:** saved like the kiosk's unknown faces, and mentors and admins get an alert with
  the room and the photo. They can then register the face, or assign it to someone, as they can today.
- **Registered but not allowed in** (disabled, waiting for approval, guest pass over): logged as
  refused, as at the kiosk, and alerted too.
- Leaving a room never signs anyone out of the workshop. Only the kiosks and workshop exit cameras do.
- Room cameras don't add learned samples, at least at first: they see faces from farther away and at
  an angle.
- The admin panel can show an alert at once. The app checks for alerts every 15 minutes, the shortest
  interval Android allows for a background job, so a phone notification can be up to 15 minutes late.

## Classes and attendance by team

Moved out of this plan and built apart from rooms: classes are on the calendar, each for one or more
teams, and attendance comes from the workshop's sign-ins and sign-outs. What follows is what a room
camera could add later: attendance in the class's own room rather than in the workshop.

A class's attendance would come from its room's camera: everyone seen in the room during the class came.

- **Each class:** who came, grouped by team ("Programming class, 3 Dec: programming 9 of 12, and 2
  from engineering"); when each person came and went; who was late (after the start plus a grace
  time) or left early; and who from the class's teams didn't come.
- **The season:** each team's attendance rate for its classes, week by week; each person's rate for
  their team's classes; how often people from other teams joined.
- Shown on the admin panel's calendar and in the CSV export; the app shows each class's list.
- Without classes, the same room records still give hours by room and by team.

## Which cameras

- **A USB webcam.** It is the cheapest and works with the kiosk page today: 1080p, or 4K for a big room,
  with an ordinary 70 to 80° view. It needs a computer within cable reach. USB 2 cables reach 5 m, and
  active extension cables go further. One kiosk computer runs up to four webcams, so a room or the
  common area next to a kiosk can use a second webcam on that kiosk's computer.
- **A small computer in the room** running the kiosk page with one webcam: an old laptop, a mini PC,
  or an old Android phone or tablet. Like a second door kiosk, it needs the server on HTTPS and, through
  a tunnel, pairing. Nobody needs to look at its screen.
- **Network (IP) cameras.** These need no computer in the room: the server would read the video stream
  itself (RTSP). That is new code and more work for the server. Choose cameras that work on the local
  network without a cloud account, so video of the team stays in the workshop.
- Avoid fisheye or very wide lenses (faces come out too small), and cameras facing a window (faces
  against bright light are hard to recognise).

## Who sees it

Mentors and admins only: the live map, room history, hours by room, class attendance and room alerts.
Viewer accounts, students' phones and the kiosk's public status show nothing about rooms or classes.
Today viewers can read everything, so rooms would be the first thing they can't.

## Data

Additive, as the schema rules require:

- `Group`: key, names (English and Traditional Chinese), order. It starts with the three subteams.
  `Person.subteam` keeps the key, so existing people and backups stay valid.
- `FloorPlan`: name, picture (optional), size.
- `Room`: floor plan, name, kind, groups, outline on the plan, how long until someone unseen has left.
- `Camera`: today's `KioskCamera` (kiosk screen, webcam, name, entry/exit) gains a job, a room, a
  position and direction on the plan, and a door area on its picture.
- `RoomVisit`: person, room, came in, went out (empty while they are in), the cameras that saw them. It
  is kept apart from `AccessEvent`, so workshop hours, late nights and the 06:00 auto sign-out work
  exactly as they do now.
- `Class`: room, name, start and end, weekly or once, groups, grace time for lateness.
- `Person.room_id`: the room they are in now, cleared when they leave it or sign out.

Backups include all of these. Restoring an older backup without them still works.

## What it shows

- A live map in the admin panel: each room with how many people are in it, and their names on a tap.
  The app shows the rooms as a list, with who is in each.
- Each room's visits: who came in and went out, and when, like the access log.
- Hours: for each person, time in each room and for each group; for each room, its hours split between
  its own group and visitors.
- Class attendance, as above.
- Doors: how many people came in and went out at each door, by day.
- The CSV export gets all of these.

## Steps

1. Done: several webcams per kiosk, each with a name and its own direction; any number of door kiosks
   on one server.
2. Done: cameras on the server. Paired kiosks report their webcams; the admin panel lists them under
   each kiosk screen and sets which are used, their names and what each records. A paired screen's name
   is used when a camera has none.
3. Groups as an editable list.
4. Map, rooms and room cameras: floor plans, rooms and cameras placed on them; `RoomVisit` with in and
   out; full-size, slower scans for room cameras; signing in and alerts; the live map.
5. Classes and attendance by team: built apart from rooms, from workshop sign-ins. A room camera could
   later add attendance in the class's own room.
6. Hours by room and group: the hours page, the export and the app.
7. Later, if needed: network cameras read by the server, and the door's area on a room camera's
   picture for instant exits.

## Still to decide

- **How long until someone unseen has left a room.** 10 minutes is a guess; the real cameras will tell.
- **Late and early.** How many minutes after a class starts counts as late, and before it ends as
  leaving early.
- **Points.** Should coming to a class add points to the points ledger?
- **How long room history is kept.** All season (hours by room and attendance need it), or a shorter
  time with only the totals kept after that.
- **Who sets up the map, rooms, groups and classes.** Admins only, like kiosk screens and backups, or
  mentors as well.
