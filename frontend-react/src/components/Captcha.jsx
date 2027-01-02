import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { api } from "../lib/api.js";

const SCRIPT_ID = "google-recaptcha-script";
const ACTION = "register";
let scriptPromise = null;
let loadedSiteKey = "";

function loadRecaptchaScript(siteKey) {
    if (scriptPromise && loadedSiteKey === siteKey) {
        return scriptPromise;
    }
    scriptPromise = new Promise((resolve, reject) => {
        if (window.grecaptcha && window.grecaptcha.execute) {
            loadedSiteKey = siteKey;
            resolve();
            return;
        }
        const old = document.getElementById(SCRIPT_ID);
        if (old) {
            old.remove();
        }
        const script = document.createElement("script");
        script.id = SCRIPT_ID;
        script.src = `https://www.google.com/recaptcha/api.js?render=${encodeURIComponent(siteKey)}`;
        script.async = true;
        script.defer = true;
        script.onload = () => {
            loadedSiteKey = siteKey;
            resolve();
        };
        script.onerror = () => reject(new Error("load"));
        document.head.appendChild(script);
    });
    return scriptPromise;
}

function waitForRecaptchaReady() {
    return new Promise((resolve) => {
        function check() {
            if (window.grecaptcha && window.grecaptcha.ready) {
                window.grecaptcha.ready(() => resolve());
                return;
            }
            window.setTimeout(check, 150);
        }
        check();
    });
}

const Captcha = forwardRef(function Captcha(_props, ref) {
    const siteKeyRef = useRef("");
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
                await loadRecaptchaScript(siteKey);
                await waitForRecaptchaReady();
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
            siteKeyRef.current = siteKey;
            setReady(true);
            setStatus("Protected by Google reCAPTCHA. No checkbox is needed.");
            setError("");
        }

        start();
        return () => {
            active = false;
        };
        // Run once when the widget first appears.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    useImperativeHandle(ref, () => ({
        execute: async () => {
            const siteKey = siteKeyRef.current;
            setError("");
            if (!siteKey || !window.grecaptcha || !window.grecaptcha.execute) {
                setError("The human check is not ready. Reload the page and try again.");
                return "";
            }
            try {
                const token = await new Promise((resolve, reject) => {
                    window.grecaptcha.ready(() => {
                        window.grecaptcha
                            .execute(siteKey, { action: ACTION })
                            .then(resolve, reject);
                    });
                });
                tokenRef.current = token || "";
                return tokenRef.current;
            } catch {
                tokenRef.current = "";
                setError("The human check failed. Reload the page and try again.");
                return "";
            }
        },
        read: () => ({ token: tokenRef.current || "" }),
        reload: () => {
            tokenRef.current = "";
        },
    }));

    return (
        <fieldset className="captcha-box">
            <legend className="sr-only">Human check</legend>
            <div className="captcha-head">
                <span className="captcha-title">Human check</span>
                <span className={"captcha-badge" + (ready ? " is-ready" : "")}>
                    {ready ? "Protected" : "Required"}
                </span>
            </div>
            {error && <p className="error" role="alert">{error}</p>}
            <span className="captcha-status" role="status" aria-live="polite">{status}</span>
        </fieldset>
    );
});

export default Captcha;
