import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";

const RESEND_COOLDOWN_SECONDS = 180;

function formatCountdown(totalSeconds) {
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function readStoredEmail(state) {
    const stateEmail = state && state.email;
    if (stateEmail) {
        return stateEmail.trim();
    }
    try {
        return window.sessionStorage.getItem("aegis_check_email") || "";
    } catch {
        return "";
    }
}

export default function CheckEmail() {
    useTitle("Check your email | AegisID");
    const location = useLocation();
    const [email] = useState(() => readStoredEmail(location.state));
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const [secondsLeft, setSecondsLeft] = useState(RESEND_COOLDOWN_SECONDS);

    useEffect(() => {
        if (!email) {
            return;
        }
        try {
            window.sessionStorage.setItem("aegis_check_email", email);
        } catch {
            // The email still works for this page view.
        }
    }, [email]);

    useEffect(() => {
        if (secondsLeft <= 0) {
            return undefined;
        }
        const timer = window.setTimeout(() => {
            setSecondsLeft((current) => Math.max(0, current - 1));
        }, 1000);
        return () => window.clearTimeout(timer);
    }, [secondsLeft]);

    async function onResend(event) {
        event.preventDefault();
        if (busy || secondsLeft > 0) {
            return;
        }
        if (!email) {
            setError("Go back to create account and register again.");
            return;
        }

        setMessage("");
        setError("");
        setBusy(true);
        try {
            const result = await api.post("/api/resend-verification", { email });
            if (result.ok) {
                setMessage(
                    (result.data && result.data.message) ||
                        "We sent a new verification link."
                );
                setSecondsLeft(RESEND_COOLDOWN_SECONDS);
                return;
            }
            const fieldErrors = (result.data && result.data.errors) || {};
            if (fieldErrors.email) {
                setError(fieldErrors.email);
            } else if (result.data && result.data.error) {
                setError(result.data.error);
            } else {
                setError("Something went wrong. Try again in a moment.");
            }
        } finally {
            setBusy(false);
        }
    }

    const resendDisabled = busy || secondsLeft > 0;
    const resendLabel = busy
        ? "Sending..."
        : secondsLeft > 0
          ? `Resend email in ${formatCountdown(secondsLeft)}`
          : "Resend email";

    return (
        <section className="auth-card center" aria-labelledby="check-email-title">
            <h1 id="check-email-title">Check your email</h1>
            <p className="intro check-email-note">
                We sent a verification link to your email address. Open the link to
                create your account. The link works for 24 hours.
            </p>

            {message && <div className="alert alert-success" role="status">{message}</div>}
            {error && <div className="alert alert-error" role="alert">{error}</div>}

            <form onSubmit={onResend} noValidate>
                <div className="field">
                    <label htmlFor="resend-email">Email</label>
                    <input
                        type="email"
                        id="resend-email"
                        name="email"
                        maxLength="254"
                        autoComplete="email"
                        autoCapitalize="none"
                        spellCheck="false"
                        placeholder="alex@example.com"
                        required
                        readOnly
                        aria-readonly="true"
                        tabIndex={-1}
                        value={email}
                    />
                    <p className="help">Did not get it? Send a new verification link.</p>
                </div>
                <div className="stack-actions">
                    <button
                        type="submit"
                        className="button button-primary button-full"
                        disabled={resendDisabled}
                    >
                        {resendLabel}
                    </button>
                    <Link className="button button-secondary button-full" to="/register">
                        Back to create account
                    </Link>
                    <Link className="button button-quiet button-full" to="/login">
                        Sign in
                    </Link>
                </div>
            </form>
        </section>
    );
}
