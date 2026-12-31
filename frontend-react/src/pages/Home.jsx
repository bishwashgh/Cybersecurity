import { Link } from "react-router-dom";
import { useTitle } from "../lib/useTitle.js";

const FEATURES = [
    {
        title: "Argon2id hashing",
        text: "Passwords are hashed with a slow, memory-hard function and a random salt. Plain passwords are never stored.",
    },
    {
        title: "Three CAPTCHA styles",
        text: "Choose a text code, a shape-picking image or a swipe puzzle. Each challenge works once and expires quickly.",
    },
    {
        title: "Login lock",
        text: "Five failed sign-in tries lock that username for 15 minutes, even if someone guesses the password later.",
    },
    {
        title: "No password reuse",
        text: "You can change your password, but the new one cannot match your current password or your last five.",
    },
];

export default function Home() {
    useTitle("Secure Register | Home");
    return (
        <>
            <section className="hero" aria-labelledby="home-title">
                <p className="eyebrow">Cybersecurity course project</p>
                <h1 id="home-title">Secure accounts start here.</h1>
                <p className="lead">
                    Create an account with strong password rules, a human check and real password hashing.
                    Sign in safely and change your password without reusing the last five.
                </p>
                <div className="hero-actions">
                    <Link className="button button-primary" to="/register">Create account</Link>
                    <Link className="button button-secondary" to="/login">Sign in</Link>
                </div>
            </section>

            <section className="feature-grid" aria-label="Security features">
                {FEATURES.map((feature, index) => (
                    <article className="feature-card" key={feature.title}>
                        <span className="feature-icon" aria-hidden="true">{index + 1}</span>
                        <h2>{feature.title}</h2>
                        <p>{feature.text}</p>
                    </article>
                ))}
            </section>
        </>
    );
}
