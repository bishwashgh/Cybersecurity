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
    useTitle("Enter verification code | AegisID");
    const navigate = useNavigate();
    const email = session.email;
    const [code, setCode] = useState("");
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const [resending, setResending] = useState(false);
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
        if (secondsLeft <= 0) {
            return undefined;
        }
        const timer = window.setTimeout(() => {
            setSecondsLeft((current) => Math.max(0, current - 1));
        }, 1000);
        return () => window.clearTimeout(timer);
    }, [secondsLeft]);

    async function onVerify(event) {
        event.preventDefault();
        if (busy) {
            return;
        }

        setMessage("");
        setError("");
        if (!/^\d{6}$/.test(code.trim())) {
            setError("Enter the 6-digit code from the email.");
            return;
        }

        setBusy(true);
        try {
            const result = await api.post("/api/verify-email", {
                email,
                code: code.trim(),
            });
            if (result.status === 201 || result.ok) {
                clearCheckEmailSession();
                try {
                    window.localStorage.removeItem("aegis_email_verified");
                } catch {
                    // The verified view still shows.
                }
                setVerified(true);
                return;
            }
            const fieldErrors = (result.data && result.data.errors) || {};
            if (fieldErrors.code) {
                setError(fieldErrors.code);
            } else if (result.data && result.data.error) {
                setError(result.data.error);
            } else {
                setError("Something went wrong. Try again in a moment.");
            }
        } finally {
            setBusy(false);
        }
    }

    async function onResend() {
        if (resending || secondsLeft > 0) {
            return;
        }

        setMessage("");
        setError("");
        setResending(true);
        try {
            const result = await api.post("/api/resend-verification", { email });
            if (result.ok) {
                setCode("");
                setMessage(
                    (result.data && result.data.message) ||
                        "We sent a new 6-digit verification code."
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
            setResending(false);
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

    const resendDisabled = resending || secondsLeft > 0;
    const resendLabel = resending
        ? "Sending..."
        : secondsLeft > 0
          ? `Resend code in ${formatCountdown(secondsLeft)}`
          : "Resend code";

    return (
        <section className="auth-card center" aria-labelledby="check-email-title">
            <h1 id="check-email-title">Enter your verification code</h1>
            <p className="intro check-email-note">
                We sent a 6-digit code to <strong>{email}</strong>. Enter the code to
                create your account. The code works for 10 minutes.
            </p>

            {message && <div className="alert alert-success" role="status">{message}</div>}
            {error && <div className="alert alert-error" role="alert">{error}</div>}

            <form onSubmit={onVerify} noValidate>
                <div className="field">
                    <label htmlFor="verification-code">Verification code</label>
                    <input
                        type="text"
                        id="verification-code"
                        name="code"
                        className="code-input"
                        inputMode="numeric"
                        pattern="[0-9]{6}"
                        maxLength="6"
                        autoComplete="one-time-code"
                        required
                        value={code}
                        onChange={(event) => {
                            const digits = event.target.value.replace(/\D/g, "");
                            setCode(digits.slice(0, 6));
                        }}
                    />
                    <p className="help">Did not get it? Check your spam folder or resend the code.</p>
                </div>
                <div className="stack-actions">
                    <button
                        type="submit"
                        className="button button-primary button-full"
                        disabled={busy}
                    >
                        {busy ? "Verifying..." : "Verify email"}
                    </button>
                    <button
                        type="button"
                        className="button button-secondary button-full"
                        onClick={onResend}
                        disabled={resendDisabled}
                    >
                        {resendLabel}
                    </button>
                    <Link className="button button-quiet button-full" to="/register">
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
