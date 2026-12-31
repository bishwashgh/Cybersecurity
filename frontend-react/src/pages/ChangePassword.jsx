import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";
import PasswordStrength from "../components/PasswordStrength.jsx";

export default function ChangePassword() {
    useTitle("Change password | Secure Register");
    const navigate = useNavigate();
    const [username, setUsername] = useState("...");
    const [currentPassword, setCurrentPassword] = useState("");
    const [newPassword, setNewPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [message, setMessage] = useState("");
    const [errors, setErrors] = useState({});
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        let active = true;
        api.get("/api/account").then((result) => {
            if (!active) {
                return;
            }
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (result.ok && result.data && result.data.username) {
                setUsername(result.data.username);
            } else {
                setUsername("your account");
            }
        });
        return () => {
            active = false;
        };
        // Run once when the page opens.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    async function onSubmit(event) {
        event.preventDefault();
        setMessage("");
        setErrors({});
        setBusy(true);
        const result = await api.post("/api/change-password", {
            current_password: currentPassword,
            new_password: newPassword,
            confirm_password: confirmPassword,
        });

        if (result.ok) {
            navigate("/account?changed=1");
            return;
        }
        setBusy(false);

        if (result.status === 401) {
            navigate("/login", { replace: true });
            return;
        }

        const fieldErrors = (result.data && result.data.errors) || {};
        if (result.data && result.data.error) {
            setMessage(result.data.error);
        } else if (Object.keys(fieldErrors).length) {
            if (fieldErrors.form) {
                setMessage(fieldErrors.form);
            } else {
                setMessage("Please fix the problems marked below.");
            }
            setErrors(fieldErrors);
        } else {
            setMessage("Something went wrong. Try again in a moment.");
        }
    }

    return (
        <section className="auth-card" aria-labelledby="change-title">
            <header className="card-head">
                <p className="eyebrow">Account security</p>
                <h1 id="change-title">Change password</h1>
                <p className="intro">
                    Signed in as <strong>{username}</strong>. Enter your current password, then choose a new one.
                </p>
            </header>

            {message && <div className="alert alert-error" role="alert">{message}</div>}

            <form onSubmit={onSubmit} noValidate>
                <div className="field">
                    <label htmlFor="current_password">Current password</label>
                    <input
                        type="password"
                        id="current_password"
                        name="current_password"
                        maxLength="128"
                        autoComplete="current-password"
                        required
                        aria-invalid={errors.current_password ? "true" : undefined}
                        value={currentPassword}
                        onChange={(event) => setCurrentPassword(event.target.value)}
                    />
                    {errors.current_password && <p className="error">{errors.current_password}</p>}
                </div>

                <div className="field">
                    <label htmlFor="new_password">New password</label>
                    <input
                        type="password"
                        id="new_password"
                        name="new_password"
                        minLength="8"
                        maxLength="128"
                        autoComplete="new-password"
                        required
                        aria-invalid={errors.new_password ? "true" : undefined}
                        value={newPassword}
                        onChange={(event) => setNewPassword(event.target.value)}
                    />
                    {errors.new_password && <p className="error">{errors.new_password}</p>}
                    <PasswordStrength password={newPassword} username={username} />
                    <p className="help">
                        Use at least 12 characters. Mix letters, numbers and symbols.
                        Do not use your username, a common password or one of your last 5 passwords.
                    </p>
                </div>

                <div className="field">
                    <label htmlFor="confirm_password">Confirm new password</label>
                    <input
                        type="password"
                        id="confirm_password"
                        name="confirm_password"
                        maxLength="128"
                        autoComplete="new-password"
                        required
                        aria-invalid={errors.confirm_password ? "true" : undefined}
                        value={confirmPassword}
                        onChange={(event) => setConfirmPassword(event.target.value)}
                    />
                    {errors.confirm_password && <p className="error">{errors.confirm_password}</p>}
                </div>

                <button type="submit" className="button button-primary button-full" disabled={busy}>
                    {busy ? "Changing password..." : "Change password"}
                </button>
            </form>

            <p className="switch"><Link to="/account">Back to your account</Link></p>
        </section>
    );
}
