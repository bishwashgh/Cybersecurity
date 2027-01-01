import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useTitle } from "../lib/useTitle.js";
import PasswordInput from "../components/PasswordInput.jsx";

export default function Profile() {
    useTitle("Your profile | AegisID");
    const navigate = useNavigate();
    const { setUser } = useAuth();
    const [searchParams, setSearchParams] = useSearchParams();
    const [account, setAccount] = useState(null);
    const [loadingText, setLoadingText] = useState("Loading your account...");
    const [message, setMessage] = useState("");
    const [success, setSuccess] = useState("");
    const [busy, setBusy] = useState(false);

    const [setup, setSetup] = useState(null);
    const [setupCode, setSetupCode] = useState("");
    const [showDisable, setShowDisable] = useState(false);
    const [disablePassword, setDisablePassword] = useState("");
    const [disableCode, setDisableCode] = useState("");

    async function loadAccount(checkChanged) {
        const result = await api.get("/api/account");
        if (result.status === 401) {
            setUser(null);
            navigate("/login", { replace: true });
            return false;
        }
        if (!result.ok || !result.data || !result.data.username) {
            setLoadingText("Could not load your account. Reload the page and try again.");
            return false;
        }
        setAccount(result.data);
        if (checkChanged && searchParams.get("changed") === "1") {
            setSuccess("Password changed. Use your new password the next time you sign in.");
            setSearchParams({}, { replace: true });
        }
        return true;
    }

    useEffect(() => {
        loadAccount(true);
        // Run once when the page opens.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    async function onLogout() {
        setBusy(true);
        setMessage("");
        const result = await api.post("/api/logout", {});
        if (!result.ok) {
            setMessage((result.data && result.data.error) || "Could not log out. Try again.");
            setBusy(false);
            return;
        }
        api.reset();
        setUser(null);
        navigate("/login");
    }

    async function startSetup() {
        setBusy(true);
        setMessage("");
        setSuccess("");
        try {
            const result = await api.post("/api/mfa/setup", {});
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (!result.ok) {
                setMessage(
                    (result.data && result.data.error) ||
                        "Could not start the setup. Try again in a moment."
                );
                return;
            }
            setSetup(result.data);
            setSetupCode("");
        } finally {
            setBusy(false);
        }
    }

    async function enableMfa(event) {
        event.preventDefault();
        setBusy(true);
        setMessage("");
        setSuccess("");
        try {
            const result = await api.post("/api/mfa/enable", { code: setupCode });
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (!result.ok) {
                setMessage(
                    (result.data && result.data.error) ||
                        "Could not turn on two-factor sign-in. Try again."
                );
                return;
            }
            setSetup(null);
            setSetupCode("");
            setSuccess(
                (result.data && result.data.message) ||
                    "Two-factor sign-in is on. Use Google Authenticator the next time you sign in."
            );
            await loadAccount(false);
        } finally {
            setBusy(false);
        }
    }

    async function disableMfa(event) {
        event.preventDefault();
        setBusy(true);
        setMessage("");
        setSuccess("");
        try {
            const result = await api.post("/api/mfa/disable", {
                password: disablePassword,
                code: disableCode,
            });
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (!result.ok) {
                setMessage(
                    (result.data && result.data.error) ||
                        "Could not turn off two-factor sign-in. Try again."
                );
                return;
            }
            setShowDisable(false);
            setDisablePassword("");
            setDisableCode("");
            setSuccess((result.data && result.data.message) || "Two-factor sign-in is off.");
            await loadAccount(false);
        } finally {
            setBusy(false);
        }
    }

    return (
        <section className="auth-card" aria-labelledby="account-title">
            <header className="card-head">
                <h1 id="account-title">Your profile</h1>
                <p className="intro">Manage your password, two-factor sign-in and recent activity.</p>
            </header>

            {success && <div className="alert alert-success" role="status">{success}</div>}
            {message && <div className="alert alert-error" role="alert">{message}</div>}

            {!account && <div className="muted-box">{loadingText}</div>}

            {account && (
                <>
                    <div className="profile-row">
                        <span className="avatar" aria-hidden="true">
                            <img
                                className="avatar-logo"
                                src="/aegisid-mark.png"
                                alt=""
                            />
                        </span>
                        <div>
                            <p className="profile-name">
                                Signed in as <strong>{account.username}</strong>
                            </p>
                            <p className="profile-date">
                                Account created on <time>{String(account.createdAt || "").slice(0, 10)}</time>
                            </p>
                        </div>
                    </div>

                    <section className="panel-card" aria-labelledby="mfa-title">
                        <div className="section-head">
                            <h2 id="mfa-title">Two-factor sign-in</h2>
                            <span className={"status-pill" + (account.mfaEnabled ? " is-on" : "")}>
                                {account.mfaEnabled ? "On" : "Off"}
                            </span>
                        </div>
                        <p className="help">
                            Use Google Authenticator, or another app that makes 6-digit time-based codes.
                            When it is on, sign-in needs your password and a code.
                        </p>

                        {!account.mfaEnabled && !setup && (
                            <>
                                <button
                                    type="button"
                                    className="button button-secondary button-full"
                                    disabled={busy}
                                    onClick={startSetup}
                                >
                                    {busy ? "Starting setup..." : "Set up Google Authenticator"}
                                </button>
                                <p className="help">
                                    The setup key is shown to you once. Keep the app on your own phone.
                                </p>
                            </>
                        )}

                        {setup && (
                            <form className="mfa-setup" onSubmit={enableMfa} noValidate>
                                <p className="help">
                                    Scan this QR code with Google Authenticator, or enter the setup key by hand.
                                </p>
                                <div className="qr-box">
                                    <svg
                                        viewBox={"0 0 " + setup.qrSize + " " + setup.qrSize}
                                        role="img"
                                        aria-label="QR code for Google Authenticator setup"
                                        shapeRendering="crispEdges"
                                    >
                                        <rect width={setup.qrSize} height={setup.qrSize} fill="#ffffff" />
                                        <path d={setup.qrPath} fill="#0f1e3d" />
                                    </svg>
                                </div>
                                <p className="setup-key-label">Setup key</p>
                                <code className="setup-key">{setup.secret}</code>
                                <p className="help">
                                    Account name: AegisID ({account.username}). Type: time-based.
                                    The setup key works for 10 minutes.
                                </p>
                                <div className="field">
                                    <label htmlFor="setup_code">6-digit code from the app</label>
                                    <input
                                        type="text"
                                        id="setup_code"
                                        name="setup_code"
                                        inputMode="numeric"
                                        pattern="[0-9]*"
                                        maxLength="6"
                                        autoComplete="one-time-code"
                                        placeholder="123456"
                                        required
                                        value={setupCode}
                                        onChange={(event) => setSetupCode(event.target.value)}
                                    />
                                </div>
                                <div className="mfa-actions">
                                    <button
                                        type="submit"
                                        className="button button-primary"
                                        disabled={busy}
                                    >
                                        {busy ? "Checking code..." : "Turn on"}
                                    </button>
                                    <button
                                        type="button"
                                        className="button button-ghost"
                                        disabled={busy}
                                        onClick={() => setSetup(null)}
                                    >
                                        Cancel
                                    </button>
                                </div>
                            </form>
                        )}

                        {account.mfaEnabled && !showDisable && (
                            <button
                                type="button"
                                className="button button-secondary button-full"
                                disabled={busy}
                                onClick={() => setShowDisable(true)}
                            >
                                Turn off two-factor sign-in
                            </button>
                        )}

                        {account.mfaEnabled && showDisable && (
                            <form className="mfa-setup" onSubmit={disableMfa} noValidate>
                                <p className="help">
                                    To turn it off, enter your password and a current 6-digit code.
                                </p>
                                <div className="field">
                                    <label htmlFor="disable_password">Password</label>
                                    <PasswordInput
                                        id="disable_password"
                                        name="disable_password"
                                        autoComplete="current-password"
                                        required
                                        value={disablePassword}
                                        onChange={(event) => setDisablePassword(event.target.value)}
                                    />
                                </div>
                                <div className="field">
                                    <label htmlFor="disable_code">6-digit code</label>
                                    <input
                                        type="text"
                                        id="disable_code"
                                        name="disable_code"
                                        inputMode="numeric"
                                        pattern="[0-9]*"
                                        maxLength="6"
                                        autoComplete="one-time-code"
                                        placeholder="123456"
                                        required
                                        value={disableCode}
                                        onChange={(event) => setDisableCode(event.target.value)}
                                    />
                                </div>
                                <div className="mfa-actions">
                                    <button
                                        type="submit"
                                        className="button button-secondary"
                                        disabled={busy}
                                    >
                                        {busy ? "Checking..." : "Turn off"}
                                    </button>
                                    <button
                                        type="button"
                                        className="button button-ghost"
                                        disabled={busy}
                                        onClick={() => {
                                            setShowDisable(false);
                                            setDisablePassword("");
                                            setDisableCode("");
                                        }}
                                    >
                                        Cancel
                                    </button>
                                </div>
                            </form>
                        )}
                    </section>

                    {account.recentActivity && account.recentActivity.length > 0 && (
                        <section className="panel-card" aria-labelledby="activity-title">
                            <h2 id="activity-title">Recent security activity</h2>
                            <ul className="activity-list">
                                {account.recentActivity.map((item, index) => (
                                    <li key={index}>
                                        <span className="activity-event">{item.event}</span>
                                        {item.detail && (
                                            <span className="activity-detail">{item.detail}</span>
                                        )}
                                        <time dateTime={item.at}>
                                            {String(item.at || "").slice(0, 16).replace("T", " ")} UTC
                                        </time>
                                    </li>
                                ))}
                            </ul>
                        </section>
                    )}

                    <div className="stack-actions">
                        <Link className="button button-secondary button-full" to="/store">
                            Visit the secure store
                        </Link>
                        <Link className="button button-primary button-full" to="/change-password">
                            Change password
                        </Link>
                        <button
                            type="button"
                            className="button button-secondary button-full"
                            disabled={busy}
                            onClick={onLogout}
                        >
                            {busy ? "Logging out..." : "Log out"}
                        </button>
                    </div>
                </>
            )}
        </section>
    );
}
