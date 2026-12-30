// Account page: show the signed-in user and log out.
(function () {
    "use strict";

    if (!window.SecureApi) {
        return;
    }

    var loading = document.getElementById("account-loading");
    var details = document.getElementById("account-details");
    var formMessage = document.getElementById("form-message");
    var successMessage = document.getElementById("account-message");
    var usernameText = document.getElementById("account-username");
    var createdText = document.getElementById("account-created");
    var avatar = document.getElementById("account-avatar");
    var logoutButton = document.getElementById("logout-button");

    function showError(text) {
        formMessage.textContent = text;
        formMessage.hidden = false;
    }

    async function loadAccount() {
        try {
            var result = await window.SecureApi.get("/api/account");
            if (result.status === 401) {
                window.location.replace("/app/login");
                return;
            }
            if (!result.ok || !result.data || !result.data.username) {
                loading.textContent = "Could not load your account. Reload the page and try again.";
                return;
            }

            usernameText.textContent = result.data.username;
            avatar.textContent = result.data.username.charAt(0).toUpperCase();
            createdText.textContent = String(result.data.createdAt || "").slice(0, 10);
            loading.hidden = true;
            details.hidden = false;

            var params = new URLSearchParams(window.location.search);
            if (params.get("changed") === "1") {
                successMessage.textContent = "Password changed. Use your new password the next time you sign in.";
                successMessage.hidden = false;
                if (window.history && window.history.replaceState) {
                    window.history.replaceState({}, "", "/app/account");
                }
            }
        } catch (error) {
            loading.textContent = "Network error. Reload the page and try again.";
        }
    }

    if (logoutButton) {
        logoutButton.addEventListener("click", async function () {
            logoutButton.disabled = true;
            logoutButton.textContent = "Logging out...";
            try {
                var result = await window.SecureApi.post("/api/logout", {});
                if (!result.ok) {
                    showError((result.data && result.data.error) || "Could not log out. Try again.");
                    logoutButton.disabled = false;
                    logoutButton.textContent = "Log out";
                    return;
                }
                window.SecureApi.reset();
                window.location.href = "/app/login";
            } catch (error) {
                showError("Network error. Check your connection and try again.");
                logoutButton.disabled = false;
                logoutButton.textContent = "Log out";
            }
        });
    }

    loadAccount();
})();
