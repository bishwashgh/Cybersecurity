import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";
import PasswordInput from "../components/PasswordInput.jsx";

export default function Login() {
    useTitle("Sign In | AegisID");
    const navigate = useNavigate();
    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");
    const [message, setMessage] = useState("");
    const [errors, setErrors] = useState({});
    const [busy, setBusy] = useState(false);
    const [maxAttempts, setMaxAttempts] = useState("5");
    const [lockoutText, setLockoutText] = useState("15 minutes");

    useEffect(() => {
        let active = true;
        api.get("/api/config").then((result) => {
            if (!active || !result.ok || !result.data) {
                return;
            }
            if (result.data.maxAttempts) {
                setMaxAttempts(String(result.data.maxAttempts));
            }
            if (result.data.lockoutText) {
                setLockoutText(result.data.lockoutText);
            }
        });
        return () => {
            active = false;
        };
    }, []);

    async function onSubmit(event) {
        event.preventDefault();
        setMessage("");
        setErrors({});
        setBusy(true);
        try {
            const result = await api.post("/api/login", { username, password });
            if (result.ok) {
                api.reset();
                navigate("/account");
                return;
            }
            const fieldErrors = (result.data && result.data.errors) || {};
            if (result.data && result.data.error) {
                setMessage(result.data.error);
            } else if (Object.keys(fieldErrors).length) {
                setMessage("Please fix the problems marked below.");
                setErrors(fieldErrors);
            } else {
                setMessage("Something went wrong. Try again in a moment.");
            }
        } finally {
            setBusy(false);
        }
    }

    return (
        <section className="auth-card" aria-labelledby="login-title">
            <header className="card-head">
                <p className="eyebrow">Welcome back</p>
                <h1 id="login-title">Sign In</h1>
                <p className="intro">Use the username and password from your account.</p>
            </header>

            {message && <div className="alert alert-error" role="alert">{message}</div>}

            <form onSubmit={onSubmit} noValidate>
                <div className="field">
                    <label htmlFor="username">Username</label>
                    <input
                        type="text"
                        id="username"
                        name="username"
                        maxLength="20"
                        autoComplete="username"
                        autoCapitalize="none"
                        spellCheck="false"
                        required
                        aria-invalid={errors.username ? "true" : undefined}
                        value={username}
                        onChange={(event) => setUsername(event.target.value)}
                    />
                    {errors.username && <p className="error">{errors.username}</p>}
                </div>

                <div className="field">
                    <label htmlFor="password">Password</label>
                    <PasswordInput
                        id="password"
                        name="password"
                        maxLength="128"
                        autoComplete="current-password"
                        placeholder="Enter your password"
                        required
                        aria-invalid={errors.password ? "true" : undefined}
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                    />
                    {errors.password && <p className="error">{errors.password}</p>}
                </div>

                <button type="submit" className="button button-primary button-full" disabled={busy}>
                    {busy ? "Signing in..." : "Sign in"}
                </button>
            </form>

            <p className="help">
                After {maxAttempts} failed attempts, sign-in for that username is locked for {lockoutText}.
            </p>
            <p className="switch">New here? <Link to="/register">Create an account</Link>.</p>
        </section>
    );
}
