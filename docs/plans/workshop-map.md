# Plan: a map of the workshop, and sign-ins by room

Status: an idea, not built. Written down so it can be picked up later. The first step, several
webcams per kiosk with a name and a direction each, is done (see "Several cameras" in the README).

## The idea

Today the kiosk answers one question: is this person in the workshop or not? With several cameras it
could also answer *where*: which room someone went into, and which they came out of. The workshop
would be drawn as a map with the cameras placed on it. Every time a camera sees someone, the server
knows which doorway they are at and which way they are going, so it can record "entered the machine
shop" or "left the programming room". Each room can count toward a group (a subteam, or an
activity such as "machine shop"), so the hours page could show hours per group as well as in total.

## 2D, not 3D

A 3D model adds nothing for this. What matters is which doorway a camera watches and which side of it
is which room. Heights, walls and furniture do not change that. A 2D floor plan does the job and
is much easier to make and keep up to date:

- An admin uploads a floor plan (a photo of a drawing, or a PNG or SVG), or draws rooms as rectangles
  on a grid.
- Rooms are shapes on the plan with a name and, optionally, a group.
- Cameras are icons placed on a doorway, with an arrow showing which way they look.
- A building with several floors gets one plan per floor, and stairs are doorways between plans.

## What a camera can tell

A face camera only sees faces, that is, people walking *toward* it. This decides the whole design:

- **One camera per direction per doorway.** A camera inside room B looking at the door sees people
  coming into B. People leaving B show it the back of their head. To record both directions at one
  doorway, use two cameras: one on each side, or one facing each way. This is the "Way in" / "Way
  out" setup the kiosk supports now.
- **The direction comes from where the camera faces.** So each camera on the map stands for one
  passage: from room A to room B. The kiosk's "Entry only" and "Exit only" are a special case of
  this, with A and B being "outside" and "workshop".
- One camera could also guess the direction from the face growing (coming closer) or shrinking. That
  is less reliable, and it fails for people who stop. Leave it for later.

## How it would work

Data (additive, as the schema rules require):

- `Zone`: name, kind (outside, workshop, room), optional group, shape on a plan.
- `Camera`: kiosk device, camera name (the name a kiosk sends today), plan position, passage
  (`from_zone` → `to_zone`).
- `AccessEvent` gains `zone_from` and `zone_to` (nullable). A sign-in is still a passage from
  "outside" to any zone inside, and a sign-out is a passage back to "outside". So hours, late nights
  and auto sign-out keep working unchanged.
- `Person` gains `zone_id` (where they were last seen), next to `is_inside`.

Cameras need to live on the server for this, not only in the kiosk's browser as they do now: the kiosk
would report its cameras by name, and an admin places each one on the map and sets its passage. Until
then, a camera's name is the link between the two.

Presence by room: the last passage seen puts a person in a room. People slip past cameras (in a
group, looking down, a door propped open), so the rules must forgive gaps. Someone seen by a camera
inside room C is in room C, whichever doorway they were last seen at. Nobody is ever signed *out of
the workshop* because of a missed room passage; only the workshop's own outer doors do that.

## What it could show

- A live map on the admin panel: rooms with how many people are in each, and names for mentors
  (counts only on any public screen, like the kiosk's status today).
- Hours per room or group on the hours page and in the export.
- The access log filtered by room.

## Things to decide first

- **Privacy.** Following students from room to room is closer to surveillance than a sign-in book
  is. Most people in the system are minors. Mentors should agree to it explicitly, and the team should
  be told. Keep room history short (for example 30 days, like unregistered faces) and visible to
  mentors only. Consider recording only the outer doors by default and turning rooms on one by one.
- **Is it worth the cameras?** Each doorway needs one or two cameras, each with a view of faces and
  good light, and every camera adds work for the server (about ten small detection requests a second
  each). A busy workshop with four doorways needs a PC-class server, not a Raspberry Pi.
- **What "group sign-in" means for the team.** Is it hours per subteam room? Attendance at a
  session held in one room? The answer decides whether a zone's group is a subteam, an activity or
  something else.

## Steps

1. Done: several webcams per kiosk, each with a name and its own direction. The camera's name is in
   the access log, the CSV export and the app.
2. Cameras on the server: kiosks report their cameras; the admin panel lists them under each kiosk
   screen, and names and directions are set there instead of in each browser.
3. Zones and a map editor: upload a plan, draw rooms, place cameras, set each camera's passage. Events
   get `zone_from`/`zone_to`; presence by room.
4. Reports: live map, hours per room or group, export columns.
