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

- Getting around sign-in, account roles (viewer, mentor, admin) or kiosk pairing
  (`FC_KIOSK_ACCESS=paired`)
- Reading names, faces, embeddings, hours or exports without the right account
- Session, cookie or password-handling flaws; injection; path traversal (exports, photos)
- The installers writing unsafe files or settings; the Android app trusting the wrong certificate

Known limitations, not vulnerabilities:

- **No liveness detection.** A printed photo or a phone screen may be recognised. The system is a
  sign-in book and hours counter, not a door lock; see the README.
- Running a server reachable from the internet with `FC_KIOSK_ACCESS=open` exposes the kiosk to
  anyone. The README and the server's start-up warning say to use `paired`.
- Self-signed certificates on the workshop network (`--https`) show a browser warning by design.
- Flooding the server with requests.

## Running it safely

- Give every person their own account. Use the *viewer* role for people who only need to look.
- Set `FC_SECRET_KEY` (the installers do), and use passwords of 10 characters or more.
- To reach the server from outside the workshop, prefer a Cloudflare Tunnel over port forwarding, and
  set `FC_KIOSK_ACCESS=paired` (`install.sh --public-url …` does both). See README, "Deploying".
- `data/` holds the database, the face data and the daily exports. Back it up somewhere encrypted,
  and do not commit it.
- Delete people who leave the team, and keep `FC_UNKNOWN_RETENTION_DAYS` as short as the team needs.
