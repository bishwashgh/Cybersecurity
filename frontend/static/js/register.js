// Registration page: form submit, CAPTCHA tabs and the three challenge widgets.
(function () {
    "use strict";

    var form = document.getElementById("register-form");
    if (!form || !window.SecureApi) {
        return;
    }

    var formMessage = document.getElementById("form-message");
    var submitButton = document.getElementById("register-submit");
    var usernameInput = document.getElementById("username");
    var passwordInput = document.getElementById("password");
    var confirmInput = document.getElementById("confirm_password");

    var tokenInput = document.getElementById("captcha-token");
    var answerInput = document.getElementById("captcha-answer");
    var answerRow = document.getElementById("captcha-answer-row");
    var answerLabel = document.getElementById("captcha-answer-label");
    var promptText = document.getElementById("captcha-prompt");
    var statusText = document.getElementById("captcha-status");
    var refreshButton = document.getElementById("captcha-refresh");

    var visual = document.getElementById("captcha-visual");
    var image = document.getElementById("captcha-image");
    var choices = document.getElementById("captcha-choices");
    var choiceButtons = Array.prototype.slice.call(choices.querySelectorAll("[data-choice]"));

    var swipePanel = document.getElementById("captcha-swipe");
    var swipeStage = document.getElementById("swipe-stage");
    var swipeBackground = document.getElementById("swipe-background");
    var swipePiece = document.getElementById("swipe-piece");
    var swipeRange = document.getElementById("swipe-range");

    var tabs = Array.prototype.slice.call(document.querySelectorAll("[data-captcha-kind]"));

    var state = { kind: "text", token: "", pieceY: 48 };

    function clearErrors() {
        formMessage.hidden = true;
        formMessage.textContent = "";
        Array.prototype.slice.call(form.querySelectorAll(".error")).forEach(function (node) {
            node.hidden = true;
            node.textContent = "";
        });
        [usernameInput, passwordInput, confirmInput, answerInput].forEach(function (input) {
            if (input) {
                input.removeAttribute("aria-invalid");
            }
        });
    }

    function showFormMessage(text) {
        formMessage.textContent = text;
        formMessage.hidden = false;
    }

    function showFieldErrors(errors) {
        Object.keys(errors).forEach(function (field) {
            if (field === "form") {
                showFormMessage(errors[field]);
                return;
            }
            var node = document.getElementById("error-" + field);
            if (node) {
                node.textContent = errors[field];
                node.hidden = false;
            }
            var inputs = {
                username: usernameInput,
                password: passwordInput,
                confirm_password: confirmInput,
                captcha: answerInput
            };
            if (inputs[field]) {
                inputs[field].setAttribute("aria-invalid", "true");
            }
        });
    }

    function setActiveTab(kind) {
        tabs.forEach(function (tab) {
            var active = tab.getAttribute("data-captcha-kind") === kind;
            tab.classList.toggle("is-active", active);
            tab.setAttribute("aria-selected", active ? "true" : "false");
        });
    }

    function clearChoices() {
        choiceButtons.forEach(function (button) {
            button.classList.remove("is-selected");
            button.setAttribute("aria-pressed", "false");
        });
    }

    function positionPiece(value) {
        swipePiece.style.transform = "translateX(" + Number(value) + "px)";
        swipePiece.style.top = state.pieceY + "px";
    }

    function applyCaptcha(data) {
        state.kind = data.kind;
        state.token = data.token;
        tokenInput.value = data.token;
        promptText.textContent = data.prompt || "";
        answerInput.value = "";
        answerInput.removeAttribute("aria-invalid");
        var captchaError = document.getElementById("error-captcha");
        if (captchaError) {
            captchaError.hidden = true;
            captchaError.textContent = "";
        }

        setActiveTab(data.kind);
        clearChoices();

        if (data.kind === "text") {
            visual.hidden = false;
            choices.hidden = true;
            swipePanel.hidden = true;
            answerRow.hidden = false;
            answerLabel.textContent = "Type the characters in the image";
            image.alt = "Text CAPTCHA image";
            image.src = data.imageUrl;
            answerInput.setAttribute("maxlength", "12");
        } else if (data.kind === "image") {
            visual.hidden = false;
            choices.hidden = false;
            swipePanel.hidden = true;
            answerRow.hidden = true;
            image.alt = "Four shapes in cells A to D";
            image.src = data.imageUrl;
            answerInput.value = "";
        } else {
            visual.hidden = true;
            choices.hidden = true;
            answerRow.hidden = true;
            swipePanel.hidden = false;
            state.pieceY = Number(data.pieceY) || 0;
            var size = Number(data.pieceSize) || 56;
            var maxSlide = Number(data.maxSlide) || 224;
            swipeStage.style.width = (Number(data.width) || 280) + "px";
            swipeStage.style.height = (Number(data.height) || 160) + "px";
            swipeBackground.src = data.imageUrl;
            swipePiece.src = data.pieceUrl;
            swipePiece.style.width = size + "px";
            swipePiece.style.height = size + "px";
            swipeRange.max = String(maxSlide);
            swipeRange.value = "0";
            positionPiece(0);
            answerInput.value = "0";
        }
        statusText.textContent = "Challenge ready.";
    }

    var loading = false;

    async function loadCaptcha(kind, previousToken) {
        if (loading) {
            return;
        }
        loading = true;
        refreshButton.disabled = true;
        tabs.forEach(function (tab) { tab.disabled = true; });
        statusText.textContent = "Getting a new challenge...";

        try {
            var result = await window.SecureApi.post("/api/captcha/new", {
                kind: kind,
                previous_token: previousToken || null
            });
            if (!result.ok || !result.data || !result.data.token) {
                statusText.textContent = "Could not get a new challenge. Reload the page and try again.";
                if (result.data && result.data.error) {
                    showFormMessage(result.data.error);
                }
                return;
            }
            applyCaptcha(result.data);
        } catch (error) {
            statusText.textContent = "Could not get a new challenge. Reload the page and try again.";
        } finally {
            loading = false;
            refreshButton.disabled = false;
            tabs.forEach(function (tab) { tab.disabled = false; });
        }
    }

    tabs.forEach(function (tab) {
        tab.addEventListener("click", function () {
            var kind = tab.getAttribute("data-captcha-kind");
            if (kind === state.kind && state.token) {
                return;
            }
            clearErrors();
            loadCaptcha(kind, state.token);
        });
    });

    refreshButton.addEventListener("click", function () {
        clearErrors();
        loadCaptcha(state.kind, state.token);
    });

    choiceButtons.forEach(function (button) {
        button.addEventListener("click", function () {
            var choice = button.getAttribute("data-choice");
            answerInput.value = choice;
            clearChoices();
            button.classList.add("is-selected");
            button.setAttribute("aria-pressed", "true");
        });
    });

    swipeRange.addEventListener("input", function () {
        answerInput.value = swipeRange.value;
        positionPiece(swipeRange.value);
    });

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        clearErrors();

        if (!tokenInput.value) {
            showFieldErrors({ captcha: "Wait for the challenge to load, then try again." });
            return;
        }
        var answer = answerInput.value.trim();
        if (!answer) {
            showFieldErrors({ captcha: "Complete the human check before you continue." });
            return;
        }

        submitButton.disabled = true;
        submitButton.textContent = "Creating account...";

        try {
            var result = await window.SecureApi.post("/api/register", {
                username: usernameInput.value,
                password: passwordInput.value,
                confirm_password: confirmInput.value,
                captcha_token: tokenInput.value,
                captcha_answer: answer
            });

            if (result.status === 201) {
                window.location.href = "/app/registered";
                return;
            }

            var errors = (result.data && result.data.errors) || {};
            if (result.data && result.data.error) {
                showFormMessage(result.data.error);
            } else if (Object.keys(errors).length) {
                if (!errors.form) {
                    showFormMessage("Please fix the problems marked below.");
                }
                showFieldErrors(errors);
            } else {
                showFormMessage("Something went wrong. Try again in a moment.");
            }

            // A CAPTCHA is single use. Get a fresh challenge of the same kind.
            var usedToken = tokenInput.value;
            await loadCaptcha(state.kind, usedToken);
        } catch (error) {
            showFormMessage("Network error. Check your connection and try again.");
        } finally {
            submitButton.disabled = false;
            submitButton.textContent = "Create account";
        }
    });

    // Start with a text-code challenge.
    loadCaptcha("text", null);
})();
