import { Link, NavLink, Outlet } from "react-router-dom";

export default function Layout() {
    const navClass = ({ isActive }) => (isActive ? undefined : undefined);
    return (
        <>
            <a className="skip-link" href="#main-content">Skip to main content</a>

            <header className="site-header">
                <div className="header-inner">
                    <Link className="brand" to="/">
                        <span className="brand-mark" aria-hidden="true">SR</span>
                        <span>Secure<span className="brand-accent">Register</span></span>
                    </Link>
                    <nav className="site-nav" aria-label="Main">
                        <NavLink to="/" end>Home</NavLink>
                        <NavLink to="/register">Register</NavLink>
                        <NavLink to="/login">Sign in</NavLink>
                        <NavLink to="/account" className={navClass}>Account</NavLink>
                    </nav>
                </div>
            </header>

            <main className="page" id="main-content">
                <Outlet />
            </main>

            <footer className="site-footer">
                <p>Cybersecurity course prototype &middot; Argon2id &middot; CAPTCHA &middot; Login lock</p>
            </footer>
        </>
    );
}
