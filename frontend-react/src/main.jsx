import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import { AuthProvider } from "./lib/auth.jsx";
import { apiUrl } from "./lib/api.js";
import "./styles.css";

// Wake the Python API while the page draws. A free host can sleep the API
// after a quiet period, and the first click would then wait for the wake-up.
// "no-cors" keeps the browser console quiet when the API is on another site.
fetch(apiUrl("/health"), { mode: "no-cors", cache: "no-store" }).catch(() => {});

createRoot(document.getElementById("root")).render(
    <BrowserRouter>
        <AuthProvider>
            <App />
        </AuthProvider>
    </BrowserRouter>
);
