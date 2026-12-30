// Refresh the CAPTCHA without reloading the page or clearing typed values.
// The server returns only a new token and image address, never the answer.
(function () {
    "use strict";

    var button = document.getElementById("refresh-captcha");
    if (!button) {
        return;
    }

    var image = document.getElementById("captcha-image");
    var tokenInput = document.getElementById("captcha-token");
    var answerInput = document.getElementById("captcha_answer");
    var csrfInput = document.getElementById("csrf-token");
    var status = document.getElementById("captcha-status");

    button.addEventListener("click", async function () {
        button.disabled = true;
        status.textContent = "Getting a new code...";

        try {
            var response = await fetch("/captcha/new", {
                method: "POST",
                headers: {
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrfInput.value
                },
                body: JSON.stringify({ previous_token: tokenInput.value })
            });

            if (!response.ok) {
                throw new Error("CAPTCHA refresh failed");
            }

            var data = await response.json();
            tokenInput.value = data.token;
            image.src = data.image_url;
            answerInput.value = "";
            answerInput.removeAttribute("aria-invalid");
            answerInput.focus();
            status.textContent = "A new code is ready.";
        } catch (error) {
            status.textContent = "Could not get a new code. Reload the page and try again.";
        } finally {
            button.disabled = false;
        }
    });
})();
