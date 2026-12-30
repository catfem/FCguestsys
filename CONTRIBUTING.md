# Contributing

Thanks for helping with the Team 8806 workshop sign-in. Issues and pull requests are welcome, in
English or 中文.

## Set up

Requires Python 3.12+ and, for the translation check, Node.js 20+.

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements-dev.txt
```

```bash
python scripts/download_models.py
```

```bash
python scripts/seed_demo.py
```

```bash
uvicorn app.main:create_app --factory --reload
```

The demo team gives every admin page something to show. Its people have no face photos; register
yourself at the kiosk (<http://localhost:8000>) to try recognition.

## Before you open a pull request

Run what CI runs:

```bash
ruff check . && ruff format --check .
```

```bash
pytest
```

```bash
node scripts/check_i18n.mjs
node scripts/check_tracks.mjs
node scripts/check_format.mjs
```

The API tests use a fake face engine, so they run anywhere. `tests/test_engine_integration.py` uses
the real models when they are downloaded.

If you changed the pages, check them in a browser in both languages, and at phone width (about 390 px)
as well as desktop. Nothing should scroll sideways.

### If you changed install.ps1: sign it again

`install.ps1` is signed with the team's self-signed certificate (`install-signing.cer`), so it runs on
computers that only allow signed scripts. The signature covers every byte of the file, so any change
breaks it, and the *Windows installer* CI job fails until the file is signed again. Keep the file
ASCII with CRLF line endings (`.gitattributes` stores it exactly as it is).

Signing needs the team's key, `install-signing.pfx`, and its password. Maintainers keep them; they
are never committed (`.gitignore` covers `*.pfx`). Without the key, say so in your pull request and a
maintainer signs it. With the key in the project folder, on Windows (it asks for the password):

```powershell
Set-AuthenticodeSignature -FilePath install.ps1 -Certificate (Get-PfxCertificate install-signing.pfx) -HashAlgorithm SHA256
```

On Linux or macOS, with [osslsigncode](https://github.com/mtrojnar/osslsigncode) 2.8 or newer and the
password in `install-signing.pfx.pass`:

```bash
osslsigncode sign -pkcs12 install-signing.pfx -readpass install-signing.pfx.pass -h sha256 -in install.ps1 -out install.ps1.signed && mv install.ps1.signed install.ps1
```

Both replace the old signature. With osslsigncode installed, `pytest` checks the signature too, so
a change that breaks it shows up before the Windows job does. The certificate is valid until
December 2036; before then, make a new one, replace `install-signing.cer` and update its thumbprint
in the README.

## How the code is laid out

- **Backend** (`app/`): FastAPI routers in `app/api` stay thin. The rules live in `app/services`, and
  face code lives in `app/core`. Errors are `ServiceError`s with a stable `code`, which the pages
  translate.
- **Database**: SQLAlchemy models in `app/models.py`. Schema changes must be additive: new tables, or
  new nullable columns, which `upgrade_schema` adds to existing databases. There are no migrations to
  write, and no columns may be renamed or dropped.
- **Pages** (`web/`): plain HTML, CSS and JavaScript modules. No build step, no framework and no CDN,
  so the kiosk keeps working on a network without internet.
- **Text**: every string on a page goes through `t('…')`, with the same key in
  `web/assets/js/i18n/en.js` and `zh-Hant.js`. `check_i18n.mjs` fails when they differ. Every new API
  error `code` needs a translation under `errors`.
- **Roles**: a control that changes data gets `dataset: { requires: 'mentor' }` (or `'admin'`), so
  viewers don't see it. The server enforces the same rule in `app/api/deps.py`; the page only hides.
- **Android** (`android/`): Java with no libraries, built by `android/build.sh` without Gradle; Java
  warnings fail the build. Every screen is native and built in code (`ui/Ui.java`), and talks to the
  same JSON API as the admin panel through `net/Api.java`. Show API errors with `ui/Errors.java`, which
  translates the server's error `code`. Strings live in `res/values/` and `res/values-b+zh+Hant/`
  with the same names and arguments. The app is for running the workshop; the kiosk stays in a browser.

## Privacy

Never commit real people's photos, names, databases (`data/`), exports or `.env` files. Test images
are generated in code (see `tests/conftest.py`), and demo people are fictional.

## Commit messages

Write a short summary line (under about 70 characters), then say what changed and why. One topic per
pull request is easiest to review.

## License

By contributing you agree that your contribution is released under the [MIT License (Modified)](LICENSE).
