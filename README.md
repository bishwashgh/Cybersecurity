# Secure Registration Prototype

A university cybersecurity assignment prototype. It uses Python, Flask,
PostgreSQL, HTML and CSS. The project is built one feature at a time.

## Current status

**Step 1 is complete:** user registration with a username, password, confirm
password, duplicate-name rejection and a server-checked CAPTCHA.

**Step 2 is complete:** our own password strength algorithm, live feedback in
the page and server-side rejection of weak passwords.

**Step 3 is complete:** the CAPTCHA image is distorted more strongly, refresh
replaces the old token, and focused CAPTCHA tests check the image, one-time
use, expiry and refresh.

**Step 4 is complete:** passwords are hashed with Argon2id. Each password gets
a new random salt. The plain password is never stored or logged.

**Step 5 is complete:** sign-in with Argon2id checks, a temporary 15-minute
lock after 5 failed attempts, a protected account page and logout.

**Step 6 is complete:** signed-in users can change their password. The new
password must pass the strength rules and must not match the current password
or any of the last 5 passwords.

**Step 7 is complete:** security review and hardening. Forms are limited in
size, SQL uses only parameter markers, every form and the CAPTCHA refresh
carry a per-session CSRF token, session cookies use safe flags, security
headers are sent on every reply, and a password change ends other sessions.

**Step 8 is complete:** final interface polish. Error pages use the site
design, pages have a skip link, and the error messages have one clear style.

**Step 9 is complete:** email verification before account creation. The form
asks for a required email address. Brevo sends a verification link to that
email. The account is created only when the user opens the link.

## Project layout

```text
.
├── app/                     # Flask service: JSON API and database only
│   ├── __init__.py          # Flask application factory and settings
│   ├── api.py               # JSON API used by the React site
│   ├── captcha_routes.py    # CAPTCHA image files at /captcha/*
│   ├── captcha.py           # Text, image-pick and swipe-puzzle CAPTCHA
│   ├── db.py                # PostgreSQL connection and table definitions
│   ├── emails.py            # Verification email delivery through Brevo
│   ├── errors.py            # JSON replies for HTTP errors
│   ├── health.py            # /health check for Render and uptime monitors
│   ├── login_lock.py        # Failed sign-in counts and temporary locks
│   ├── mfa.py               # Google Authenticator two-factor sign-in
│   ├── password_history.py  # Recent password hashes for the reuse rule
│   ├── passwords.py         # Argon2id password hashing and checking
│   ├── password_strength.py # Own password strength algorithm
│   ├── security.py          # CSRF token helpers, CORS and security headers
│   ├── store.py             # Products, cart and orders API
│   ├── security_events.py   # Recent account activity list
│   └── validation.py        # Server-side input rules
├── frontend-react/          # React static site, the only user interface
│   ├── index.html           # Vite page shell
│   ├── package.json         # React, React Router and Vite
│   ├── vite.config.js       # Local dev proxy to the Flask service
│   ├── server.js            # Optional local preview server (not used on Render)
│   └── src/
│       ├── main.jsx         # Starts React and the router
│       ├── App.jsx          # Routes for all pages
│       ├── styles.css       # Mobile-first design
│       ├── lib/
│       │   ├── api.js           # JSON calls with the CSRF token
│       │   ├── auth.jsx         # Shared sign-in state for the React app
│       │   ├── passwordStrength.js # Live password strength rules
│       │   └── useTitle.js      # Page title helper
│       ├── components/
│       │   ├── Layout.jsx       # Header, navigation, main and footer
│       │   ├── GuestOnly.jsx    # Sends signed-in users to the profile page
│       │   ├── Captcha.jsx      # Google reCAPTCHA v3 human check
│       │   └── PasswordStrength.jsx # Strength bar and tips
│       └── pages/           # Home, Register, CheckEmail, VerifyEmail,
│                            # Registered, Login, Profile, ChangePassword,
│                            # Store, Cart, Orders
├── tests/
│   ├── conftest.py          # Test app, clean test database and API helpers
│   ├── test_register.py     # Feature 1 tests
│   ├── test_email_verification.py # Email verification tests
│   ├── test_password_strength.py # Feature 2 tests
│   ├── test_captcha.py      # Feature 3 tests (text CAPTCHA)
│   ├── test_captcha_kinds.py # Image-pick and swipe-puzzle CAPTCHA tests
│   ├── test_password_hashing.py  # Feature 4 tests
│   ├── test_login.py        # Feature 5 tests
│   ├── test_password_change.py   # Feature 6 tests
│   ├── test_security.py     # Feature 7 tests
│   ├── test_errors.py       # JSON error reply tests
│   ├── test_health.py       # Health check endpoint tests
│   ├── test_api.py          # JSON API tests
│   └── test_frontend.py     # Backend has no UI; React site file checks
├── requirements.txt
├── pytest.ini
├── render.yaml              # Render Blueprint for cloud deployment
├── runtime.txt              # Python version for Render
├── run.py                   # Local development server
├── wsgi.py                  # Production entry point for Gunicorn
└── README.md
```

