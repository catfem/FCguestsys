# Plan: rooms, a map of the workshop, and hours by room

Status: an idea, not built. Written down so it can be picked up later. The first step, several
webcams per kiosk with a name and a direction each, is done (see "Several cameras" in the README).

## The idea

The kiosk records whether someone is in the workshop. With cameras inside the workshop it can also
record which room they are in. Each team sets up its own workshop in the admin panel: a map, the
rooms on it, which group each room belongs to, and where its cameras are. Nothing is specific to one
team. A team with one kiosk and no rooms sees no change.

Mentors can then see who is in each room now, and how long each person spent in each room and for
each group over the week and the season. The hours page already filters people by the subteam they
belong to. Rooms add where they actually worked: a programmer who spends the afternoon helping in the
engineering room counts there.

Example, Team 8806: a common area with the kiosk, and three team rooms (marketing, engineering,
programming), each belonging to its subteam.

## Each team sets it up

All of this is set up in the admin panel:

- **Groups.** Subteams become a list each team edits, with a name in English and in Traditional
  Chinese. Today they are fixed in code (marketing, engineering, programming); those three become the
  default list.
- **Map.** One floor plan per floor: upload a picture of the plan (PNG or JPEG) or start from a blank
  grid. A building with several floors has several plans.
- **Rooms.** Drawn on the plan as rectangles or outlines. Each has a name, a kind (common area, or a
  group's room) and the groups it belongs to. A team can have any number of rooms.
- **Cameras.** Kiosks report the webcams they use by name (the name a kiosk sends today). Each one is
  placed on the map with an arrow for the way it looks, and given a job: workshop entry, workshop exit,
  both (like the kiosk's own camera today), or "in this room".

The map is drawn with SVG in plain JavaScript, like the rest of the admin panel (no library).

## How rooms are worked out

A camera only recognises faces turned toward it. Every camera with a room puts whoever it recognises in
that room:

- You are in the room where a camera last saw you, until another camera sees you somewhere else or you
  sign out of the workshop.
- A team room needs one camera, inside, facing its door: everyone walking in faces it. Leaving isn't
  seen. The next camera that sees you (the common area's, or another room's) moves you.
- The common area's camera should face the doors of the rooms around it, so people coming out of those
  rooms walk toward it.
- Time between cameras counts toward the last room you were seen in. For hours per room and per group,
  that is close enough.
- Distance matters. Scans are 960 px wide, and a face must be at least 60 px wide
  (`FC_MIN_FACE_SIZE`). With an ordinary webcam (a 70 to 80° view), people must pass within about
  1.5 to 2 m of the camera. A wide-angle camera makes faces smaller and shortens that. Room cameras
  could send full 1920 px frames to recognise people about 3 m away, at twice the work per scan.

## Room cameras: signing in and alerts

- **Registered, allowed in, not signed in:** signed in at once. They got past the kiosk without being
  recorded. The access log names the room camera, and their hours start then.
- **Signed out in the last few minutes:** not signed back in. They may be walking out past the
  camera.
- **Not registered:** saved like the kiosk's unknown faces, and mentors and admins get an alert with
  the room and the photo. They can then register the face, or assign it to someone, as they can today.
- **Registered but not allowed in** (disabled, waiting for approval, guest pass over): logged as
  refused, as at the kiosk, and alerted too.
- A room camera never signs anyone out of the workshop. Only the kiosk and workshop exit cameras do.
- Room cameras don't add learned samples, at least at first: they see faces from farther away and at
  an angle.
- The admin panel can show an alert at once. The app checks for alerts every 15 minutes, the shortest
  interval Android allows for a background job, so a phone notification can be up to 15 minutes late.

## Which cameras

- **A USB webcam** (1080p, an ordinary 70 to 80° view). It is the cheapest, and it works with the
  kiosk page today. It needs a computer within cable reach: USB 2 cables reach 5 m, and active
  extension cables go further. If the kiosk stands in the common area, the common area's camera can be
  a second webcam on the kiosk PC (one kiosk runs up to four).
- **A small computer by a room's door**, running the kiosk page with one webcam: an old laptop, a mini
  PC, or an old Android phone or tablet. Any device other than the server itself needs the server on
  HTTPS to use its camera (the installers' `--https`), and it is paired like any kiosk screen. Nobody
  needs to look at its screen.
- **Network (IP) cameras.** These need no computer at the door: the server would read the video stream
  itself (RTSP). That is new code and more work for the server. Choose cameras that work on the local
  network without a cloud account, so video of the team stays in the workshop.
- Avoid fisheye or very wide lenses, and cameras facing a window: faces against bright light are hard
  to recognise.

## Who sees it

Mentors and admins only: the live map, room history, hours by room and room alerts. Viewer accounts,
students' phones and the kiosk's public status show nothing about rooms. Today viewers can read
everything, so rooms would be the first thing they can't.

## Data

Additive, as the schema rules require:

- `Group`: key, names (English and Traditional Chinese), order. It starts with the three subteams.
  `Person.subteam` keeps the key, so existing people and backups stay valid.
- `FloorPlan`: name, picture (optional), size.
- `Room`: floor plan, name, kind, groups, outline on the plan.
- `Camera`: kiosk screen, name, job, room, position and direction on the plan.
- `RoomEntry`: person, room, camera, time. It is kept apart from `AccessEvent`, so workshop hours, late
  nights and the 06:00 auto sign-out work exactly as they do now.
- `Person.room_id`: the room they were last seen in, cleared when they sign out.

Backups include all of these. Restoring an older backup without them still works.

## What it shows

- A live map in the admin panel: each room with how many people are in it, and their names on a tap.
  The app shows the rooms as a list, with who is in each.
- Hours: for each person, time in each room and for each group; for each room, its hours split between
  its own group and visitors. The CSV export gets the same columns.
- The access log filtered by room.

## Steps

1. Done: several webcams per kiosk, each with a name and its own direction. The camera's name is in the
   access log, the CSV export and the app.
2. Cameras on the server: kiosks report their cameras, and the admin panel lists them under each kiosk
   screen and sets each one's job there instead of in each browser.
3. Groups as an editable list.
4. Map, rooms and room cameras: floor plans, rooms and cameras placed on them; `RoomEntry`; signing in
   and alerts from room cameras; the live map.
5. Hours by room and group: the hours page, the export and the app.
6. Later, if needed: network cameras read by the server, and bigger frames for room cameras.

## Still to decide

- **How long room history is kept.** All season (hours per room need it), or a shorter time with only
  the totals kept after that.
- **Who sets up the map, rooms and groups.** Admins only, like kiosk screens and backups, or mentors
  as well.
