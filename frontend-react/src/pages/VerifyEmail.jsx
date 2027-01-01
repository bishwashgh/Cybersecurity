import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";

export default function VerifyEmail() {
    useTitle("Verify email | AegisID");
    const [searchParams] = useSearchParams();
    const token = searchParams.get("token") || "";
    const [status, setStatus] = useState(token ? "loading" : "error");
    const [message, setMessage] = useState(
        token ? "" : "This verification link is not valid."
    );
    const [username, setUsername] = useState("");
    const started = useRef(false);

    useEffect(() => {
        if (!token || started.current) {
            return undefined;
        }
        started.current = true;
        let active = true;
        api.post("/api/verify-email", { token }).then((result) => {
            if (!active) {
                return;
            }
            if (result.status === 201) {
                setUsername((result.data && result.data.username) || "");
                setStatus("success");
                const email = (result.data && result.data.email) || "";
                if (email) {
                    try {
                        window.localStorage.setItem(
                            "aegis_email_verified",
                            JSON.stringify({ email, verifiedAt: Date.now() })
                        );
                    } catch {
                        // The verified page still shows.
                    }
                }
                return;
            }
            setStatus("error");
            setMessage(
                (result.data && result.data.error) ||
                    "Could not verify your email. Try again in a moment."
            );
        });
        return () => {
            active = false;
        };
    }, [token]);

    return (
        <section className="auth-card center" aria-labelledby="verify-email-title">
            {status === "loading" && (
                <>
                    <h1 id="verify-email-title">Verifying your email</h1>
                    <p className="intro">Please wait while we check your link.</p>
                </>
            )}

            {status === "success" && (
                <>
                    <p className="done-mark" aria-hidden="true">&#10003;</p>
                    <h1 id="verify-email-title">Account created</h1>
                    <p className="intro">
                        {username
                            ? `Your email is verified. Account ${username} is ready.`
                            : "Your email is verified and your account is ready."}{" "}
                        Sign in with your username and password.
                    </p>
                    <div className="stack-actions">
                        <Link className="button button-primary button-full" to="/login">
                            Sign in
                        </Link>
                    </div>
                </>
            )}

            {status === "error" && (
                <>
                    <h1 id="verify-email-title">Verification failed</h1>
                    <div className="alert alert-error" role="alert">{message}</div>
                    <div className="stack-actions">
                        <Link className="button button-primary button-full" to="/check-email">
                            Request a new email
                        </Link>
                        <Link className="button button-secondary button-full" to="/register">
                            Create account again
                        </Link>
                    </div>
                </>
            )}
        </section>
    );
}