## Run it locally

The project needs a PostgreSQL database. Start one with Docker for local work:

```bash
docker run -d --name secure-register-db \
  -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_DB=secure_register \
  -p 5432:5432 postgres:16
```

Use a virtual environment so the packages stay inside this project.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

The Flask service creates its tables on start. It runs on port 5000 and
serves the JSON API at `/api/*`, the CAPTCHA images at `/captcha/*` and the
health check at `/health`. It serves no HTML pages. Only the React site is
the user interface.

To run the React frontend locally, keep the Flask service running and open
a second terminal:

```bash
cd frontend-react
npm install
npm run dev
```

Open <http://127.0.0.1:5173/>. Vite forwards `/api` and `/captcha` calls to
`http://127.0.0.1:5000`, so the browser sees one site and the session cookie
works. To test the production build, run:

```bash
cd frontend-react
npm run build
PORT=3001 BACKEND_URL=http://127.0.0.1:5000 node server.js
```

Then open <http://127.0.0.1:3001/>. `server.js` is only for local preview.
On Render the frontend is a static site. It calls the Python API at
`VITE_API_URL`. The Flask service URL shows no site. API and CAPTCHA
addresses return JSON or images.

For a non-default configuration, set these environment variables:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection text. The default is `postgresql://postgres:postgres@localhost:5432/secure_register`. |
| `SECRET_KEY` | Signs session cookies and keys CAPTCHA answer hashes. Set a long random value outside local development. |
| `SESSION_COOKIE_SECURE=1` | Sends session cookies only over HTTPS. Leave it off for local HTTP. |
| `FLASK_DEBUG=1` | Turns on Flask debug mode. Use only on your own machine. |
| `BREVO_API_KEY` | API key from <https://www.brevo.com>. It sends the verification email. |
| `EMAIL_FROM` | Sender address for Brevo, such as `AegisID <no-reply@your-domain.com>`. Brevo must verify this sender address or its domain first. Do not use a free address such as `@gmail.com`: Gmail puts those messages in spam because `gmail.com` cannot be authenticated. The app replaces a free sender with `no-reply@bishwasghimire.com.np`. |
| `FRONTEND_URL` | Public address of the React site. The verification link points here. The default is `FRONTEND_ORIGIN`, or `http://localhost:5173` for local work. |
| `RECAPTCHA_SITE_KEY` | Public key of a Google reCAPTCHA v3 key from <https://www.google.com/recaptcha/admin>. |
| `RECAPTCHA_SECRET_KEY` | Secret key of the same Google reCAPTCHA v3 key. The server uses it to check the token score. |
| `ADMIN_EMAIL` | Login email for the `/admin` dashboard. |
| `ADMIN_PASSWORD` | Login password for the `/admin` dashboard. |

The local `psql` commands in the manual test scripts below use
`PGPASSWORD=postgres psql -h localhost -U postgres -d secure_register`.

## Run the automated tests

The tests need a PostgreSQL database of their own. With the Docker container
from above running, create that database once:

```bash
docker exec secure-register-db createdb -U postgres secure_register_test
```

The tests drop and rebuild the `public` schema for each test. To use a
different test database, set `TEST_DATABASE_URL`, for example
`postgresql://postgres:postgres@localhost:5432/secure_register_test`.

```bash
pytest
```

The tests use a clean PostgreSQL schema and a fixed test CAPTCHA code. The
real application always uses a random code.

## Deploy on Render

This project has a Render Blueprint file, `render.yaml`. The blueprint creates
**three** services:

| Service | Type | Purpose |
| --- | --- | --- |
| `secure-register-db` | PostgreSQL database | Stores users, CAPTCHAs, lockout counts and password history. |
| `secure-register` | Python web service | JSON API at `/api/*`, CAPTCHA images at `/captcha/*` and `/health`. It serves no HTML UI. |
| `secure-register-frontend` | Static site | React site. Serves the built files from the CDN and calls the Python API at `VITE_API_URL`. |

1. Push this folder to a GitHub repository.
2. In Render, choose **New > Blueprint** and pick the repository.
3. Check the settings and click **Apply**. Render creates all three services.
   The Python service gets `SECRET_KEY`, `SESSION_COOKIE_SECURE=1` and
   `DATABASE_URL` from the database.
4. Open the frontend service URL (`https://secure-register-frontend.onrender.com`)
   to use the site. The Python service URL (`https://secure-register-2rfv.onrender.com`)
   is the backend.

The frontend static site has these settings in `render.yaml`:

