// Right-hand panel on the register page. It describes the controls that the
// app really uses. Do not add claims here that the code does not support.

const ITEMS = [
    {
        icon: "hash",
        title: "Argon2id Password Hashing",
        text: "Memory-hard key derivation with a random salt per password. Plain passwords are never stored.",
    },
    {
        icon: "history",
        title: "Password History & Rotation",
        text: "The server compares a new password with your current one and your last 5 passwords.",
    },
    {
        icon: "shield",
        title: "Rate Limiting & Bot Protection",
        text: "Five failed sign-in tries lock that username for 15 minutes. CAPTCHA challenges block automated requests.",
    },
    {
        icon: "lock",
        title: "Request & Cookie Security",
        text: "HTTPS in transit, HttpOnly session cookies and CSRF tokens on every state-changing request.",
    },
];

function PanelIcon({ name }) {
    if (name === "hash") {
        return (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M9.5 4L7.5 20" />
                <path d="M16.5 4l-2 16" />
                <path d="M4.5 9h16" />
                <path d="M3.5 15h16" />
            </svg>
        );
    }
    if (name === "history") {
        return (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M3.5 12a8.5 8.5 0 108.5-8.5A8.4 8.4 0 005.5 6.6" />
                <path d="M3.5 4.5v4.5H8" />
                <path d="M12 8v4.5l3 1.8" />
            </svg>
        );
    }
    if (name === "shield") {
        return (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 3l7 3v6c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6l7-3z" />
                <path d="M9 12l2 2 4-4" />
            </svg>
        );
    }
    return (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="4.5" y="10.5" width="15" height="10" rx="2" />
            <path d="M8 10.5V8a4 4 0 018 0v2.5" />
            <path d="M12 14.5v2.5" />
        </svg>
    );
}

export default function SecurityPanel() {
    return (
        <aside className="security-panel" aria-labelledby="security-panel-title">
            <p className="panel-pill">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 3l7 3v6c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6l7-3z" />
                    <path d="M9 12l2 2 4-4" />
                </svg>
                Defense-in-depth security
            </p>
            <h2 id="security-panel-title">Security &amp; Policy Architecture</h2>
            <p className="panel-intro">
                Every credential on AegisID is protected by layered security controls.
            </p>

            <ul className="panel-list">
                {ITEMS.map((item) => (
                    <li key={item.title}>
                        <span className="panel-icon">
                            <PanelIcon name={item.icon} />
                        </span>
                        <div>
                            <h3>{item.title}</h3>
                            <p>{item.text}</p>
                        </div>
                    </li>
                ))}
            </ul>

            <p className="panel-marks" aria-label="Controls used by this app">
                <span>ARGON2ID</span>
                <span>CSRF</span>
                <span>HTTPONLY</span>
            </p>
        </aside>
    );
}
