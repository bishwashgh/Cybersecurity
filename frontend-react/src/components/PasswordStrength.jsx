import { evaluatePassword, useCommonPasswords } from "../lib/passwordStrength.js";

export default function PasswordStrength({ password, username }) {
    const commonPasswords = useCommonPasswords();
    const hasPassword = Boolean(password);
    const result = hasPassword
        ? evaluatePassword(password, username, commonPasswords)
        : null;
    const level = result ? result.level : "none";
    const hint =
        result && !result.valid && result.tips.length ? result.tips[0] : "";

    return (
        <div className="password-strength" data-level={level} aria-live="polite">
            <div className="strength-segments" aria-hidden="true">
                <span></span>
                <span></span>
                <span></span>
                <span></span>
            </div>
            {hint && <p className="strength-hint">{hint}</p>}
        </div>
    );
}