| Setting | Value | Purpose |
| --- | --- | --- |
| `runtime` | `static` | Render serves the built files from the CDN. No server process runs, so the site does not sleep. |
| `rootDir` | `frontend-react` | Folder with the React app. |
| `buildCommand` | `npm ci && npm run build` | Installs packages and builds the React files into `dist/`. |
| `staticPublishPath` | `dist` | Folder that Render publishes. |
| `VITE_API_URL` | `https://secure-register-2rfv.onrender.com` | Python API address. Vite puts this value into the built files. Change it if the Python service URL changes. |
| `routes` | `/*` to `/index.html` | Sends React Router paths such as `/register` and `/profile` to the React app. |
| `headers` | CSP and safety headers | Adds browser security headers. The CSP allows API calls and CAPTCHA images from `https://*.onrender.com`. |

The Python service answers `GET /health` with a database check. It also has
`FRONTEND_ORIGIN` set to `https://secure-register-frontend.onrender.com`.
Set `BREVO_API_KEY` and `EMAIL_FROM` on the Python service in Render to
send verification email. Set `FRONTEND_URL` to the public frontend address
so the link opens the React site. `render.yaml` prompts for the Brevo key
and sender when you create the Blueprint.

A static site has no server to proxy API calls. The browser calls the Python
API directly at `VITE_API_URL`, so the call is cross-origin. The Python
service allows CORS from `FRONTEND_ORIGIN` only, and it sends the session
cookie with `SameSite=None` and `Secure` so the browser accepts it over
HTTPS. POST calls still need the `X-CSRF-Token` header. Change `VITE_API_URL`
on the frontend and `FRONTEND_ORIGIN` on the Python service when either URL
changes.

The Python web service uses Gunicorn with one worker and four threads and
loads `wsgi:app` from `wsgi.py`. The static site build uses the Node version
in `render.yaml` (`NODE_VERSION`, 22.14.0).

If the site shows an error:

1. Open the frontend site (`https://secure-register-frontend.onrender.com/`).
   If the page loads, the static site is fine. Static sites do not need a
   health check and do not sleep.
2. Open the Python `/health` (`https://secure-register-2rfv.onrender.com/health`).
   `200` means the Python service and database are fine. `503` with
   `"database": "down"` means the service cannot reach PostgreSQL. Open the
   service in Render, check the **Logs** for `Health check database error`,
   and check that the database service still exists. A free Render PostgreSQL
   database is deleted after its expiry date.
3. If a form says "The server is not available", the frontend cannot reach
   the Python service. Check that `VITE_API_URL` on the static site is the
   Python service URL, such as `https://secure-register-2rfv.onrender.com`,
   with `https://` and no path. Then check that `FRONTEND_ORIGIN` on the
   Python service is the exact frontend URL, such as
   `https://secure-register-frontend.onrender.com`. Change `VITE_API_URL`
   requires a new static site deploy, because Vite writes it into the built
   files.
4. If a page shows a blank screen, open the browser console. Check that the
   build command finished and that Render shows the `npm run build` output in
   the **Logs**.

Render runs the start command in bash. Do not write `app:create_app()` in the
start command: bash reads the brackets as a syntax error.

The blueprint uses the free plans for the demo. Render deletes a free
PostgreSQL database after a set time, and a free web service sleeps after 15
minutes with no visits. For a database that stays, change the database
`plan` in `render.yaml` to a paid plan such as `basic-256mb` and apply again.
Check the current Render plans and prices.

The `runtime.txt` file sets Python 3.13.7. If Render does not offer that
version, change the value in `render.yaml` to a version that Render lists.

### Keep the Python web service awake

A static site does not sleep. Only the free Python web service sleeps, after
15 minutes with no visits. It has a public health check at `GET /health`.
The check needs no login and no CSRF token, and it sets no cookie.

| Service | Health URL | Reply |
| --- | --- | --- |
| `secure-register` | `https://secure-register-2rfv.onrender.com/health` | Runs `SELECT 1` on the database. Returns `200` with `{"status": "ok", "database": "ok"}`, or `503` when the database is down. |

To stop the sleep, make a free monitor at UptimeRobot:

1. Create an account at <https://uptimerobot.com>.
2. Click **Add New Monitor**.
3. Set **Monitor Type** to `HTTP(s)`.
4. Set **Friendly Name** to `secure-register`.
5. Set **URL** to `https://secure-register-2rfv.onrender.com/health`.
   Use your own Python service URL if the name is different.
6. Set **Monitoring Interval** to 5 minutes, then click **Create Monitor**.

Render sleeps after 15 minutes, so a visit every 5 minutes keeps the Python
service awake. UptimeRobot must stay active for this to work. A free Render
PostgreSQL database still has its own expiry date.

## What Step 1 does

1. **Registration form:** username, password, confirm password and CAPTCHA.
2. **Server-side input rules:** username is 3 to 20 letters, numbers or
   underscores. Password is 8 to 128 characters. Both passwords must match.
3. **Duplicate usernames:** checked without case sensitivity, so `Alice` and
   `alice` are the same name. A database `UNIQUE` constraint also stops races.
