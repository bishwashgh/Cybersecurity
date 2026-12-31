import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../lib/auth.jsx";

// Sign-in and create-account pages are for guests only. A signed-in user
// goes back to the profile page. Check the server each time so an expired
// session does not keep the wrong state.
export default function GuestOnly({ children }) {
    const { user, loading, refresh } = useAuth();
    const [checking, setChecking] = useState(true);

    useEffect(() => {
        let active = true;
        refresh().finally(() => {
            if (active) {
                setChecking(false);
            }
        });
        return () => {
            active = false;
        };
    }, [refresh]);

    if (loading || checking) {
        return <div className="muted-box">Checking your session...</div>;
    }
    if (user) {
        return <Navigate to="/profile" replace />;
    }
    return children;
}
