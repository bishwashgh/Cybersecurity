// Small Node server for the React frontend service.
//
// It sends the built React files from dist/ to the browser. Calls to /api/*
// and /captcha/* go to the Python service at BACKEND_URL. The browser sees
// one site, so the session cookie and the CSRF token work without cross-site
// settings, and the Content-Security-Policy can stay strict ("'self'" only).
//
// GET /health answers for Render and for uptime checks. It also sends a
// background request to the Python /health, so one monitor wakes both
// services (a free Render web service sleeps after 15 minutes with no visits).

import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DIST_DIR = path.join(ROOT_DIR, "dist");
const PORT = Number(process.env.PORT) || 3000;
const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:5000";

const PROXY_PREFIXES = ["/api/", "/captcha/"];

const MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".map": "application/json; charset=utf-8",
};

const CONTENT_SECURITY_POLICY =
    "default-src 'self'; " +
    "img-src 'self' https://www.gstatic.com; " +
    "style-src 'self'; " +
    "script-src 'self' https://www.google.com/recaptcha/ https://www.gstatic.com/recaptcha/; " +
    "frame-src https://www.google.com/recaptcha/ https://recaptcha.google.com/recaptcha/; " +
    "connect-src 'self' https://www.google.com/recaptcha/; " +
    "object-src 'none'; " +
    "base-uri 'self'; " +
    "form-action 'self'; " +
    "frame-ancestors 'none'";

function setSecurityHeaders(res) {
    res.setHeader("Content-Security-Policy", CONTENT_SECURITY_POLICY);
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("X-Frame-Options", "DENY");
    res.setHeader("Referrer-Policy", "no-referrer");
    res.setHeader("Permissions-Policy", "camera=(), microphone=(), geolocation=()");
    if (process.env.RENDER) {
        res.setHeader("Strict-Transport-Security", "max-age=31536000");
    }
}

function wakeBackend() {
    let target;
    try {
        target = new URL("/health", BACKEND_URL);
    } catch {
        return;
    }
    const transport = target.protocol === "https:" ? https : http;
    const request = transport.request(
        {
            protocol: target.protocol,
            hostname: target.hostname,
            port: target.port || (target.protocol === "https:" ? 443 : 80),
            path: target.pathname,
            method: "GET",
            timeout: 15000,
        },
        (response) => {
            response.resume();
        }
    );
    request.on("timeout", () => request.destroy());
    request.on("error", () => {});
    request.end();
}

function sendJson(res, status, payload) {
    const body = Buffer.from(JSON.stringify(payload));
    res.writeHead(status, {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": body.length,
        "Cache-Control": "no-store",
    });
    res.end(body);
}

function sendFile(req, res, filePath, cacheControl) {
    fs.readFile(filePath, (error, content) => {
        if (error) {
            sendJson(res, 404, { status: "error", error: "Not found." });
            return;
        }
        const type = MIME_TYPES[path.extname(filePath).toLowerCase()] || "application/octet-stream";
        res.writeHead(200, {
            "Content-Type": type,
            "Content-Length": content.length,
            "Cache-Control": cacheControl,
        });
        if (req.method === "HEAD") {
            res.end();
            return;
        }
        res.end(content);
    });
}

function proxy(req, res) {
    let target;
    try {
        target = new URL(req.url, BACKEND_URL);
    } catch {
        sendJson(res, 502, { status: "error", error: "BACKEND_URL is not a valid URL." });
        return;
    }

    const headers = { ...req.headers };
    delete headers.connection;
    delete headers.host;
    headers.host = target.host;
    headers["x-forwarded-host"] = req.headers.host || "";
    headers["x-forwarded-proto"] = req.headers["x-forwarded-proto"] || "https";
    const remote = req.socket.remoteAddress || "";
    headers["x-forwarded-for"] = req.headers["x-forwarded-for"]
        ? req.headers["x-forwarded-for"] + ", " + remote
        : remote;

    const transport = target.protocol === "https:" ? https : http;
    const upstream = transport.request(
        {
            protocol: target.protocol,
            hostname: target.hostname,
            port: target.port || (target.protocol === "https:" ? 443 : 80),
            path: target.pathname + target.search,
            method: req.method,
            headers,
        },
        (upstreamRes) => {
            const responseHeaders = { ...upstreamRes.headers };
            delete responseHeaders.connection;
            delete responseHeaders["keep-alive"];
            delete responseHeaders["transfer-encoding"];
            res.writeHead(upstreamRes.statusCode || 502, responseHeaders);
            upstreamRes.pipe(res);
        }
    );

    upstream.on("error", (error) => {
        console.error("Proxy error:", req.method, req.url, "-", error.message);
        if (!res.headersSent) {
            sendJson(res, 502, {
                status: "error",
                error: "The server is not available. Try again in a moment.",
            });
        } else {
            res.end();
        }
    });

    req.pipe(upstream);
}

const server = http.createServer((req, res) => {
    if (req.url === undefined) {
        sendJson(res, 400, { status: "error", error: "Bad request." });
        return;
    }

    const url = new URL(req.url, "http://localhost");
    let pathname;
    try {
        pathname = decodeURIComponent(url.pathname);
    } catch {
        sendJson(res, 400, { status: "error", error: "Bad request." });
        return;
    }

    if (pathname === "/health") {
        setSecurityHeaders(res);
        wakeBackend();
        sendJson(res, 200, { status: "ok", service: "frontend" });
        return;
    }

    if (PROXY_PREFIXES.some((prefix) => pathname.startsWith(prefix))) {
        setSecurityHeaders(res);
        proxy(req, res);
        return;
    }

    if (req.method !== "GET" && req.method !== "HEAD") {
        setSecurityHeaders(res);
        sendJson(res, 405, { status: "error", error: "Method not allowed." });
        return;
    }

    setSecurityHeaders(res);

    const relative = path.normalize(pathname).replace(/^([/\\])+/, "");
    const filePath = path.join(DIST_DIR, relative);

    // The home page "/" gives relative "", so filePath is DIST_DIR itself.
    // Allow that, and block any path that leaves dist/.
    if (relative && !filePath.startsWith(DIST_DIR + path.sep)) {
        sendJson(res, 403, { status: "error", error: "Forbidden." });
        return;
    }

    if (relative && fs.existsSync(filePath) && fs.statSync(filePath).isFile()) {
        const cacheControl = relative.startsWith("assets" + path.sep)
            ? "public, max-age=31536000, immutable"
            : "no-store";
        sendFile(req, res, filePath, cacheControl);
        return;
    }

    // React Router pages such as /register or /account all use index.html.
    sendFile(req, res, path.join(DIST_DIR, "index.html"), "no-store");
});

server.listen(PORT, "0.0.0.0", () => {
    console.log(`Frontend service listening on port ${PORT}. Backend: ${BACKEND_URL}`);
});
