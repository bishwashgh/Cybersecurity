"""Tests for the new interface pages and static files.

The new interface is HTML, CSS and JavaScript served by the Flask app under
/app/. It calls the JSON API at /api/* on the same site.
"""

from pathlib import Path

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"


def test_new_interface_pages_render_with_mobile_viewport_and_skip_link(client):
    for path, text in (
        ("/app/", "Secure accounts start here."),
        ("/app/register", "Create an account"),
        ("/app/login", "Sign in"),
        ("/app/registered", "Account created"),
        ("/app/account", "Your account"),
        ("/app/change-password", "Change password"),
    ):
        response = client.get(path)
        html = response.get_data(as_text=True)
        assert response.status_code == 200, path
        assert text in html, path
        assert 'name="viewport"' in html
        assert 'class="skip-link"' in html
        assert 'id="main-content"' in html
        assert "/app/static/css/style.css" in html
        assert "X-Content-Type-Options" in response.headers
        assert "no-store" in response.headers["Cache-Control"]


def test_new_interface_links_stay_under_app(client):
    html = client.get("/app/").get_data(as_text=True)
    assert 'href="/app/register"' in html
    assert 'href="/app/login"' in html
    assert 'href="/register"' not in html
    assert 'href="/login"' not in html


def test_new_register_page_has_all_three_captcha_modes(client):
    html = client.get("/app/register").get_data(as_text=True)

    assert 'data-captcha-kind="text"' in html
    assert 'data-captcha-kind="image"' in html
    assert 'data-captcha-kind="swipe"' in html
    assert 'id="captcha-choices"' in html
    assert 'id="captcha-swipe"' in html
    assert 'id="swipe-range"' in html
    assert 'id="captcha-image"' in html
    assert "/app/static/js/register.js" in html
    assert "/app/static/js/password-strength.js" in html


def test_new_interface_static_files_are_served(client):
    for path in (
        "/app/static/css/style.css",
        "/app/static/js/api.js",
        "/app/static/js/register.js",
        "/app/static/js/login.js",
        "/app/static/js/account.js",
        "/app/static/js/change-password.js",
        "/app/static/js/password-strength.js",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]
        assert "no-store" not in response.headers.get("Cache-Control", "")


def test_new_interface_templates_have_no_inline_scripts_styles_or_handlers():
    for path in (FRONTEND_DIR / "templates").glob("*.html"):
        html = path.read_text(encoding="utf-8")
        assert "<script>" not in html, path.name
        assert "style=" not in html, path.name
        assert "onclick=" not in html, path.name
        assert "onload=" not in html, path.name


def test_new_interface_script_redirects_stay_under_app():
    checks = {
        "register.js": ('"/app/registered"', '"/registered"'),
        "login.js": ('"/app/account"', '"/account"'),
        "account.js": ('"/app/login"', '"/login"'),
        "change-password.js": ('"/app/account?changed=1"', '"/account?changed=1"'),
    }
    for name, (new_path, old_path) in checks.items():
        text = (FRONTEND_DIR / "static" / "js" / name).read_text(encoding="utf-8")
        assert new_path in text, name
        assert old_path not in text, name


def test_start_page_opens_the_new_interface(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/app/")


def test_frontend_folder_has_no_python_service():
    assert not (FRONTEND_DIR / "app.py").exists()
    assert not (FRONTEND_DIR / "wsgi.py").exists()


REACT_DIR = Path(__file__).resolve().parents[1] / "frontend-react"


def test_render_blueprint_has_database_python_and_react_services():
    text = (Path(__file__).resolve().parents[1] / "render.yaml").read_text(encoding="utf-8")

    assert "name: secure-register-db" in text
    assert "name: secure-register\n" in text
    assert "name: secure-register-frontend" in text
    assert "runtime: static" in text
    assert "rootDir: frontend-react" in text
    assert "staticPublishPath: dist" in text
    assert "key: VITE_API_URL" in text
    assert "https://secure-register-2rfv.onrender.com" in text
    assert "key: FRONTEND_ORIGIN" in text
    assert "https://secure-register-frontend.onrender.com" in text
    assert "connect-src 'self' https://*.onrender.com" in text
    assert "source: /api/*" not in text
    assert "source: /captcha/*" not in text
    assert "destination: /index.html" in text
    assert "startCommand: node server.js" not in text


def test_react_frontend_app_and_proxy_server_exist():
    for name in (
        "package.json",
        "package-lock.json",
        "vite.config.js",
        "index.html",
        "server.js",
        "src/main.jsx",
        "src/App.jsx",
        "src/components/Layout.jsx",
        "src/components/Captcha.jsx",
        "src/components/PasswordStrength.jsx",
    ):
        assert (REACT_DIR / name).is_file(), name

    pages = {path.name for path in (REACT_DIR / "src" / "pages").glob("*.jsx")}
    assert {
        "Home.jsx",
        "Register.jsx",
        "Registered.jsx",
        "Login.jsx",
        "Account.jsx",
        "ChangePassword.jsx",
        "Store.jsx",
        "Cart.jsx",
        "Orders.jsx",
    } <= pages

    server = (REACT_DIR / "server.js").read_text(encoding="utf-8")
    assert '"/api/"' in server
    assert '"/captcha/"' in server
    assert "BACKEND_URL" in server
    assert "Content-Security-Policy" in server


def test_react_register_page_has_all_three_captcha_modes():
    captcha = (REACT_DIR / "src" / "components" / "Captcha.jsx").read_text(encoding="utf-8")
    register = (REACT_DIR / "src" / "pages" / "Register.jsx").read_text(encoding="utf-8")

    assert '"text"' in captcha
    assert '"image"' in captcha
    assert '"swipe"' in captcha
    assert '"/api/captcha/new"' in captcha
    assert "apiUrl" in captcha
    assert '"/api/register"' in register
    assert "PasswordStrength" in register
    assert "Captcha" in register


def test_react_has_mfa_and_store_pages_and_calls():
    login = (REACT_DIR / "src" / "pages" / "Login.jsx").read_text(encoding="utf-8")
    account = (REACT_DIR / "src" / "pages" / "Account.jsx").read_text(encoding="utf-8")
    store = (REACT_DIR / "src" / "pages" / "Store.jsx").read_text(encoding="utf-8")
    cart = (REACT_DIR / "src" / "pages" / "Cart.jsx").read_text(encoding="utf-8")
    orders = (REACT_DIR / "src" / "pages" / "Orders.jsx").read_text(encoding="utf-8")
    app_file = (REACT_DIR / "src" / "App.jsx").read_text(encoding="utf-8")

    assert '"/api/login/mfa"' in login
    assert "Google Authenticator" in login
    assert '"/api/mfa/setup"' in account
    assert '"/api/mfa/enable"' in account
    assert '"/api/mfa/disable"' in account
    assert "qrPath" in account
    assert "recentActivity" in account
    assert '"/api/store/products"' in store
    assert '"/api/store/cart"' in store
    assert '"/api/store/checkout"' in cart
    assert '"/api/store/cart/remove"' in cart
    assert '"/api/store/orders"' in orders
    assert 'path="/store"' in app_file
    assert 'path="/cart"' in app_file
    assert 'path="/orders"' in app_file


def test_react_frontend_reads_api_address_from_env():
    api_file = (REACT_DIR / "src" / "lib" / "api.js").read_text(encoding="utf-8")
    strength = (REACT_DIR / "src" / "lib" / "passwordStrength.js").read_text(
        encoding="utf-8"
    )
    assert "import.meta.env.VITE_API_URL" in api_file
    assert 'credentials: "include"' in api_file
    assert "apiUrl(\"/api/config\")" in strength
