// Live password strength feedback.
// These rules copy app/password_strength.py so the user sees the result
// while typing. The server runs the same check again on submit, so changing
// this file in the browser cannot make a weak password valid.

import { useEffect, useState } from "react";
import { apiUrl } from "./api.js";

const LEET = { "@": "a", "4": "a", "0": "o", "1": "i", "3": "e", "$": "s", "5": "s", "7": "t" };
const NAMES = { weak: "Weak", medium: "Medium", strong: "Strong" };

let configPromise = null;

export function loadCommonPasswords() {
    if (!configPromise) {
        configPromise = fetch(apiUrl("/api/config"), {
            credentials: "include",
            headers: { Accept: "application/json" },
        })
            .then((response) => (response.ok ? response.json() : {}))
            .then((config) => new Set((config.commonPasswords || []).map(String)))
            .catch(() => new Set());
    }
    return configPromise;
}

export function useCommonPasswords() {
    const [common, setCommon] = useState(null);
    useEffect(() => {
        let active = true;
        loadCommonPasswords().then((set) => {
            if (active) {
                setCommon(set);
            }
        });
        return () => {
            active = false;
        };
    }, []);
    return common || new Set();
}

function leetNormalize(text) {
    return text.replace(/[@4013$57]/g, (ch) => LEET[ch]);
}

function isCommonPassword(lowered, commonPasswords) {
    const normalized = leetNormalize(lowered);
    const candidates = [lowered, normalized];
    candidates.forEach((value) => {
        const base = value.replace(/[^a-z]+$/, "");
        if (base) {
            candidates.push(base);
        }
    });
    return candidates.some((value) => commonPasswords.has(value));
}

function findRepeatedRun(text) {
    for (let i = 0; i + 2 < text.length; i++) {
        if (text[i] === text[i + 1] && text[i] === text[i + 2]) {
            return text[i] + text[i] + text[i];
        }
    }
    return null;
}

function findSequentialRun(text) {
    const lowered = text.toLowerCase();
    for (let i = 0; i + 2 < lowered.length; i++) {
        const a = lowered.charCodeAt(i);
        const b = lowered.charCodeAt(i + 1);
        const c = lowered.charCodeAt(i + 2);
        const forward = b - a === 1 && c - b === 1;
        const backward = b - a === -1 && c - b === -1;
        if (!forward && !backward) {
            continue;
        }
        const chunk = lowered.slice(i, i + 3);
        const letters =
            lowered[i] >= "a" && lowered[i] <= "z" &&
            lowered[i + 1] >= "a" && lowered[i + 1] <= "z" &&
            lowered[i + 2] >= "a" && lowered[i + 2] <= "z";
        const digits =
            lowered[i] >= "0" && lowered[i] <= "9" &&
            lowered[i + 1] >= "0" && lowered[i + 1] <= "9" &&
            lowered[i + 2] >= "0" && lowered[i + 2] <= "9";
        if (letters || digits) {
            return chunk;
        }
    }
    return null;
}

export function evaluatePassword(password, username, commonPasswords) {
    const pw = typeof password === "string" ? password : "";
    const name = (typeof username === "string" ? username : "").trim().toLowerCase();
    const lowered = pw.toLowerCase();

    const blockers = [];
    if (pw.length < 8) {
        blockers.push("Use at least 8 characters.");
    }
    if (pw && isCommonPassword(lowered, commonPasswords)) {
        blockers.push("Avoid common passwords, including simple number or symbol swaps.");
    }
    if (name.length >= 3 && lowered.indexOf(name) !== -1) {
        blockers.push("Do not use your username in the password.");
    }
    const repeated = findRepeatedRun(lowered);
    if (repeated) {
        blockers.push("Avoid repeated characters like '" + repeated + "'.");
    }
    const sequential = findSequentialRun(pw);
    if (sequential) {
        blockers.push("Avoid sequences like '" + sequential + "'.");
    }

    let lengthPoints = 0;
    if (pw.length >= 16) {
        lengthPoints = 3;
    } else if (pw.length >= 12) {
        lengthPoints = 2;
    } else if (pw.length >= 8) {
        lengthPoints = 1;
    }

    const hasLower = /[a-z]/.test(pw);
    const hasUpper = /[A-Z]/.test(pw);
    const hasDigit = /[0-9]/.test(pw);
    const hasOther = /[^A-Za-z0-9]/.test(pw);
    const score =
        lengthPoints +
        (hasLower ? 1 : 0) +
        (hasUpper ? 1 : 0) +
        (hasDigit ? 1 : 0) +
        (hasOther ? 1 : 0);

    const tips = blockers.slice();
    if (pw.length > 0 && pw.length < 12) {
        tips.push("Use 12 or more characters.");
    }
    if (!hasLower) {
        tips.push("Add lowercase letters.");
    }
    if (!hasUpper) {
        tips.push("Add uppercase letters.");
    }
    if (!hasDigit) {
        tips.push("Add numbers.");
    }
    if (!hasOther) {
        tips.push("Add symbols, such as ! or #.");
    }

    let level;
    if (blockers.length > 0 || score <= 3) {
        level = "weak";
    } else if (score <= 5) {
        level = "medium";
    } else {
        level = "strong";
    }

    const checks = [
        { id: "length", label: "12+ characters", ok: pw.length >= 12 },
        { id: "case", label: "Uppercase & lowercase", ok: hasLower && hasUpper },
        { id: "mix", label: "Numbers & symbols", ok: hasDigit && hasOther },
        {
            id: "patterns",
            label: "No common patterns",
            ok: pw.length > 0 && blockers.length === 0,
        },
    ];

    const bits = entropyBits(pw, hasLower, hasUpper, hasDigit, hasOther);

    return {
        level,
        score,
        tips,
        valid: level !== "weak",
        checks,
        entropyBits: bits,
        crackTime: bits > 0 ? formatCrackTime(bits) : "",
    };
}

function entropyBits(pw, hasLower, hasUpper, hasDigit, hasOther) {
    if (!pw.length) {
        return 0;
    }
    let pool = 0;
    if (hasLower) pool += 26;
    if (hasUpper) pool += 26;
    if (hasDigit) pool += 10;
    if (hasOther) pool += 33;
    if (!pool) {
        return 0;
    }
    return Math.round(pw.length * Math.log2(pool));
}

// A rough time estimate for an offline attacker who tries 1 billion guesses
// per second. It only shows the size of the search space.
function formatCrackTime(bits) {
    const seconds = Math.pow(2, bits) / 2 / 1e9;
    if (!Number.isFinite(seconds)) {
        return "more than 1 million centuries";
    }
    if (seconds < 1) {
        return "under 1 second";
    }
    if (seconds < 60) {
        return "~" + Math.round(seconds) + " seconds";
    }
    if (seconds < 3600) {
        return "~" + Math.round(seconds / 60) + " minutes";
    }
    if (seconds < 86400) {
        return "~" + Math.round(seconds / 3600) + " hours";
    }
    if (seconds < 31557600) {
        return "~" + Math.round(seconds / 86400) + " days";
    }
    const years = seconds / 31557600;
    if (years < 100) {
        return "~" + years.toFixed(1) + " years";
    }
    const centuries = years / 100;
    if (centuries >= 1000000) {
        return "more than 1 million centuries";
    }
    return "~" + centuries.toFixed(1) + " centuries";
}

export function strengthLabel(level) {
    return NAMES[level] || "";
}
