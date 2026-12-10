# Plan: one hub for the website and the workshop, with one login

Status: the first part is built, differently from the plan below; the rest is still an idea. The team's
website ([`catfem/8806web`](https://github.com/catfem/8806web), see its `docs/ROADMAP.md`) plans the same
thing from its side: one back system shared by both, one login, and login pages on the back system.

## What was built

One login for both, with the accounts **on the workshop server**, not on the hub:

- The workshop server opens one WebSocket to the website (`wss://<site>/api/hub/link`, signed with a
  key the website holds as the secret `WORKSHOP_KEY`; `app/services/website_link.py`). Nothing on the
  workshop network is opened to the internet.
- The website's Worker has a small hub (one Durable Object, `worker/hub.js` in 8806web) that relays
  sign-ins and personal pages over that link and keeps only session hashes and the member-card statuses
  people turned on. It holds no passwords, names or hours.
- Team members sign in on the website's *Team sign-in* page (`/account/`) with the same username and
  password as the app, and see what student mode shows: hours, visits, points, the calendar with
  classes and *I can't come*, announcements and messages with the mentors. Students have logins of
  their own (`AccountRole.STUDENT`), and sign in to the apps with them too.
- While the workshop server is off, the website says sign-in isn't available right now instead of
  failing: it never proxies to the workshop's tunnel, so there is no Cloudflare 530.

So the trade-off went the other way from "Why the accounts live on Cloudflare" below: signing in needs
the workshop server to be on, and in return no account data lives anywhere but the workshop. Still
open from this plan: people and member cards owned by the hub, outboxes so changes made while the
workshop is off reach it later, join codes, and the shop.

## The idea

The website (Cloudflare Worker, static pages, member cards at `m/?u=<id>`, a shop) and this system (a
PC in the workshop: kiosks, faces, sign-ins, hours, points, the app) should share people and logins,
and changes on either side should show on the other within a second or two.

A small **hub** on Cloudflare holds the accounts and the people, and the workshop server links to it:

```
 Student / mentor app                    Website (8806web, stays static)
          │                                       │
          ▼                                       ▼
 ┌─────────── Hub: Cloudflare Worker + D1 database + Durable Object ───────────┐
 │  accounts and login · people and member cards · orders · live in/out        │
 └───────────────────────────────────▲─────────────────────────────────────────┘
                                     │  one WebSocket, opened by the workshop PC
 ┌───────────────────────────────────┴─────────────────────────────────────────┐
 │  Workshop server (FCguestsys): faces · kiosks · sign-ins · hours · points   │
 └─────────────────────────────────────────────────────────────────────────────┘
```

## Why the accounts live on Cloudflare

- It is the team's own Cloudflare account, the one that already hosts the website. No new company
  (Supabase and the like are ruled out) and nothing limits what can be built.
- It is always on. Login, member cards and the shop keep working when the workshop PC is off or the
  school network is down.
- The workshop server stays where it is and keeps working without internet, as the kiosk must.
- A team this size fits Cloudflare's free plan (D1, and Durable Objects backed by SQLite).

Not on the hub, ever: face photos and the numbers computed from them. Most members are minors, and the
website never needs them. They stay on the workshop server.

## Who owns what

Two-way sync goes wrong when both sides change the same thing and nobody knows which change wins. So
each kind of data has exactly one owner. Either side can still make a change: it goes to the owner,
which saves it, numbers it and sends it out to everyone.

| Data | Owner | The other side |
| --- | --- | --- |
| Accounts, passwords, roles | Hub | The workshop server checks the hub's sign-in tokens |
| People: name, nickname, subteam, member ID, card | Hub | The workshop server keeps a copy |
| Orders | Hub | – |
| Faces, kiosks, every sign-in and sign-out | Workshop server | The hub gets in or out, and since when |
| Hours, points, classes and attendance | Workshop server | The hub gets totals for the app and the cards |
| Messages and announcements | Workshop server | Later, the hub, so they work with the PC off |

Examples:

- A student edits their card on the website: the workshop's admin panel shows the new name within a
  second.
- A mentor fixes a name in the admin panel: it goes to the hub, then to the card.
- The kiosk signs someone in: their app shows "In the workshop since 18:02", and so does their card
  if they turned that on (status on cards is opt-in per member, as the website's roadmap says).

## The link

- The **workshop PC opens a WebSocket to the hub** (a Durable Object), not the other way round: no
  open ports, no Cloudflare Tunnel needed for it, and it works behind the school's network.
- Each side keeps a numbered **outbox**. After an outage the other side asks for everything after the
  last number it has, so nothing is lost and nothing is applied twice.
- The link is authenticated with a key pair: the workshop server holds a private key, the hub its
  public key. Neither is ever in a repository.
- Later, the hub can pass a request through the same socket to the workshop server. Phones would then
  reach the workshop only through the hub, and the workshop server would not need to be on the internet
  at all. Most of the tunnel's rules (pairing forced through the tunnel, placeholder passwords,
  cross-site checks) would then matter only on the workshop network.

## Login, without a QR code from a mentor

- A student signs up in the app or on the website, with the team's join code.
- The hub suggests which workshop record is theirs, and a mentor confirms it with one tap, once per
  student. Or, with no mentor: the student links their account at the kiosk, right after it
  recognises their face.
- The app signs in with that account. The hub hands out short-lived signed tokens; the workshop server
  checks them with the hub's public key, which it keeps, so people already signed in keep working when
  the internet is down.
- Mentors sign in to the admin panel the same way. The local admin password stays, for when the
  internet is down.
- Today's QR codes keep working for phones already linked.

## Steps

1. Hub, accounts and the link: sign-up and login, the roster synced both ways (existing people matched
   once by member ID), the app signs in with an account.
2. The student app's data through the hub, so it works away from the workshop network: hours, visits,
   points, classes and attendance, announcements.
3. Website: member cards from the hub (the `m/?u=<id>` links on NFC tags stay the same), members edit
   their own card and an admin approves it, workshop status on the cards (opt-in), orders with a short
   code instead of an Instagram copy-and-paste. These are items 1 to 3 of the website's roadmap.
4. Later: the mentor app and the admin panel through the hub, so the tunnel can go.

## Still to decide

- **Domain.** A team domain, or `*.workers.dev` for now. Decide before writing NFC tags
  (`CARD_BASE` on the website).
- **Sign-in.** Username and password only, or also "Sign in with Google" if the school gives students
  Google accounts. Passkeys can come later.
- **Linking an account.** One tap by a mentor, or the student alone at the kiosk.
- **Where the hub's code lives.** Suggested: a `hub/` folder in this repository, so both ends of the
  link change together, deployed by Cloudflare's Workers Builds from that folder.
