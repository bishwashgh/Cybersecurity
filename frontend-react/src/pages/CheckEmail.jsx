import { useEffect, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import {
    clearCheckEmailSession,
    readCheckEmailSession,
} from "../lib/checkEmailSession.js";
import { useTitle } from "../lib/useTitle.js";

const RESEND_COOLDOWN_SECONDS = 180;

function formatCountdown(totalSeconds) {
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function CheckEmailContent({ session }) {
    useTitle("Check your email | AegisID");
    const navigate = useNavigate();
    const email = session.email;
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const [secondsLeft, setSecondsLeft] = useState(RESEND_COOLDOWN_SECONDS);
    const [verified, setVerified] = useState(false);

    useEffect(() => {
        if (verified) {
            return undefined;
        }
        const timeLeft = session.expiresAt - Date.now();
        if (timeLeft <= 0) {
            clearCheckEmailSession();
            navigate("/register", { replace: true });
            return undefined;
        }
        const timer = window.setTimeout(() => {
            clearCheckEmailSession();
            navigate("/register", { replace: true });
        }, timeLeft);
        return () => window.clearTimeout(timer);
    }, [navigate, session.expiresAt, verified]);

    useEffect(() => {
        function onStorage(event) {
            if (event.key !== "aegis_email_verified" || !event.newValue) {
                return;
            }
            try {
                const payload = JSON.parse(event.newValue);
                if (
                    !payload ||
                    typeof payload.email !== "string" ||
                    payload.email.trim().toLowerCase() !== email.trim().toLowerCase()
                ) {
                    return;
                }
                clearCheckEmailSession();
                setVerified(true);
                try {
                    window.localStorage.removeItem("aegis_email_verified");
                } catch {
                    // The verified view still shows.
                }
            } catch {
                // Ignore unrelated storage values.
            }
        }
        window.addEventListener("storage", onStorage);
        return () => window.removeEventListener("storage", onStorage);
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

    if (verified) {
        return (
            <section className="auth-card center" aria-labelledby="check-email-title">
                <p className="done-mark" aria-hidden="true">&#10003;</p>
                <h1 id="check-email-title">You are verified</h1>
                <p className="intro check-email-note">
                    Your email is verified. You can sign in now.
                </p>
                <div className="stack-actions">
                    <Link className="button button-primary button-full" to="/login">
                        Let's sign in
                    </Link>
                </div>
            </section>
        );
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

export default function CheckEmail() {
    const [session] = useState(() => readCheckEmailSession());

    if (!session) {
        return <Navigate to="/register" replace />;
    }

    return <CheckEmailContent session={session} />;
}
