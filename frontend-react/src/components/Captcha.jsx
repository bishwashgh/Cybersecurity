import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { api } from "../lib/api.js";

const SCRIPT_ID = "google-recaptcha-script";
let scriptPromise = null;

function loadRecaptchaScript() {
    if (scriptPromise) {
        return scriptPromise;
    }
    scriptPromise = new Promise((resolve, reject) => {
        if (window.grecaptcha && window.grecaptcha.render) {
            resolve();
            return;
        }
        const existing = document.getElementById(SCRIPT_ID);
        if (existing) {
            existing.addEventListener("load", () => resolve(), { once: true });
            existing.addEventListener("error", () => reject(new Error("load")), { once: true });
            return;
        }
        const script = document.createElement("script");
        script.id = SCRIPT_ID;
        script.src = "https://www.google.com/recaptcha/api.js?render=explicit";
        script.async = true;
        script.defer = true;
        script.onload = () => resolve();
        script.onerror = () => reject(new Error("load"));
        document.head.appendChild(script);
    });
    return scriptPromise;
}

const Captcha = forwardRef(function Captcha({ onNewChallenge }, ref) {
    const containerRef = useRef(null);
    const widgetIdRef = useRef(null);
    const tokenRef = useRef("");
    const [ready, setReady] = useState(false);
    const [status, setStatus] = useState("Loading human check...");
    const [error, setError] = useState("");

    useEffect(() => {
        let active = true;

        async function start() {
            const configResult = await api.get("/api/config");
            const siteKey =
                configResult.ok && configResult.data
                    ? String(configResult.data.recaptchaSiteKey || "").trim()
                    : "";
            if (!active) {
                return;
            }
            if (!siteKey) {
                setError("Human check is not set up on the server yet. Try again later.");
                setStatus("");
                return;
            }

            try {
                await loadRecaptchaScript();
            } catch {
                if (active) {
                    setError("Could not load Google reCAPTCHA. Check your connection and reload the page.");
                    setStatus("");
                }
                return;
            }
            if (!active) {
                return;
            }

            function waitForApi() {
                if (!active) {
                    return;
                }
                if (!window.grecaptcha || !window.grecaptcha.render) {
                    window.setTimeout(waitForApi, 150);
                    return;
                }
                try {
                    widgetIdRef.current = window.grecaptcha.render(containerRef.current, {
                        sitekey: siteKey,
                        callback: (token) => {
                            tokenRef.current = token;
                            setReady(true);
                            setStatus("");
                            setError("");
                            if (onNewChallenge) {
                                onNewChallenge();
                            }
                        },
                        "expired-callback": () => {
                            tokenRef.current = "";
                            setReady(false);
                            setStatus("The human check expired. Complete it again.");
                        },
                        "error-callback": () => {
                            tokenRef.current = "";
                            setReady(false);
                            setError("The human check failed. Reload the page and try again.");
                        },
                    });
                    setStatus("");
                } catch {
                    setError("Could not start Google reCAPTCHA. Reload the page and try again.");
                    setStatus("");
                }
            }
            waitForApi();
        }

        start();
        return () => {
            active = false;
        };
        // Run once when the widget first appears.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    useImperativeHandle(ref, () => ({
        read: () => ({ token: tokenRef.current || "" }),
        reload: () => {
            tokenRef.current = "";
            setReady(false);
            setError("");
            if (widgetIdRef.current !== null && window.grecaptcha && window.grecaptcha.reset) {
                try {
                    window.grecaptcha.reset(widgetIdRef.current);
                } catch {
                    // The widget may not be ready yet.
                }
            }
        },
    }));

    return (
        <fieldset className="captcha-box">
            <legend className="sr-only">Human check</legend>
            <div className="captcha-head">
                <span className="captcha-title">Human check</span>
                <span className={"captcha-badge" + (ready ? " is-ready" : "")}>
                    {ready ? "Ready" : "Required"}
                </span>
            </div>
            <div className="recaptcha-slot" ref={containerRef}></div>
            {error && <p className="error" role="alert">{error}</p>}
            <span className="captcha-status" role="status" aria-live="polite">{status}</span>
        </fieldset>
    );
});

export default Captcha;
