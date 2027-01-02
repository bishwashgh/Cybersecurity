"""Tests that the backend serves no interface and the React site exists.

The backend is a JSON API only. The user interface is the separate React
site in ``frontend-react/``.
"""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
REACT_DIR = ROOT_DIR / "frontend-react"


def test_backend_has_no_html_ui_routes(client):
    for method, path in (
        ("GET", "/"),
        ("GET", "/app/"),
        ("GET", "/app/register"),
        ("GET", "/app/login"),
        ("GET", "/register"),
        ("GET", "/login"),
        ("GET", "/registered"),
        ("GET", "/account"),
        ("GET", "/account/change-password"),
        ("GET", "/static/css/style.css"),
        ("POST", "/register"),
        ("POST", "/login"),
        ("POST", "/logout"),
        ("POST", "/captcha/new"),
    ):
        response = client.open(path, method=method)
        assert response.status_code == 404, (method, path)
        assert response.mimetype == "application/json", (method, path)


def test_backend_keeps_api_health_and_captcha_images(client):
    assert client.get("/api/csrf").status_code == 200
    assert client.get("/api/config").status_code == 200
    assert client.get("/health").status_code == 200


def test_backend_has_no_frontend_folders():
    for folder in (
        ROOT_DIR / "frontend",
        ROOT_DIR / "app" / "templates",
        ROOT_DIR / "app" / "static",
    ):
        assert not folder.exists(), folder


def test_render_blueprint_has_database_python_and_react_services():
    text = (ROOT_DIR / "render.yaml").read_text(encoding="utf-8")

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
        "public/aegisid-logo.png",
        "public/aegisid-mark.png",
    ):
        assert (REACT_DIR / name).is_file(), name

    pages = {path.name for path in (REACT_DIR / "src" / "pages").glob("*.jsx")}
    assert {
        "Home.jsx",
        "Register.jsx",
        "Registered.jsx",
        "CheckEmail.jsx",
        "VerifyEmail.jsx",
        "Login.jsx",
        "Profile.jsx",
        "ChangePassword.jsx",
        "Store.jsx",
        "Cart.jsx",
        "Orders.jsx",
    } <= pages

    server = (REACT_DIR / "server.js").read_text(encoding="utf-8")
    assert '\"/api/\"' in server
    assert '\"/captcha/\"' in server
    assert "BACKEND_URL" in server
    assert "Content-Security-Policy" in server

    layout = (REACT_DIR / "src" / "components" / "Layout.jsx").read_text(
        encoding="utf-8"
    )
    profile = (REACT_DIR / "src" / "pages" / "Profile.jsx").read_text(
        encoding="utf-8"
    )
    assert "/aegisid-logo.png" in layout
    assert "/aegisid-mark.png" in profile


def test_react_register_page_uses_google_recaptcha():
    captcha = (REACT_DIR / "src" / "components" / "Captcha.jsx").read_text(encoding="utf-8")
    register = (REACT_DIR / "src" / "pages" / "Register.jsx").read_text(encoding="utf-8")

    assert "google.com/recaptcha/api.js" in captcha
    assert "recaptchaSiteKey" in captcha
    assert "api.js?render=" in captcha
    assert "grecaptcha.execute" in captcha
    assert "grecaptcha.render" not in captcha
    assert "action: ACTION" in captcha
    assert '\"/api/captcha/new\"' not in captcha
    assert '\"/api/register\"' in register
    assert "PasswordStrength" in register
    assert "Captcha" in register
    assert "captcha_token" in register
    assert "placeholder=" not in register
    assert "blockAutofill" in register
    assert 'id="email"' in register
    assert "/check-email" in register
    check_email = (REACT_DIR / "src" / "pages" / "CheckEmail.jsx").read_text(
        encoding="utf-8"
    )
    verify_email = (REACT_DIR / "src" / "pages" / "VerifyEmail.jsx").read_text(
        encoding="utf-8"
    )
    assert "/api/resend-verification" in check_email
    assert "/api/verify-email" in verify_email
    assert "You are verified" in check_email
    assert "aegis_email_verified" in check_email
    assert "aegis_email_verified" in verify_email


def test_react_has_mfa_and_store_pages_and_calls():
    login = (REACT_DIR / "src" / "pages" / "Login.jsx").read_text(encoding="utf-8")
    profile = (REACT_DIR / "src" / "pages" / "Profile.jsx").read_text(encoding="utf-8")
    store = (REACT_DIR / "src" / "pages" / "Store.jsx").read_text(encoding="utf-8")
    cart = (REACT_DIR / "src" / "pages" / "Cart.jsx").read_text(encoding="utf-8")
    orders = (REACT_DIR / "src" / "pages" / "Orders.jsx").read_text(encoding="utf-8")
    admin = (REACT_DIR / "src" / "pages" / "Admin.jsx").read_text(encoding="utf-8")
    app_file = (REACT_DIR / "src" / "App.jsx").read_text(encoding="utf-8")

    assert '\"/api/login/mfa\"' in login
    assert "Google Authenticator" in login
    assert '\"/api/mfa/setup\"' in profile
    assert '\"/api/mfa/enable\"' in profile
    assert '\"/api/mfa/disable\"' in profile
    assert "qrPath" in profile
    assert "recentActivity" in profile
    assert "check-email" in app_file
    assert "verify-email" in app_file
    assert '\"/api/store/products\"' in store
    assert '\"/api/store/cart\"' in store
    assert '\"/api/store/checkout\"' in cart
    assert '\"/api/store/cart/remove\"' in cart
    assert '\"/api/store/orders\"' in orders
    assert 'path=\"/store\"' in app_file
    assert 'path=\"/cart\"' in app_file
    assert 'path=\"/orders\"' in app_file
    assert 'path=\"/profile\"' in app_file
    assert 'path=\"/login\"' in app_file
    assert 'path=\"/register\"' in app_file
    assert 'path=\"/admin\"' in app_file
    assert '\"/api/admin/login\"' in admin
    assert '\"/api/admin/summary\"' in admin
    assert '\"/api/admin/users\"' in admin
    assert '\"/api/admin/orders\"' in admin
    assert '\"/api/admin/products\"' in admin
    assert '\"/api/admin/events\"' in admin


def test_react_frontend_reads_api_address_from_env():
    api_file = (REACT_DIR / "src" / "lib" / "api.js").read_text(encoding="utf-8")
    strength = (REACT_DIR / "src" / "lib" / "passwordStrength.js").read_text(
        encoding="utf-8"
    )
    assert "import.meta.env.VITE_API_URL" in api_file
    assert 'credentials: "include"' in api_file
    assert "apiUrl(\"/api/config\")" in strength
