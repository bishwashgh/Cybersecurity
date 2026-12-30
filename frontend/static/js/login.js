// Sign-in page.
(function () {
    "use strict";

    var form = document.getElementById("login-form");
    if (!form || !window.SecureApi) {
        return;
    }

    var formMessage = document.getElementById("form-message");
    var submitButton = document.getElementById("login-submit");
    var usernameInput = document.getElementById("username");
    var passwordInput = document.getElementById("password");

    function clearErrors() {
        formMessage.hidden = true;
        formMessage.textContent = "";
        Array.prototype.slice.call(form.querySelectorAll(".error")).forEach(function (node) {
            node.hidden = true;
            node.textContent = "";
        });
        [usernameInput, passwordInput].forEach(function (input) {
            input.removeAttribute("aria-invalid");
        });
    }

    function showMessage(text) {
        formMessage.textContent = text;
        formMessage.hidden = false;
    }

    function showFieldErrors(errors) {
        Object.keys(errors).forEach(function (field) {
            if (field === "form") {
                showMessage(errors[field]);
                return;
            }
            var node = document.getElementById("error-" + field);
            if (node) {
                node.textContent = errors[field];
                node.hidden = false;
            }
        });
        if (errors.username && usernameInput) {
            usernameInput.setAttribute("aria-invalid", "true");
        }
        if (errors.password && passwordInput) {
            passwordInput.setAttribute("aria-invalid", "true");
        }
    }

    // Show the lock settings from the backend config.
    window.SecureApi.get("/api/config").then(function (result) {
        if (!result.ok || !result.data) {
            return;
        }
        var attempts = document.getElementById("max-attempts");
        var lockout = document.getElementById("lockout-text");
        if (attempts && result.data.maxAttempts) {
            attempts.textContent = String(result.data.maxAttempts);
        }
        if (lockout && result.data.lockoutText) {
            lockout.textContent = result.data.lockoutText;
        }
    }).catch(function () { /* defaults already show */ });

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        clearErrors();

        submitButton.disabled = true;
        submitButton.textContent = "Signing in...";

        try {
            var result = await window.SecureApi.post("/api/login", {
                username: usernameInput.value,
                password: passwordInput.value
            });

            if (result.ok) {
                window.SecureApi.reset();
                window.location.href = "/app/account";
                return;
            }

            var errors = (result.data && result.data.errors) || {};
            if (result.data && result.data.error) {
                showMessage(result.data.error);
            } else if (Object.keys(errors).length) {
                showMessage("Please fix the problems marked below.");
                showFieldErrors(errors);
            } else {
                showMessage("Something went wrong. Try again in a moment.");
            }
        } catch (error) {
            showMessage("Network error. Check your connection and try again.");
        } finally {
            submitButton.disabled = false;
            submitButton.textContent = "Sign in";
        }
    });
})();
