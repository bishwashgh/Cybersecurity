import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./api.js";

// One shared sign-in state for the whole site. The server session cookie is
// the source of truth: /api/account returns the user or 401.
const AuthContext = createContext({
    user: null,
    loading: true,
    refresh: async () => {},
    setUser: () => {},
});

export function AuthProvider({ children }) {
    const [user, setUser] = useState(null);
    const [loading, setLoading] = useState(true);

    const refresh = useCallback(async () => {
        const result = await api.get("/api/account");
        if (result.ok && result.data && result.data.username) {
            setUser(result.data);
        } else {
            setUser(null);
        }
        setLoading(false);
        return result;
    }, []);

    useEffect(() => {
        refresh();
    }, [refresh]);

    return (
        <AuthContext.Provider value={{ user, loading, refresh, setUser }}>
            {children}
        </AuthContext.Provider>
    );
}

export function useAuth() {
    return useContext(AuthContext);
}
