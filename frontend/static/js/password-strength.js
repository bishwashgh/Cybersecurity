// Live password strength feedback.
// These rules copy app/password_strength.py so the user sees the result
// while typing. The server runs the same check again on submit, so changing
// this file in the browser cannot make a weak password valid.
(function () {
    "use strict";

    var passwordInput = document.querySelector("[data-password-strength-input]") || document.getElementById("password");
    var usernameInput = document.getElementById("username");
    var panel = document.getElementById("password-strength");
    var label = panel ? panel.querySelector(".strength-label") : null;
    var tipsList = panel ? panel.querySelector(".strength-tips") : null;

    if (!passwordInput || !panel || !label || !tipsList) {
        return;
    }

    var fixedUsername = panel.getAttribute("data-username") || "";
    var commonPasswords = new Set();

    // The common-password list comes from /api/config. Re-render once it arrives.
    fetch("/api/config", { credentials: "same-origin", headers: { "Accept": "application/json" } })
        .then(function (response) { return response.ok ? response.json() : {}; })
        .then(function (config) {
            (config.commonPasswords || []).forEach(function (word) {
                commonPasswords.add(String(word));
            });
            render();
        })
        .catch(function () { /* strength still works without the list */ });

    var LEET = { "@": "a", "4": "a", "0": "o", "1": "i", "3": "e", "$": "s", "5": "s", "7": "t" };

    function leetNormalize(text) {
        return text.replace(/[@4013$57]/g, function (ch) {
            return LEET[ch];
        });
    }

    function isCommonPassword(lowered) {
        var normalized = leetNormalize(lowered);
        var candidates = [lowered, normalized];
        candidates.forEach(function (value) {
            var base = value.replace(/[^a-z]+$/, "");
            if (base) {
                candidates.push(base);
            }
        });
        return candidates.some(function (value) {
            return commonPasswords.has(value);
        });
    }

    function findRepeatedRun(text) {
        for (var i = 0; i + 2 < text.length; i++) {
            if (text[i] === text[i + 1] && text[i] === text[i + 2]) {
                return text[i] + text[i] + text[i];
            }
        }
        return null;
    }

    function findSequentialRun(text) {
        var lowered = text.toLowerCase();
        for (var i = 0; i + 2 < lowered.length; i++) {
            var a = lowered.charCodeAt(i);
            var b = lowered.charCodeAt(i + 1);
            var c = lowered.charCodeAt(i + 2);
            var forward = (b - a === 1) && (c - b === 1);
            var backward = (b - a === -1) && (c - b === -1);
            if (!forward && !backward) {
                continue;
            }
            var chunk = lowered.slice(i, i + 3);
            var letters = lowered[i] >= "a" && lowered[i] <= "z" && lowered[i + 1] >= "a" && lowered[i + 1] <= "z" && lowered[i + 2] >= "a" && lowered[i + 2] <= "z";
            var digits = lowered[i] >= "0" && lowered[i] <= "9" && lowered[i + 1] >= "0" && lowered[i + 1] <= "9" && lowered[i + 2] >= "0" && lowered[i + 2] <= "9";
            if (letters || digits) {
                return chunk;
            }
        }
        return null;
    }

    function evaluatePassword(password, username) {
        var pw = typeof password === "string" ? password : "";
        var name = (typeof username === "string" ? username : "").trim().toLowerCase();
        var lowered = pw.toLowerCase();

        var blockers = [];
        if (pw.length < 8) {
            blockers.push("Use at least 8 characters.");
        }
        if (pw && isCommonPassword(lowered)) {
            blockers.push("Avoid common passwords, including simple number or symbol swaps.");
        }
        if (name.length >= 3 && lowered.indexOf(name) !== -1) {
            blockers.push("Do not use your username in the password.");
        }
        var repeated = findRepeatedRun(lowered);
        if (repeated) {
            blockers.push("Avoid repeated characters like '" + repeated + "'.");
        }
        var sequential = findSequentialRun(pw);
        if (sequential) {
            blockers.push("Avoid sequences like '" + sequential + "'.");
        }

        var lengthPoints = 0;
        if (pw.length >= 16) {
            lengthPoints = 3;
        } else if (pw.length >= 12) {
            lengthPoints = 2;
        } else if (pw.length >= 8) {
            lengthPoints = 1;
        }

        var hasLower = /[a-z]/.test(pw);
        var hasUpper = /[A-Z]/.test(pw);
        var hasDigit = /[0-9]/.test(pw);
        var hasOther = /[^A-Za-z0-9]/.test(pw);
        var score = lengthPoints + (hasLower ? 1 : 0) + (hasUpper ? 1 : 0) + (hasDigit ? 1 : 0) + (hasOther ? 1 : 0);

        var tips = blockers.slice();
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

        var level;
        if (blockers.length > 0 || score <= 3) {
            level = "weak";
        } else if (score <= 5) {
            level = "medium";
        } else {
            level = "strong";
        }

        return { level: level, score: score, tips: tips, valid: level !== "weak" };
    }

    var NAMES = { weak: "Weak", medium: "Medium", strong: "Strong" };

    function render() {
        var value = passwordInput.value;
        if (!value) {
            panel.setAttribute("data-level", "none");
            label.textContent = "Password strength: enter a password.";
            tipsList.textContent = "";
            return;
        }

        var username = usernameInput ? usernameInput.value : fixedUsername;
        var result = evaluatePassword(value, username);
        // CSS uses data-level to set the bar width and colour. This keeps
        // the page free of inline styles, so the CSP can stay strict.
        panel.setAttribute("data-level", result.level);
        label.textContent = "Password strength: " + NAMES[result.level];

        tipsList.textContent = "";
        result.tips.forEach(function (tip) {
            var item = document.createElement("li");
            item.textContent = tip;
            tipsList.appendChild(item);
        });
    }

    passwordInput.addEventListener("input", render);
    if (usernameInput) {
        usernameInput.addEventListener("input", render);
    }
    render();

    // Let the change-password page update the username after /api/account.
    window.SecurePasswordStrength = {
        setUsername: function (name) {
            fixedUsername = String(name || "");
            panel.setAttribute("data-username", fixedUsername);
            render();
        }
    };
})();
