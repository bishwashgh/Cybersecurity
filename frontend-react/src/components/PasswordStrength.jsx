import { evaluatePassword, strengthLabel, useCommonPasswords } from "../lib/passwordStrength.js";

const CHECKS_FALLBACK = [
    { id: "length", label: "12+ characters", ok: false },
    { id: "case", label: "Uppercase & lowercase", ok: false },
    { id: "mix", label: "Numbers & symbols", ok: false },
    { id: "patterns", label: "No common patterns", ok: false },
];

export default function PasswordStrength({ password, username }) {
    const commonPasswords = useCommonPasswords();
    const hasPassword = Boolean(password);
    const result = hasPassword
        ? evaluatePassword(password, username, commonPasswords)
        : null;
    const level = result ? result.level : "none";
    const checks = result ? result.checks : CHECKS_FALLBACK;
    const label = result ? strengthLabel(result.level) : "";
    const meta = result && result.entropyBits
        ? "~" + result.entropyBits + " bits" + (result.crackTime ? " \u00b7 " + result.crackTime : "")
        : "";

    return (
        <div className="password-strength" data-level={level} aria-live="polite">
            <div className="strength-head">
                <span className="strength-title">Strength:</span>
                <span className="strength-badge">{label || "Enter a password"}</span>
                {meta && <span className="strength-meta">{meta}</span>}
            </div>

            <div className="strength-segments" aria-hidden="true">
                <span></span>
                <span></span>
                <span></span>
                <span></span>
            </div>

            <ul className="strength-checks">
                {checks.map((check) => (
                    <li key={check.id} className={check.ok ? "is-ok" : "is-todo"}>
                        <span className="check-dot" aria-hidden="true">
                            {check.ok ? "\u2713" : ""}
                        </span>
                        {check.label}
                        <span className="sr-only">{check.ok ? " (done)" : " (not done)"}</span>
                    </li>
                ))}
            </ul>
        </div>
    );
}
