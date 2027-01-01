const STORAGE_KEY = "aegis_check_email_session";

export const CHECK_EMAIL_SESSION_MINUTES = 10;

const SESSION_DURATION_MS = CHECK_EMAIL_SESSION_MINUTES * 60 * 1000;

export function startCheckEmailSession(email) {
    const cleanEmail = String(email || "").trim();
    if (!cleanEmail) {
        return;
    }
    const session = {
        email: cleanEmail,
        expiresAt: Date.now() + SESSION_DURATION_MS,
    };
    try {
        window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    } catch {
        // The check email page will redirect to registration if storage fails.
    }
}

export function readCheckEmailSession() {
    let raw = null;
    try {
        raw = window.sessionStorage.getItem(STORAGE_KEY);
    } catch {
        return null;
    }
    if (!raw) {
        return null;
    }

    try {
        const session = JSON.parse(raw);
        const email =
            session && typeof session.email === "string" ? session.email.trim() : "";
        const expiresAt =
            session && typeof session.expiresAt === "number" ? session.expiresAt : 0;
        if (!email || expiresAt <= Date.now()) {
            clearCheckEmailSession();
            return null;
        }
        return { email, expiresAt };
    } catch {
        clearCheckEmailSession();
        return null;
    }
}

export function clearCheckEmailSession() {
    try {
        window.sessionStorage.removeItem(STORAGE_KEY);
    } catch {
        // Nothing else to clear.
    }
}
