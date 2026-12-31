import { evaluatePassword, strengthLabel, useCommonPasswords } from "../lib/passwordStrength.js";

export default function PasswordStrength({ password, username }) {
    const commonPasswords = useCommonPasswords();

    if (!password) {
        return (
            <div className="password-strength" data-level="none" aria-live="polite">
                <div className="strength-track" aria-hidden="true">
                    <div className="strength-fill"></div>
                </div>
                <p className="strength-label">Password strength: enter a password.</p>
                <ul className="strength-tips"></ul>
            </div>
        );
    }

    const result = evaluatePassword(password, username, commonPasswords);
    return (
        <div className="password-strength" data-level={result.level} aria-live="polite">
            <div className="strength-track" aria-hidden="true">
                <div className="strength-fill"></div>
            </div>
            <p className="strength-label">Password strength: {strengthLabel(result.level)}</p>
            <ul className="strength-tips">
                {result.tips.map((tip, index) => (
                    <li key={index}>{tip}</li>
                ))}
            </ul>
        </div>
    );
}