4. **Human check:** the registration page offers three CAPTCHA types, all made
   on the server with Pillow:
   - **Text code:** a distorted 6-character image. The user types the code.
   - **Pick image:** a 2x2 grid with cells A to D and four shapes. The user
     picks the cell that shows the shape named in the prompt.
   - **Swipe puzzle:** a picture with a dark hole and a separate piece. The
     user drags a slider until the piece fills the hole. The server accepts a
     position within 6 pixels of the target, so a human can finish by eye.
   For all three types, the answer is never in the page, JSON or cookie.    The server stores a keyed hash and checks the answer. A token works once, wrong
   guesses use it up, and it expires after 3 minutes. Each token is also tied to
   the browser session that asked for it, so another session cannot use it. The
   **New challenge** button replaces it with a fresh challenge of the same type.
5. **Safe storage:** the database stores a password hash, not the plain
   password. Since Step 4 the hash is Argon2id. No password is written to logs.
6. **Basic protections already in place:** parameter markers for all SQL,
   CSRF tokens on every form, and `HttpOnly` / `SameSite=Lax` session cookies.

## What Step 2 does

1. **Own strength algorithm** (`app/password_strength.py`):
   - **Length:** 8 to 11 characters get 1 point, 12 to 15 get 2, 16 or more get 3.
   - **Variety:** 1 point each for lowercase, uppercase, numbers and symbols.
   - **Common passwords:** checked against a short list. Simple swaps such as
     `P@ssw0rd` and added digits such as `password123` are caught too.
   - **Repeated characters:** `aaa` and similar runs are blocked.
   - **Sequences:** `abc`, `123`, `cba` and `321` are blocked.
   - **Username inside the password:** blocked, without case sensitivity.
   - Score 0 to 7. Weak is 0 to 3 or any blocker. Medium is 4 to 5. Strong is 6 to 7.
2. **Live feedback:** the page shows a bar, Weak / Medium / Strong, and short
   tips while the user types. The user name is rechecked when it changes.
   The browser gets the same common-password list from the page.
3. **Server check:** the server runs the same rules on submit and rejects weak
   passwords with a clear reason. The browser script is only for help; changing
   it cannot bypass the server check.

## What Step 3 does

1. **Distorted image** (`app/captcha.py`): the code sits on a soft gradient
   with dense dots. Each of the six characters gets a random size, a turn of up
   to 31 degrees, a small slant, a side shift and a vertical offset. Curved
   waves and small arcs cross the text, and the picture shapes are turned a
   little too. The alphabet leaves out `0`, `O`, `1`, `I` and `L`.
2. **Server-side storage:** only a keyed HMAC-SHA256 hash of `token:answer` is
   stored. The key is `SECRET_KEY`. The database has no plain answer. The page,
   the JSON reply and the cookies never contain the answer. Every challenge is
   also tied to the session that asked for it, so a copied token from another
   browser fails and is used up. The swipe puzzle accepts 4 pixels around the
   target, so a random position is less likely to pass.
3. **One-time check:** the check removes the token before it compares the
   answer. A wrong answer uses up the token. Two requests cannot both use the
   same token.
4. **Expiry:** a token lasts 180 seconds. An expired image returns 404. Expired
   rows are removed when a new CAPTCHA is made.
5. **Refresh:** the **New code** button sends the current token with the CSRF
   header. The server creates a new image and removes the old token in one
   transaction. A failed refresh keeps the old token. Typed form values stay.
6. **Input checks:** tokens are limited to 128 characters and answers to 32.
   Unknown, expired and used tokens all fail with the same message.

## What Step 4 does

1. **Argon2id hashing** (`app/passwords.py`): the registration route sends the
   plain password to `hash_password()`. It returns an Argon2id hash string.
   The hash is slow and uses memory on purpose, so guessing is costly.
2. **Random salt for each password:** the library makes a new random salt for
   every call. Two users with the same password get different hashes. The salt
   and the settings are stored inside the hash string, so no extra columns
   are needed.
3. **Settings:** 64 MiB of memory, 3 passes, 4 lanes, a 32-byte hash and a
   16-byte salt. The stored string starts with `$argon2id$v=19$` and records
   these values, for example `m=65536,t=3,p=4`.
4. **Checking a password:** `verify_password()` reads the settings from the
   stored string, hashes the typed password with the same salt and compares
   the results in constant time. A wrong password or a bad stored hash
   returns `False` without an error.
5. **No plain text in storage or logs:** validation runs before hashing, so an
   empty or oversized password never reaches the hash step. Passwords are not
   written to the database, the page, the session or the logs.
6. **Ready for login:** `needs_rehash()` reports when an old hash uses weaker
   settings. The sign-in flow uses it to upgrade a hash after a correct login.
   The temporary Werkzeug scrypt hashes from Steps 1-3 are not accepted.

## What Step 5 does

