import { Link } from "react-router-dom";
import { useAuth } from "../lib/auth.jsx";
import { useTitle } from "../lib/useTitle.js";

const NOTES = [
    {
        number: "01",
        title: "Strong password storage",
        text: "Passwords are hashed with Argon2id and a random salt. The plain password is never stored.",
    },
    {
        number: "02",
        title: "A human check",
        text: "Sign-up uses a one-time CAPTCHA: a text code, a shape grid or a swipe puzzle.",
    },
    {
        number: "03",
        title: "Two-factor sign-in",
        text: "Add Google Authenticator for a second 6-digit code. Failed tries lock the account for a while.",
    },
    {
        number: "04",
        title: "A small store",
        text: "Browse six security products. The server keeps prices, stock, carts and orders.",
    },
];

export default function Home() {
    useTitle("AegisID | Security overview");
    const { user, loading } = useAuth();
    return (
        <>
            <section className="home-hero" aria-labelledby="home-title">
                <p className="home-kicker">Cybersecurity course project</p>
                <h1 id="home-title">Accounts built the careful way.</h1>
                <p className="home-lead">
                    A small working prototype for secure sign-up, sign-in and shopping.
                    Every rule on this site runs on the server, not only in the browser.
                </p>
                {!loading && (
                    <div className="home-actions">
                        {user ? (
                            <Link className="button button-primary" to="/profile">Go to your profile</Link>
                        ) : (
                            <>
                                <Link className="button button-primary" to="/register">Create an account</Link>
                                <Link className="button button-quiet" to="/login">Sign in</Link>
                            </>
                        )}
                    </div>
                )}
            </section>

            <section className="home-notes" aria-label="What this project includes">
                {NOTES.map((note) => (
                    <article className="home-note" key={note.number}>
                        <span className="home-note-number" aria-hidden="true">{note.number}</span>
                        <h2>{note.title}</h2>
                        <p>{note.text}</p>
                    </article>
                ))}
            </section>
        </>
    );
}
