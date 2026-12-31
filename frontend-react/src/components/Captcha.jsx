import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { api, apiUrl } from "../lib/api.js";

const KINDS = [
    { kind: "text", label: "Text code" },
    { kind: "image", label: "Pick image" },
    { kind: "swipe", label: "Swipe puzzle" },
];
const CHOICES = ["A", "B", "C", "D"];

const Captcha = forwardRef(function Captcha({ onNewChallenge }, ref) {
    const [kind, setKind] = useState("text");
    const [data, setData] = useState(null);
    const [answer, setAnswer] = useState("");
    const [pieceX, setPieceX] = useState(0);
    const [status, setStatus] = useState("Getting a new challenge...");
    const [busy, setBusy] = useState(false);
    const busyRef = useRef(false);
    const stateRef = useRef({ kind: "text", token: null });
    stateRef.current = { kind, token: data ? data.token : null };

    async function loadCaptcha(nextKind, previousToken) {
        if (busyRef.current) {
            return;
        }
        busyRef.current = true;
        setBusy(true);
        setStatus("Getting a new challenge...");

        try {
            const result = await api.post("/api/captcha/new", {
                kind: nextKind,
                previous_token: previousToken || null,
            });

            if (!result.ok || !result.data || !result.data.token) {
                const reason =
                    result.data && typeof result.data.error === "string"
                        ? result.data.error
                        : "Could not get a new challenge. Reload the page and try again.";
                setStatus(reason);
            } else {
                const next = result.data;
                setKind(next.kind);
                setData(next);
                setAnswer(next.kind === "swipe" ? "0" : "");
                setPieceX(0);
                setStatus("Challenge ready.");
                if (onNewChallenge) {
                    onNewChallenge();
                }
            }
        } catch {
            setStatus("Could not get a new challenge. Reload the page and try again.");
        } finally {
            busyRef.current = false;
            setBusy(false);
        }
    }

    useEffect(() => {
        loadCaptcha("text", null);
        // Run once when the widget first appears.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    useImperativeHandle(ref, () => ({
        read: () => ({
            kind: stateRef.current.kind,
            token: stateRef.current.token || "",
            answer: answer.trim(),
        }),
        reload: () => loadCaptcha(stateRef.current.kind, stateRef.current.token),
    }));

    function chooseKind(nextKind) {
        if (nextKind === kind && data) {
            return;
        }
        if (onNewChallenge) {
            onNewChallenge();
        }
        loadCaptcha(nextKind, data ? data.token : null);
    }

    function refresh() {
        if (onNewChallenge) {
            onNewChallenge();
        }
        loadCaptcha(kind, data ? data.token : null);
    }

    function pickChoice(choice) {
        setAnswer(choice);
    }

    function slide(value) {
        setAnswer(value);
        setPieceX(Number(value));
    }

    const isText = kind === "text";
    const isImage = kind === "image";
    const isSwipe = kind === "swipe";
    const ready = isSwipe ? Number(answer) > 0 : answer.trim().length > 0;

    const refreshButton = (
        <button
            type="button"
            className="captcha-refresh"
            aria-label="Get a new challenge"
            title="Get a new challenge"
            disabled={busy}
            onClick={refresh}
        >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M20 12a8 8 0 10-2.6 5.9" />
                <path d="M20 5.5V12h-6.2" />
            </svg>
        </button>
    );

    return (
        <fieldset className="captcha-box">
            <legend className="sr-only">CAPTCHA verification</legend>

            <div className="captcha-head">
                <span className="captcha-title" aria-hidden="true">CAPTCHA Verification</span>
                <span className={"captcha-badge" + (ready ? " is-ready" : "")}>
                    {ready ? "\u2713 Ready" : "Required"}
                </span>
            </div>

            <div className="captcha-tabs" role="tablist" aria-label="CAPTCHA type">
                {KINDS.map((item) => (
                    <button
                        key={item.kind}
                        type="button"
                        role="tab"
                        aria-selected={kind === item.kind}
                        className={"captcha-tab" + (kind === item.kind ? " is-active" : "")}
                        disabled={busy}
                        onClick={() => chooseKind(item.kind)}
                    >
                        {item.label}
                    </button>
                ))}
            </div>

            <p className="captcha-prompt">{data ? data.prompt : "Loading challenge..."}</p>

            <div className={"captcha-row" + (isText ? "" : " is-single")}>
                <div className="captcha-stage" hidden={isSwipe}>
                    {data && (
                        <img
                            className="captcha-image"
                            alt={isText ? "Text CAPTCHA image" : "Four shapes in cells A to D"}
                            draggable="false"
                            src={apiUrl(data.imageUrl)}
                        />
                    )}
                    {refreshButton}
                </div>

                <div className="captcha-answer-row" hidden={!isText}>
                    <label htmlFor="captcha-answer">Type the characters</label>
                    <input
                        type="text"
                        id="captcha-answer"
                        name="captcha_answer"
                        maxLength="12"
                        autoComplete="off"
                        autoCapitalize="characters"
                        spellCheck="false"
                        placeholder="Enter code"
                        value={isText ? answer : ""}
                        onChange={(event) => setAnswer(event.target.value)}
                    />
                </div>
            </div>

            <div className="captcha-choices" role="group" aria-label="Pick the correct cell" hidden={!isImage}>
                {CHOICES.map((choice) => (
                    <button
                        key={choice}
                        type="button"
                        className={"choice-button" + (answer === choice ? " is-selected" : "")}
                        aria-pressed={answer === choice}
                        onClick={() => pickChoice(choice)}
                    >
                        {choice}
                    </button>
                ))}
            </div>

            <div className="swipe-panel" hidden={!isSwipe}>
                <div
                    className="swipe-stage"
                    style={{
                        width: (data && Number(data.width)) || 280,
                        height: (data && Number(data.height)) || 160,
                    }}
                >
                    {data && isSwipe && (
                        <>
                            <img
                                className="swipe-background"
                                alt="Swipe puzzle picture with a hole"
                                draggable="false"
                                src={apiUrl(data.imageUrl)}
                            />
                            <img
                                className="swipe-piece"
                                alt=""
                                draggable="false"
                                src={apiUrl(data.pieceUrl)}
                                style={{
                                    width: Number(data.pieceSize) || 56,
                                    height: Number(data.pieceSize) || 56,
                                    top: Number(data.pieceY) || 0,
                                    transform: "translateX(" + pieceX + "px)",
                                }}
                            />
                        </>
                    )}
                </div>
                <input
                    type="range"
                    className="swipe-range"
                    min="0"
                    max={String((data && Number(data.maxSlide)) || 224)}
                    step="1"
                    value={answer === "" ? "0" : answer}
                    aria-label="Slide the puzzle piece into the hole"
                    onChange={(event) => slide(event.target.value)}
                />
                <p className="help">Drag the slider until the piece fills the dark hole.</p>
            </div>

            <div className="captcha-actions">
                <span className="captcha-status" role="status" aria-live="polite">{status}</span>
                <span className="captcha-note">Each challenge works once and expires after 3 minutes.</span>
            </div>
        </fieldset>
    );
});

export default Captcha;