1. **Sign-in page** (`/login`): username, password and a CSRF token. Empty
   fields get separate, clear messages. A wrong password, an unknown username
   and a username with a bad format all get the same message: “Incorrect
   username or password.” The typed password is never sent back or logged.
2. **Password check and timing:** the username is trimmed and matched without
   case sensitivity. The password is checked with Argon2id. For an unknown
   username the route checks a dummy Argon2id hash, so the reply time does not
   show whether the account exists. A correct sign-in also upgrades an old
   Argon2id hash when its settings are weaker than the current ones.
3. **Failed-attempt counter** (`app/login_lock.py`): the `login_attempts`
   table stores a count and a lock end time for each normalized username.
   Unknown usernames are counted in the same way. After 5 failed attempts the
   username is locked for 15 minutes. A locked request gets HTTP 429 and the
   message “Too many failed attempts. Try again in … minutes.” with a
   `Retry-After` header.
4. **During and after a lock:** even the correct password is rejected while
   the lock is active. Extra tries do not extend the lock. After it expires,
   the next wrong password starts a fresh count at 1. A correct sign-in
   removes the counter row.
5. **Session:** a correct sign-in clears the old session first, then stores
   `user_id` and `username`. This stops an attacker from reusing a session
   value from before sign-in. The session lasts 30 minutes.
6. **Profile and logout:** `/profile` is only for signed-in users; guests are
   sent to `/login`. The navigation bar changes when signed in: the sign-in
   and create-account links are hidden, and the profile link and sign-out
   button appear. Signed-in users who open `/login` or `/register` return to
   `/profile`. Logout is a POST call with a CSRF token. It clears the session
   and returns to `/login`.
7. **Limits:** the lock is per username, not per IP address. An attacker can
   still try 5 passwords per 15 minutes for each username, and can lock a
   known username on purpose. IP rate limiting and a CAPTCHA on sign-in are
   not in this prototype. See Notes and limits.

## What Step 6 does

1. **Change password page** (`/change-password`): only for signed-in
   users. It asks for the current password, a new password and the new
   password again, with a CSRF token. Passwords are never sent back or logged.
2. **Server checks:** the new password uses the Step 2 length and strength
   rules, including the username check. The two new passwords must match. The
   server then checks the current password with Argon2id. The form stays on
   the page with clear messages when a check fails, and nothing is saved.
3. **Recent-password history** (`app/password_history.py`): the
   `password_history` table stores Argon2id hashes only. Each user keeps at
   most 5 rows, newest first. Registration adds the first hash. Accounts made
   before Step 6 get their current hash added when the app starts. The current
   password counts as one of the 5.
4. **Reuse rule:** the new password is checked against every recent hash with
   `verify_password()`. If it matches, the page says “Choose a password you
   have not used in your last 5 passwords.” The current password is always
   included, even for an older account with no history rows.
5. **Saving:** the new Argon2id hash goes into `users.password_hash` and
   `password_history` in one commit. The old hash stays in the history. After
   5 different passwords, the oldest row is removed, so a password that is no
   longer in the stored 5 can be used again. The current session stays signed
   in, and other sessions for that user end.
6. **Live feedback:** the new password field shows the same strength bar and
   tips as registration. The browser gets the common-password list from the
   page. The server still runs the full check.

## Manual test script for Step 1

1. Start the app and open `/register`. Check that the page fits a narrow phone
   screen and that the labels and hints are readable.
2. Submit with empty fields. The page should mark each problem and show a new
   CAPTCHA. Passwords must be empty again.
3. Enter `ab` as the username. The page should say the username needs at least
   3 characters.
4. Enter a valid username and two different passwords. The page should say the
   passwords do not match.
5. Enter the wrong CAPTCHA code. The page should reject it and show a new
   image. The old code should not work again.
6. Create an account with a correct code. The success page should appear.
7. Open a new `/register` page and try the same username with different upper
   and lower case letters. The page should say the username is already taken.
8. Select **New code** a few times. Only the image should change; typed values
   should stay.
9. Leave a page open for more than 3 minutes, then submit. The page should say
   the CAPTCHA expired and show a new one.

## Manual test script for Step 2

1. Open `/register` and type `password123`. The bar should be red and say Weak,
   with a tip about common passwords.
2. Type `Sunflower9` with username `alice`. The bar should say Medium and show
   tips about length and symbols.
3. Type `Correct-Horse-42`. The bar should say Strong and show no tips.
4. Type `Aaa1!bbb`, then `Abcdefg1!`. Both should show Weak with a tip about
   repeated characters or sequences.
5. Type username `alice` and password `Alice-Str0ng-2026!`. The page should say
   Weak and tip about the username. Change the username to `bob` and the same
   password should become Strong.
6. Bypass the browser script (for example, disable JavaScript) and submit
   `password123`. The server should reject it and show a clear error.

## Manual test script for Step 3

1. Open `/register` and look at the image. The six characters should be
   readable, but turned and crossed by lines. Select **New code** a few times
   to see different images.
