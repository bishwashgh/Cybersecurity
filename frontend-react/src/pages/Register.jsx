import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { startCheckEmailSession } from "../lib/checkEmailSession.js";
import { useTitle } from "../lib/useTitle.js";
import Captcha from "../components/Captcha.jsx";
import PasswordInput from "../components/PasswordInput.jsx";
import PasswordStrength from "../components/PasswordStrength.jsx";
import SecurityPanel from "../components/SecurityPanel.jsx";

export default function Register() {
    useTitle("Create Secure Account | AegisID");
    const navigate = useNavigate();
    const captchaRef = useRef(null);

    const [username, setUsername] = useState("");
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [message, setMessage] = useState("");
    const [errors, setErrors] = useState({});
    const [busy, setBusy] = useState(false);

    function clearCaptchaError() {
        setErrors((current) => {
            if (!current.captcha) {
                return current;
            }
            const next = { ...current };
            delete next.captcha;
            return next;
        });
    }

    function showErrors(showMessage, fieldErrors) {
        setMessage(showMessage);
        setErrors(fieldErrors);
    }

    async function onSubmit(event) {
        event.preventDefault();
        setMessage("");
        setErrors({});

        const captcha = captchaRef.current.read();
        if (!captcha.token) {
            showErrors("", { captcha: "Complete the human check before you continue." });
            return;
        }

        setBusy(true);
        try {
            const result = await api.post("/api/register", {
                username,
                email,
                password,
                confirm_password: confirmPassword,
                captcha_token: captcha.token,
            });

            if (result.status === 202 || result.status === 201) {
                const cleanEmail = email.trim();
                startCheckEmailSession(cleanEmail);
                navigate("/check-email", {
                    state: { email: cleanEmail },
                });
                return;
            }

            const fieldErrors = (result.data && result.data.errors) || {};
            if (result.data && result.data.error) {
                setMessage(result.data.error);
            } else if (Object.keys(fieldErrors).length) {
                if (!fieldErrors.form) {
                    setMessage("Please fix the problems marked below.");
                } else {
                    setMessage(fieldErrors.form);
                }
                setErrors(fieldErrors);
            } else {
                setMessage("Something went wrong. Try again in a moment.");
            }

            // A reCAPTCHA token is single use. Get a fresh challenge.
            await captchaRef.current.reload();
        } finally {
            setBusy(false);
        }
    }

    return (
        <section className="auth-card register-card" aria-labelledby="register-title">
            <div className="register-form">
                <header className="card-head">
                    <h1 id="register-title">Create an account</h1>
                    <p className="intro">
                        Pick a username, add your email and a strong password, then pass
                        a short human check. We send a verification link to your email.
                        Your account is created after you open the link.
                    </p>
                </header>

                {message && <div className="alert alert-error" role="alert">{message}</div>}

                <form onSubmit={onSubmit} noValidate autoComplete="off">
                    <div className="field">
                        <label htmlFor="username">Username <span className="required-mark" aria-hidden="true">*</span></label>
                        <input
                            type="text"
                            id="username"
                            name="username"
                            minLength="3"
                            maxLength="20"
                            pattern="[A-Za-z0-9_]+"
                            autoComplete="username"
                            autoCapitalize="none"
                            spellCheck="false"
                            required
                            aria-invalid={errors.username ? "true" : undefined}
                            value={username}
                            onChange={(event) => setUsername(event.target.value)}
                        />
                        {errors.username && <p className="error">{errors.username}</p>}
                        <p className="help">3 to 20 characters. Use letters, numbers and underscores.</p>
                    </div>

                    <div className="field">
                        <label htmlFor="email">Email <span className="required-mark" aria-hidden="true">*</span></label>
                        <input
                            type="email"
                            id="email"
                            name="email"
                            maxLength="254"
                            autoComplete="email"
                            autoCapitalize="none"
                            spellCheck="false"
                            required
                            aria-invalid={errors.email ? "true" : undefined}
                            value={email}
                            onChange={(event) => setEmail(event.target.value)}
                        />
                        {errors.email && <p className="error">{errors.email}</p>}
                        <p className="help">We send the account verification link to this address.</p>
                    </div>

                    <div className="field">
                        <label htmlFor="password">Password <span className="required-mark" aria-hidden="true">*</span></label>
                        <PasswordInput
                            id="password"
                            name="password"
                            minLength="8"
                            maxLength="128"
                            autoComplete="new-password"
                            blockAutofill
                            data-lpignore="true"
                            data-1p-ignore="true"
                            data-bwignore="true"
                            required
                            aria-invalid={errors.password ? "true" : undefined}
                            value={password}
                            onChange={(event) => setPassword(event.target.value)}
                        />
                        {errors.password && <p className="error">{errors.password}</p>}
                        <PasswordStrength password={password} username={username} />
                    </div>

                    <div className="field">
                        <label htmlFor="confirm_password">Confirm password <span className="required-mark" aria-hidden="true">*</span></label>
                        <PasswordInput
                            id="confirm_password"
                            name="confirm_password"
                            maxLength="128"
                            autoComplete="new-password"
                            blockAutofill
                            data-lpignore="true"
                            data-1p-ignore="true"
                            data-bwignore="true"
                            required
                            aria-invalid={errors.confirm_password ? "true" : undefined}
                            value={confirmPassword}
                            onChange={(event) => setConfirmPassword(event.target.value)}
                        />
                        {errors.confirm_password && <p className="error">{errors.confirm_password}</p>}
                    </div>

                    <Captcha ref={captchaRef} onNewChallenge={clearCaptchaError} />
                    {errors.captcha && <p className="error">{errors.captcha}</p>}

                    <button type="submit" className="button button-primary button-full" disabled={busy}>
                        {busy ? "Sending verification link..." : "Create account"}
                    </button>
                </form>

                <p className="switch">Already have an account? <Link to="/login">Sign in</Link>.</p>
            </div>

            <SecurityPanel />
        </section>
    );
}
