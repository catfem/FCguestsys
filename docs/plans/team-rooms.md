# Plan: team rooms, and hours by room

Status: an idea, not built. Written down so it can be picked up later. The first step, several
webcams per kiosk with a name and a direction each, is done (see "Several cameras" in the README).

## The idea

The team has three subteams, marketing, engineering and programming, and each has its own room. One
camera at each room's doorway records who walks in. Mentors can then see who is in which room now, and
how long each person spent in each team's room over the week and the season.

The hours page can already filter people by the subteam they belong to. Rooms add where they actually
worked: a programmer who spends the afternoon helping in the engineering room counts there.

## One camera per room

A face camera only sees people walking toward it. So the camera goes inside the room, facing the
doorway: everyone who comes in walks toward it. People leaving show it the back of their head, so
leaving is worked out instead of seen:

- You are in a room from the moment you walk into it until you walk into another team room or sign
  out of the workshop at the kiosk.
- Walking back into the same room continues the same visit.
- Time in the corridor, the bathroom or a shared area counts toward the last room you walked into.
  For hours per team this is close enough. If the workshop has a shared main area where people spend
  real time, a camera at its doorway makes it a fourth room, which ends time in the team rooms.

Where to put it: a metre or two inside the door, at about head height, aimed at the doorway. Light the
doorway well and don't point the camera at a window (faces against bright light are hard to
recognise).

## No map needed

With three rooms, a room is a name and a subteam, and each camera is linked to one room. A 2D floor
plan with the cameras drawn on it would be a nicer picture for the live view, but the records don't
need it. A 3D model adds nothing.

## How it would work

- Each room camera runs the kiosk page on a small device near its door: an old laptop, a mini PC, or
  the kiosk PC itself with a long USB cable (plain USB 2 cables reach 5 m; active extension cables go
  further). Each device is a paired kiosk screen, as kiosks are today. Nobody needs to look at its
  screen.
- Cameras move to the server: kiosks report the cameras they use by name, and the admin panel lists
  them under each kiosk screen. There a mentor sets what each camera records: workshop entries,
  exits, both, or walking into a room.
- Data (additive, as the schema rules require):
  - `Room`: name, and the subteam it belongs to (or none, for a shared area).
  - `RoomEntry`: person, room, camera, time. Kept apart from `AccessEvent`, so workshop sign-ins,
    hours, late nights and auto sign-out work exactly as they do now.
  - `Person.room_id`: the room they last walked into, cleared when they sign out.
- A room camera never signs anyone out of the workshop. Someone it sees who isn't signed in got past
  the kiosk without being recorded: sign them in then, and log which camera saw them.
- Unknown faces at a room camera are saved like the kiosk's, so a mentor can see who it was.
- Room cameras see people from farther away and at an angle. They should not add learned samples, at
  least at first.

## What it could show

- Who is in each team room now, for mentors (in the admin panel and the app).
- Hours: for each person, time in each team's room this week and season, next to their total; for each
  room, its total hours, split between its own subteam and visitors.
- The access log filtered by room, and room columns in the CSV export.

## To decide

- **Signing in at a room camera.** Sign in someone who wasn't signed in (as above), or only note it?
- **Shared space.** Is there a common area where people spend real time? Give it a camera, or accept
  that its time counts toward the last room.
- **Hardware.** What runs each room's camera.
- **Who sees it.** Rooms record more about each student than a sign-in book does. Show room history to
  mentors only, and tell the team the rooms are recorded.

## Steps

1. Done: several webcams per kiosk, each with a name and its own direction. The camera's name is in
   the access log, the CSV export and the app.
2. Rooms and cameras on the server: set up the rooms (name, subteam); kiosks report their cameras; a
   mentor sets each camera's direction or room in the admin panel instead of in each browser.
3. Room entries: room cameras record `RoomEntry`; who is in each room now.
4. Hours by room: per person and per room on the hours page, in the export and in the app.
5. Optional: a drawn floor plan for the live view.
