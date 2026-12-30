// Small helper for JSON calls to the backend API through the frontend proxy.
// It keeps the CSRF token, retries once if the session token rotates, and
// never puts the token in the page URL.
(function () {
    "use strict";

    var csrfToken = null;

    async function getCsrf(force) {
        if (!csrfToken || force) {
            var response = await fetch("/api/csrf", {
                credentials: "same-origin",
                headers: { "Accept": "application/json" }
            });
            if (!response.ok) {
                throw new Error("Could not start a secure session.");
            }
            var data = await response.json();
            csrfToken = data.csrfToken;
        }
        return csrfToken;
    }

    async function request(method, path, body, retried) {
        var headers = { "Accept": "application/json" };
        var options = {
            method: method,
            credentials: "same-origin",
            headers: headers
        };

        if (method !== "GET") {
            headers["X-CSRF-Token"] = await getCsrf(false);
            if (body !== undefined) {
                headers["Content-Type"] = "application/json";
                options.body = JSON.stringify(body);
            }
        }

        var response;
        try {
            response = await fetch(path, options);
        } catch (error) {
            return { ok: false, status: 0, data: { error: "Network error. Check your connection and try again." } };
        }

        var data = {};
        try {
            data = await response.json();
        } catch (error) {
            data = {};
        }

        // The session may have changed after sign-in or sign-out. Get the new
        // CSRF token and try once more.
        if (
            response.status === 400 &&
            data &&
            typeof data.error === "string" &&
            data.error.indexOf("session has expired") !== -1 &&
            !retried
        ) {
            await getCsrf(true);
            return request(method, path, body, true);
        }

        return { ok: response.ok, status: response.status, data: data || {} };
    }

    window.SecureApi = {
        get: function (path) {
            return request("GET", path);
        },
        post: function (path, body) {
            return request("POST", path, body);
        },
        reset: function () {
            csrfToken = null;
        }
    };
})();
