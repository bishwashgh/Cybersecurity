// Change password page.
(function () {
    "use strict";

    var form = document.getElementById("change-form");
    if (!form || !window.SecureApi) {
        return;
    }

    var formMessage = document.getElementById("form-message");
    var submitButton = document.getElementById("change-submit");
    var usernameText = document.getElementById("change-username");
    var currentInput = document.getElementById("current_password");
    var newInput = document.getElementById("new_password");
    var confirmInput = document.getElementById("confirm_password");

    function clearErrors() {
        formMessage.hidden = true;
        formMessage.textContent = "";
        Array.prototype.slice.call(form.querySelectorAll(".error")).forEach(function (node) {
            node.hidden = true;
            node.textContent = "";
        });
        [currentInput, newInput, confirmInput].forEach(function (input) {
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
        var inputs = {
            current_password: currentInput,
            new_password: newInput,
            confirm_password: confirmInput
        };
        Object.keys(errors).forEach(function (field) {
            if (inputs[field]) {
                inputs[field].setAttribute("aria-invalid", "true");
            }
        });
    }

    // Load the signed-in username. Guests go to the sign-in page.
    window.SecureApi.get("/api/account").then(function (result) {
        if (result.status === 401) {
            window.location.replace("/app/login");
            return;
        }
        if (result.ok && result.data && result.data.username) {
            usernameText.textContent = result.data.username;
            if (window.SecurePasswordStrength) {
                window.SecurePasswordStrength.setUsername(result.data.username);
            }
        } else {
            usernameText.textContent = "your account";
        }
    }).catch(function () {
        usernameText.textContent = "your account";
    });

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        clearErrors();

        submitButton.disabled = true;
        submitButton.textContent = "Changing password...";

        try {
            var result = await window.SecureApi.post("/api/change-password", {
                current_password: currentInput.value,
                new_password: newInput.value,
                confirm_password: confirmInput.value
            });

            if (result.ok) {
                window.location.href = "/app/account?changed=1";
                return;
            }

            if (result.status === 401) {
                window.location.replace("/app/login");
                return;
            }

            var errors = (result.data && result.data.errors) || {};
            if (result.data && result.data.error) {
                showMessage(result.data.error);
            } else if (Object.keys(errors).length) {
                if (!errors.form) {
                    showMessage("Please fix the problems marked below.");
                }
                showFieldErrors(errors);
            } else {
                showMessage("Something went wrong. Try again in a moment.");
            }
        } catch (error) {
            showMessage("Network error. Check your connection and try again.");
        } finally {
            submitButton.disabled = false;
            submitButton.textContent = "Change password";
        }
    });
})();
