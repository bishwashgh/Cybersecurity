import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";

export default function CheckEmail() {
    useTitle("Check your email | AegisID");
    const location = useLocation();
    const [email, setEmail] = useState((location.state && location.state.email) || "");
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);

    async function onResend(event) {
        event.preventDefault();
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

    return (
        <section className="auth-card center" aria-labelledby="check-email-title">
            <h1 id="check-email-title">Check your email</h1>
            <p className="intro">
                We sent a verification link to your email address. Open the link to
                create your account. The link works for 24 hours.
            </p>
            <p className="intro">
                No account exists yet. Your account is created only after you verify
                the email.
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
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                    />
                    <p className="help">Did not get it? Send a new verification link.</p>
                </div>
                <div className="stack-actions">
                    <button
                        type="submit"
                        className="button button-primary button-full"
                        disabled={busy}
                    >
                        {busy ? "Sending..." : "Resend email"}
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
