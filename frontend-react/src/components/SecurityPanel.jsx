// Side panel on the register page. It describes the controls that the app
// really uses. Do not add claims here that the code does not support.

const ITEMS = [
    {
        title: "Argon2id hashing",
        text: "Passwords are hashed with a random salt. Plain passwords are never stored.",
    },
    {
        title: "Last 5 passwords blocked",
        text: "A new password cannot repeat your current one or your last five.",
    },
    {
        title: "Lock and rate limits",
        text: "Five failed sign-ins lock that username for 15 minutes. Store actions are rate-limited.",
    },
    {
        title: "CSRF and cookies",
        text: "Forms carry a CSRF token. The session cookie is HttpOnly and ends after 30 minutes.",
    },
];

export default function SecurityPanel() {
    return (
        <aside className="security-panel" aria-labelledby="security-panel-title">
            <h2 id="security-panel-title">What protects this account</h2>
            <dl className="panel-list">
                {ITEMS.map((item) => (
                    <div key={item.title}>
                        <dt>{item.title}</dt>
                        <dd>{item.text}</dd>
                    </div>
                ))}
            </dl>
        </aside>
    );
}
