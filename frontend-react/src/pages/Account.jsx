import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";

export default function Account() {
    useTitle("Your account | Secure Register");
    const navigate = useNavigate();
    const [searchParams, setSearchParams] = useSearchParams();
    const [account, setAccount] = useState(null);
    const [loadingText, setLoadingText] = useState("Loading your account...");
    const [message, setMessage] = useState("");
    const [success, setSuccess] = useState("");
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
            if (!result.ok || !result.data || !result.data.username) {
                setLoadingText("Could not load your account. Reload the page and try again.");
                return;
            }
            setAccount(result.data);
            if (searchParams.get("changed") === "1") {
                setSuccess("Password changed. Use your new password the next time you sign in.");
                setSearchParams({}, { replace: true });
            }
        });
        return () => {
            active = false;
        };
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
        navigate("/login");
    }

    return (
        <section className="auth-card" aria-labelledby="account-title">
            <header className="card-head">
                <p className="eyebrow">Account overview</p>
                <h1 id="account-title">Your account</h1>
            </header>

            {success && <div className="alert alert-success" role="status">{success}</div>}
            {message && <div className="alert alert-error" role="alert">{message}</div>}

            {!account && <div className="muted-box">{loadingText}</div>}

            {account && (
                <>
                    <div className="profile-row">
                        <span className="avatar" aria-hidden="true">
                            {String(account.username).charAt(0).toUpperCase()}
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

                    <div className="stack-actions">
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
                        <Link className="button button-ghost button-full" to="/register">
                            Create another account
                        </Link>
                    </div>
                </>
            )}
        </section>
    );
}
