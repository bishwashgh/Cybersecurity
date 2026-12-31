// Small helper for JSON calls to the API through the frontend proxy.
// It keeps the CSRF token, retries once if the session token rotates, and
// never puts the token in the page URL.

let csrfToken = null;

async function getCsrf(force) {
    if (!csrfToken || force) {
        let response;
        try {
            response = await fetch("/api/csrf", {
                credentials: "same-origin",
                headers: { Accept: "application/json" },
            });
        } catch {
            throw new Error(
                "Could not reach the server. Check your connection and try again."
            );
        }
        if (!response.ok) {
            let data = {};
            try {
                data = await response.json();
            } catch {
                data = {};
            }
            throw new Error(
                (data && data.error) ||
                    "The server is not available. Try again in a moment."
            );
        }
        const data = await response.json();
        csrfToken = data.csrfToken;
    }
    return csrfToken;
}

async function request(method, path, body, retried) {
    const headers = { Accept: "application/json" };
    const options = {
        method,
        credentials: "same-origin",
        headers,
    };

    if (method !== "GET") {
        try {
            headers["X-CSRF-Token"] = await getCsrf(false);
        } catch (error) {
            return {
                ok: false,
                status: 0,
                data: {
                    error:
                        (error && error.message) ||
                        "Could not start a secure session.",
                },
            };
        }
        if (body !== undefined) {
            headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(body);
        }
    }

    let response;
    try {
        response = await fetch(path, options);
    } catch {
        return {
            ok: false,
            status: 0,
            data: { error: "Network error. Check your connection and try again." },
        };
    }

    let data = {};
    try {
        data = await response.json();
    } catch {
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
        try {
            await getCsrf(true);
        } catch (error) {
            return {
                ok: false,
                status: 0,
                data: {
                    error:
                        (error && error.message) ||
                        "Could not start a secure session.",
                },
            };
        }
        return request(method, path, body, true);
    }

    return { ok: response.ok, status: response.status, data: data || {} };
}

export const api = {
    get: (path) => request("GET", path),
    post: (path, body) => request("POST", path, body),
    reset: () => {
        csrfToken = null;
    },
};
