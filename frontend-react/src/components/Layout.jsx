import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";

export default function Layout() {
    const year = new Date().getFullYear();
    const navigate = useNavigate();
    const { user, loading, setUser } = useAuth();
    const [signingOut, setSigningOut] = useState(false);

    async function onSignOut() {
        if (signingOut) {
            return;
        }
        setSigningOut(true);
        const result = await api.post("/api/logout", {});
        setSigningOut(false);
        if (!result.ok) {
            navigate("/profile");
            return;
        }
        api.reset();
        setUser(null);
        navigate("/login");
    }

    return (
        <>
            <a className="skip-link" href="#main-content">Skip to main content</a>

            <header className="site-header">
                <div className="header-inner">
                    <Link className="brand" to="/">
                        <img
                            className="brand-logo"
                            src="/aegisid-logo.png"
                            alt="AegisID"
                        />
                    </Link>

                    <nav className="site-nav" aria-label="Main">
                        <NavLink to="/" end>Overview</NavLink>
                        <NavLink to="/store">Store</NavLink>
                        <NavLink to="/cart">Cart</NavLink>
                        {!loading && !user && (
                            <NavLink to="/register">Create account</NavLink>
                        )}
                        {user && (
                            <NavLink to="/profile">Profile</NavLink>
                        )}
                    </nav>

                    {!loading && (
                        user ? (
                            <button
                                type="button"
                                className="header-action"
                                disabled={signingOut}
                                onClick={onSignOut}
                            >
                                {signingOut ? "Signing out..." : "Sign out"}
                            </button>
                        ) : (
                            <Link className="header-action" to="/login">Sign in</Link>
                        )
                    )}
                </div>
            </header>

            <main className="page" id="main-content">
                <Outlet />
            </main>

            <footer className="site-footer">
                <div className="footer-inner">
                    <p className="footer-brand">AegisID</p>
                    <p className="footer-note">
                        &copy; {year} AegisID. A university cybersecurity project.
                    </p>
                    <nav className="footer-links" aria-label="Footer">
                        <Link to="/store">Store</Link>
                        <Link to="/admin">Admin</Link>
                        {user ? (
                            <Link to="/profile">Profile</Link>
                        ) : (
                            <>
                                <Link to="/register">Create account</Link>
                                <Link to="/login">Sign in</Link>
                            </>
                        )}
                    </nav>
                </div>
            </footer>
        </>
    );
}