2. Type a username and password, then select **New code**. The typed values
   should stay, the image should change and the answer box should be empty.
3. Use the browser developer tools to inspect the page source, the
   `/captcha/new` reply, the cookies and the image address. The CAPTCHA
   answer must not appear in any of them.
4. Read a code, select **New code**, then type the old code and submit. The
   page should reject it as wrong or has expired.
5. Read a code, type it and submit with a username that is too short. The
   page should show a new image. Type the old code again with a valid form.
   It should be rejected, because the old token was already used.
6. Submit a correct code with a valid form. Then use the browser Back button
   and submit the same code again. It should be rejected.
7. Leave the page open for more than 3 minutes, then submit the code. It
   should be rejected as expired.
8. Type the code with lowercase letters and a space in the middle. It should
   still work.

## Manual test script for Step 4

1. Start the app with the PostgreSQL database and create a new account. Old
   SQLite files from Steps 1-3 are not used any more.
2. Look at the stored row with this command:

   ```bash
   PGPASSWORD=postgres psql -h localhost -U postgres -d secure_register -c "SELECT username, password_hash FROM users;"
   ```

   The hash should start with `$argon2id$v=19$m=65536,t=3,p=4$`. It must not
   contain your plain password.
3. Create a second account with the same password. Its hash should be
   different from the first hash, because each hash uses a new random salt.
4. Create two accounts with different passwords. Check that both rows start
   with `$argon2id$` and look random after the settings part.
5. Run `pytest`. The Feature 4 tests should pass. They check the hash format,
   the salt, wrong passwords, bad stored hashes and that registration stores
   an Argon2id hash.
6. Watch the app output while you create an account. The plain password must
   not appear in the output.

## Manual test script for Step 5

1. Start the app and create an account, or use an existing one. Open `/login`.
   Check that the page fits a narrow phone screen and has a link to create an
   account.
2. Submit with empty fields. The page should show “Enter your username.” and
   “Enter your password.”
3. Type your username with different upper and lower case letters and the
   correct password. You should reach the account page. The top bar should
   show “My account” and “Log out”.
4. Select **Log out**. You should return to `/login` with a sign-out message.
   Open `/profile` directly. It should send you back to `/login`.
5. Try a wrong password for your username. The page should say “Incorrect
   username or password.” Repeat 4 more times (5 wrong tries in total). The
   fifth try should show “Too many failed attempts. Try again in 15 minutes.”
   and a status code of 429 in the browser developer tools.
6. Try the correct password now. It should still be rejected with the lock
   message. Run the command below to end the lock early, then sign in again.
   It should work.

   ```bash
   PGPASSWORD=postgres psql -h localhost -U postgres -d secure_register -c "UPDATE login_attempts SET locked_until = extract(epoch from now()) - 1;"
   ```

7. Check the `login_attempts` table with the command below. It must contain
   only a username, a count and a lock time. It must not contain a password.

   ```bash
   PGPASSWORD=postgres psql -h localhost -U postgres -d secure_register -c "SELECT * FROM login_attempts;"
   ```

8. Sign in, then try `/login` or `/register` again. It should send you to `/profile`.
9. Run `pytest`. The Feature 5 tests should pass.

## Manual test script for Step 6

1. Sign in and open `/profile`. Select **Change password**.
2. Submit with all fields empty. The page should show messages for all three
   fields.
3. Type the wrong current password and a strong new password. The page should
   say “Your current password is not correct.” The typed passwords must be
   empty again.
4. Type the correct current password and `password123` as the new password.
   The bar should show Weak with tips. Submit and check that the server also
   rejects it with a clear reason.
5. Use two different new passwords. The page should say “The passwords do not
   match.”
6. Change to a strong new password, for example `Silver-River-84`. The account
   page should show the success message. Log out. The old password should fail
   and the new password should work.
7. Open **Change password** again and try to change back to the old password.
   The page should reject it with the last-5 message.
8. Change the password 4 more times to different strong passwords. Try the
   passwords from those last 5 changes. All of them should be refused. A
   password older than those 5 should be accepted.
9. Check the history table with the command below. It must show at most 5 rows
   per user and only Argon2id hashes, never plain passwords.

   ```bash
   PGPASSWORD=postgres psql -h localhost -U postgres -d secure_register -c "SELECT user_id, COUNT(*) FROM password_history GROUP BY user_id;" -c "SELECT password_hash FROM password_history ORDER BY id DESC LIMIT 5;"
   ```

10. Run `pytest`. The Feature 6 tests should pass.

## What Step 7 does

1. **Request limits** (`app/__init__.py`): a request body can be at most
   16 KiB (16 * 1024 bytes). A form can have at most 20 parts, and each field
   can be at most 16 KiB. Too much data gets HTTP 413. The change-password
   form also refuses a current password longer than 128 characters before
   hashing, so an attacker cannot force a slow hash on a huge value.
