import { Link } from "react-router-dom";
import { useTitle } from "../lib/useTitle.js";

const FEATURES = [
    {
        icon: "shield",
        title: "Argon2id hashing",
        text: "Passwords are hashed with a slow, memory-hard function and a random salt. Plain passwords are never stored.",
    },
    {
        icon: "grid",
        title: "Three CAPTCHA styles",
        text: "Choose a text code, a shape-picking image or a swipe puzzle. Each challenge works once and expires quickly.",
    },
    {
        icon: "lock",
        title: "Login lock",
        text: "Five failed sign-in tries lock that username for 15 minutes, even if someone guesses the password later.",
    },
    {
        icon: "key",
        title: "No password reuse",
        text: "You can change your password, but the new one cannot match your current password or your last five.",
    },
    {
        icon: "phone",
        title: "Google Authenticator",
        text: "Turn on two-factor sign-in. After the password, the server also asks for a 6-digit time-based code from your app.",
    },
];

function FeatureIcon({ name }) {
    if (name === "shield") {
        return (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 3l7 3v6c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6l7-3z" />
                <path d="M9 12l2 2 4-4" />
            </svg>
        );
    }
    if (name === "grid") {
        return (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
                <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
                <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
                <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
            </svg>
        );
    }
    if (name === "lock") {
        return (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <rect x="4.5" y="10.5" width="15" height="10" rx="2" />
                <path d="M8 10.5V8a4 4 0 018 0v2.5" />
                <path d="M12 14.5v2.5" />
            </svg>
        );
    }
    if (name === "phone") {
        return (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <rect x="6.5" y="2.5" width="11" height="19" rx="2.5" />
                <path d="M10 18.5h4" />
                <path d="M9.5 7h5v5h-5z" />
            </svg>
        );
    }
    return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <circle cx="8" cy="15" r="4" />
            <path d="M11 12l8-8" />
            <path d="M16 7l2 2" />
            <path d="M18.5 4.5l1.5 1.5" />
        </svg>
    );
}

export default function Home() {
    useTitle("AegisID | Security overview");
    return (
        <>
            <section className="hero hero-split" aria-labelledby="home-title">
                <div className="hero-copy">
                    <p className="eyebrow">AegisID &middot; Cybersecurity course project</p>
                    <h1 id="home-title">Secure accounts start here.</h1>
                    <p className="lead">
                        Create an account with strong password rules, a human check and real password hashing.
                        Add Google Authenticator, sign in safely and shop in a small secure store.
                    </p>
                    <div className="hero-actions">
                        <Link className="button button-primary" to="/register">Create account</Link>
                        <Link className="button button-secondary" to="/login">Sign in</Link>
                        <Link className="button button-secondary" to="/store">Open store</Link>
                    </div>
                    <ul className="hero-points">
                        <li>Slow password hashing with a random salt</li>
                        <li>Three human checks, each used once</li>
                        <li>Two-factor sign-in with Google Authenticator</li>
                        <li>Sign-in lock and a password reuse rule</li>
                    </ul>
                </div>

                <div className="hero-visual" aria-hidden="true">
                    <div className="shield-card">
                        <span className="shield-mark">
                            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                                <path d="M12 3l7 3v6c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6l7-3z" />
                                <path d="M9 12l2 2 4-4" />
                            </svg>
                        </span>
                        <p className="shield-title">Secure by design</p>
                        <ul className="shield-list">
                            <li>Password storage <span>Argon2id</span></li>
                            <li>Human check <span>3 types</span></li>
                            <li>Session cookie <span>HttpOnly</span></li>
                        </ul>
                    </div>
                </div>
            </section>

            <section className="feature-grid" aria-label="Security features">
                {FEATURES.map((feature) => (
                    <article className="feature-card" key={feature.title}>
                        <span className="feature-icon">
                            <FeatureIcon name={feature.icon} />
                        </span>
                        <h2>{feature.title}</h2>
                        <p>{feature.text}</p>
                    </article>
                ))}
            </section>
        </>
    );
}
