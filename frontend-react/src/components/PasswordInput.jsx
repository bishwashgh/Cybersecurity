import { useState } from "react";

// Password input with a show/hide toggle and optional autofill blocking.
// All extra props go to the input element.
export default function PasswordInput({
    blockAutofill = false,
    readOnly,
    onFocus,
    onPointerDown,
    onKeyDown,
    ...props
}) {
    const [visible, setVisible] = useState(false);
    const [locked, setLocked] = useState(Boolean(blockAutofill));

    function unlock() {
        if (locked) {
            setLocked(false);
        }
    }

    return (
        <div className="password-wrap">
            <input
                {...props}
                type={visible ? "text" : "password"}
                readOnly={locked || readOnly}
                onFocus={(event) => {
                    unlock();
                    if (onFocus) {
                        onFocus(event);
                    }
                }}
                onPointerDown={(event) => {
                    unlock();
                    if (onPointerDown) {
                        onPointerDown(event);
                    }
                }}
                onKeyDown={(event) => {
                    unlock();
                    if (onKeyDown) {
                        onKeyDown(event);
                    }
                }}
            />
            <button
                type="button"
                className="password-toggle"
                aria-label={visible ? "Hide password" : "Show password"}
                aria-pressed={visible}
                title={visible ? "Hide password" : "Show password"}
                onClick={() => setVisible((current) => !current)}
            >
                {visible ? (
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M3 3l18 18" />
                        <path d="M10.6 10.6a2 2 0 002.8 2.8" />
                        <path d="M9.9 5.2A9.7 9.7 0 0112 5c4.6 0 8.4 3 9.7 7-.3.9-.8 1.8-1.5 2.6" />
                        <path d="M6.3 6.8C4.6 8 3.3 9.7 2.3 12c1.3 4 5.1 7 9.7 7 1.5 0 2.9-.3 4.2-.9" />
                    </svg>
                ) : (
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M2.3 12C3.6 8 7.4 5 12 5s8.4 3 9.7 7c-1.3 4-5.1 7-9.7 7S3.6 16 2.3 12z" />
                        <circle cx="12" cy="12" r="3" />
                    </svg>
                )}
            </button>
        </div>
    );
}