2. **SQL safety:** every query uses `?` markers and passes values as data,
   never as SQL text. The only fixed SQL text in `app/db.py` is the table
   names and the column add for older databases. The CAPTCHA image route
   looks up the token with a parameter marker. Tests send SQL text as a
   token and check that it returns 404.
3. **CSRF protection** (`app/security.py`): each session has a random CSRF
   token. Every form has a hidden `csrf_token` field, and the CAPTCHA refresh
   sends the token in the `X-CSRF-Token` header. The server compares tokens
   with a constant-time check. A wrong or missing token gets HTTP 400. Login
   and logout clear the session, so the next page gets a new token.
4. **Secure session cookies:** the cookie name is `secure_register_session`,
   with `HttpOnly`, `SameSite=Lax`, `Path=/` and a 30-minute lifetime. When
   `SESSION_COOKIE_SECURE=1`, the cookie gets the `Secure` flag and replies
   also send `Strict-Transport-Security`. The cookie is signed but not
   secret, so it holds only `user_id`, `username`, `session_version` and the
   CSRF token, never a password or password hash.
5. **Other sessions end after a password change:** the `users` table has a
   `session_version` number. A sign-in stores the current number in the
   session, and each signed-in request checks it. A password change adds 1 in
   the same UPDATE as the new hash. The current session gets the new number.
   Other sessions still hold the old number and are sent to `/login`.
   Older databases get the column added on start.
