# Security policy

FCguestsys stores face embeddings, face thumbnails, names and sign-in times of a robotics team.
Most of the team are minors, so please treat anything that could expose that data as serious.

## Reporting a vulnerability

**Please do not open a public issue for a security problem.**

- Preferred: on GitHub, open the repository's **Security** tab and choose **Report a vulnerability**.
  Only the maintainers can see the report.
- If that button is not available, open an issue titled only "Security contact request", with no
  details, and a maintainer will reach out privately.

Include what is affected (endpoint, page, installer, Android app), how to reproduce it, and what an
attacker could do. We are a student team maintaining this in our spare time: we aim to reply within a
week, and will credit you in the fix unless you prefer otherwise.

## Supported versions

Only the latest `main` branch and the latest release get security fixes.

## Scope

In scope, for example:

- Getting around sign-in, account roles (viewer, mentor, admin) or kiosk pairing (required through
  a tunnel and from the internet, and everywhere with `FC_KIOSK_ACCESS=paired`)
- Reading names, faces, embeddings, hours or exports without the right account
- Session, cookie or password-handling flaws; injection; path traversal (exports, photos)
- The installers writing unsafe files or settings; the Android app trusting the wrong certificate

Known limitations, not vulnerabilities:

- **Anti-spoofing is not perfect.** The kiosk refuses most photos and phone screens held up to the
  camera, but a good print or screen can still get through. The system is a sign-in book and hours
  counter, not a door lock; see the README.
- Self-signed certificates on the workshop network (`--https`) show a browser warning by design.
- Flooding the server with requests.

## Running it safely

- Give every person their own account. Use the *viewer* role for people who only need to look.
- Set `FC_SECRET_KEY` (the installers do), and use passwords of 10 characters or more. The first
  admin's password from `.env` only works on the workshop network until it is changed.
- To reach the server from outside the workshop, prefer a Cloudflare Tunnel over port forwarding.
  Kiosks reached through a tunnel or from the internet always need pairing; `install.sh
  --public-url …` and the tunnel script also set `FC_KIOSK_ACCESS=paired`. See README, "Deploying".
- `data/` holds the database, the face data and the daily exports. Back it up somewhere encrypted,
  and do not commit it.
- Delete people who leave the team, and keep `FC_UNKNOWN_RETENTION_DAYS` as short as the team needs.
