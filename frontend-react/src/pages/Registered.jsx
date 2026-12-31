import { Link } from "react-router-dom";
import { useTitle } from "../lib/useTitle.js";

export default function Registered() {
    useTitle("Account created | Secure Register");
    return (
        <section className="auth-card center" aria-labelledby="registered-title">
            <div className="success-badge" aria-hidden="true">&#10003;</div>
            <h1 id="registered-title">Account created</h1>
            <p className="intro">Your account is ready. Sign in with your username and password.</p>
            <div className="stack-actions">
                <Link className="button button-primary button-full" to="/login">Sign in</Link>
                <Link className="button button-secondary button-full" to="/register">Create another account</Link>
            </div>
        </section>
    );
}