6. **Security headers** (`app/security.py`): every reply, including error
   replies, sends:
   - `Content-Security-Policy`: scripts, styles and images can load only from
     the same origin; no inline script or style, no plugins, no framing by
     other sites.
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: no-referrer`
   - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
   - `Cache-Control: no-store` on pages, so the browser cache does not keep
     private pages.
7. **No inline styles:** the strength bar now gets its width and colour from
   CSS rules and a `data-level` attribute. This keeps the strict CSP with no
   `unsafe-inline`.
8. **Input rules shared:** the CAPTCHA, login and change-password routes keep
   the Step 1-6 checks. Tests cover old users tables, oversized current
   passwords and stale session versions.

## Manual test script for Step 7

1. Start the app and open `/login`. Open the browser developer tools, then the
   Network tab, and reload. Select the page reply and check the response
   headers. You should see `Content-Security-Policy`, `X-Content-Type-Options`,
   `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` and
   `Cache-Control: no-store`.
2. Look at the reply for `/static/css/style.css`. It should also have the
   security headers, but not `Cache-Control: no-store`.
3. Open `/no-such-page`. The 404 page should still have the security headers.
4. Check the `Set-Cookie` header on the first reply. The cookie name should be
   `secure_register_session`, with `HttpOnly`, `SameSite=Lax` and `Path=/`.
   `Secure` should be absent because you use local HTTP.
5. Stop the app and start it again with `SESSION_COOKIE_SECURE=1 python run.py`.
   Load `/login` over HTTP. The cookie should now have `Secure` and the reply
   should have `Strict-Transport-Security`. If the browser then drops the
   cookie on plain HTTP, that is expected. Start again without the variable
   for normal local use.
6. Remove the hidden `csrf_token` field with the developer tools on `/login`,
   type a valid username and password and submit. The page should return
   HTTP 400 with an expired-session message and not sign you in.
7. Open `/register` and add many extra input fields with the developer tools.
   Submit. The server should return HTTP 413.
8. Sign in in two different browsers or windows (two sessions). In the first
   window, change the password. Reload `/profile` in the second window. It
   should send you to `/login`.
9. Sign in, then select **Log out**. Use the browser Back button and try to
   submit a form with the old page. It should return HTTP 400.
10. Run `pytest`. The Feature 7 tests and all older tests should pass.

## What Step 8 does

1. **JSON error replies** (`app/errors.py`): HTTP 400, 404, 405, 413, 429 and
   500 errors return a short JSON body with an `error` message. A specific
   message from a route is kept. Internal error details are not shown. The
   React site shows these messages in its own layout.
2. **Skip link:** every React page starts with a hidden **Skip to main
   content** link. It appears when a keyboard user presses Tab, so they can
   move past the top bar. The main area has `id="main-content"` for the link.
3. **Error-message review:** form messages say what is wrong and what to do
   next. Messages for a field stay next to that field, and messages for the
   whole form sit at the top of the form. Field errors are linked with
   `aria-describedby` and marked with `aria-invalid`.
4. **Small layout checks:** all pages use the mobile viewport setting. Buttons,
   links and fields keep a minimum touch height of 44 pixels. The header and
   form pages use the same width and spacing.

## Manual test script for Step 8

1. Open `/no-such-page`. You should see a styled **Page not found** page with
   the site header, one clear message and a **Go to the start page** button.
   Select the button. It should open the right page for your sign-in state.
2. Submit a sign-in form with a missing or wrong CSRF token. You should see a
   styled **Bad request** page with the session message.
3. Send a form that is too large, for example with the browser developer tools
   or with `curl`. You should see a styled **Form too large** page.
4. Open `/register` on a narrow phone screen. Check that the form, the CAPTCHA
   image, the strength bar and the buttons fit the screen.
5. Press Tab from the top of a page. The **Skip to main content** link should
   appear first. Press Enter. The focus should move to the main area.
6. Read the messages on purpose: empty fields, a short username, a weak
   password, a wrong CAPTCHA, a duplicate username, a wrong current password
   and a reused password. Each message should say what is wrong in plain
   words.
7. Run `pytest`. The Feature 8 tests and all older tests should pass.

## What Step 9 does

1. **Required email field:** the create-account page asks for a username, an
   email address, a password and a confirmation. The server checks the email
   format. A username or email used by a fully created account is rejected.
   A pending registration that was not verified yet can be started again, and
   the new pending row replaces the old one. The `users` table keeps the email
   and a lowercase copy for case-insensitive checks.
2. **Pending registration:** `POST /api/register` does not create a user row.
   It stores the pending username, email and Argon2id password hash in
   `email_verifications`, plus a keyed hash of a random token. The token works
   for 24 hours. The plain token is only in the email link.
3. **Brevo email:** `app/emails.py` calls the Brevo HTTPS API to send the
   link `FRONTEND_URL/verify-email?token=...`. If the send fails, the pending
   row is removed and the API returns an error. The user can try again.
4. **Verify page:** opening the link loads the React verification page. It
   sends the token to `POST /api/verify-email`. For a valid, unused token the
   server creates the user, saves the first password history row, deletes the
   pending row and returns HTTP 201. A wrong, used or expired link creates no
   account.
5. **Resend link:** the check-email page can ask for a new link through
   `POST /api/resend-verification`. It is rate-limited, replaces the old token
   and gives the same reply for a known or unknown email address.
6. **Local setup:** make a Brevo account, authenticate your domain and its
   DKIM and DMARC records, then set `BREVO_API_KEY` and `EMAIL_FROM` to an
   address on that domain before you start the Flask service. Do not use a
   Gmail address: Gmail puts mail from a `@gmail.com` sender in spam when
   Brevo sends it.

## Manual test script for Step 9

1. Set `BREVO_API_KEY` and `EMAIL_FROM`, start the backend and the React
   site, then open `/register`.
2. Try to submit without an email address or with a bad address. The page
   should show an email error and no email should be sent.
3. Register with a real Gmail address or another email address. Open
   `/check-email`. Check that no account exists yet in the database.
4. Open the link in the email. The verify page should say **Account created**.
   Now the `users` row exists and the pending row is gone.
5. Open the same link again. It should fail because the token is single use.
6. Register again and select **Resend email** on `/check-email`. The old link
   should stop working and the new link should create the account.
7. Run `pytest`. The Step 9 tests and all older tests should pass.

## Notes and limits

- This is a teaching prototype, not a production system.
- Passwords are checked against the 5 stored hashes, which include the current
  password. A password that has dropped out of the stored 5 can be used again.
- The change form checks the current password but does not use the sign-in
  lock counter. Guessing the current password through this form is not
  rate-limited.
- A password change ends other sessions through `session_version`. The
  prototype still has no server-side list of sessions, so a signed-in session
  lasts up to 30 minutes unless the user logs out.
- The prototype lets a user change a password at any time. It does not force
  a change after a set number of days. A change-frequency rule is a policy
  choice to record in the report.
- Accounts made before Step 4 used the temporary Werkzeug scrypt hash and are
  not accepted by the Argon2id checker. Delete those rows or create a new
  database. No migration is needed for this prototype.
- Failed sign-in counters are kept per username, not per IP address. An
  attacker can lock a known username for 15 minutes on purpose. IP rate
  limiting is not in this prototype.
- Rows in `login_attempts` for usernames that are never used again stay in
     the table until the next try for that name. A cleanup job is not in this
   prototype.
- The Argon2id settings are chosen for a local prototype. Check the time and
  memory use on the target machine before changing them.
- The common-password list is short and for teaching. A real system uses a
  much larger leaked-password list.
- The browser and server rules are written twice, in Python and JavaScript.
  They must be kept in step when the rules change. The server is the authority.
- CAPTCHA requests are not rate-limited. The form part limit and body limit
  still apply to them. Rate limiting is not in this prototype.
- CAPTCHA tokens are not tied to a session. A token and its answer can be used
  by any client until the token expires. Session binding and rate limiting are
  not in this prototype.
- The `Content-Security-Policy` forbids inline scripts and styles. If a new
  inline script or style is added later, it must move into a file under
  `frontend-react/` first.
- The CAPTCHA font is loaded from a common system path. If none exists, Pillow's
  built-in font is used. For a portable submission, a font file can be bundled
  later.
