import { Link, NavLink, Outlet } from "react-router-dom";

export default function Layout() {
    const year = new Date().getFullYear();
    return (
        <>
            <a className="skip-link" href="#main-content">Skip to main content</a>

            <header className="site-header">
                <div className="header-inner">
                    <Link className="brand" to="/">
                        <svg className="brand-logo" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <path d="M12 3l7 3v6c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6l7-3z" />
                            <path d="M9 12l2 2 4-4" />
                        </svg>
                        <span>Aegis<span className="brand-accent">ID</span></span>
                    </Link>

                    <nav className="site-nav" aria-label="Main">
                        <NavLink to="/" end>Security</NavLink>
                        <NavLink to="/store">Store</NavLink>
                        <NavLink to="/cart">Cart</NavLink>
                        <NavLink to="/register">Create account</NavLink>
                        <NavLink to="/account">Account</NavLink>
                    </nav>

                    <Link className="header-action" to="/login">Sign In</Link>
                </div>
            </header>

            <main className="page" id="main-content">
                <Outlet />
            </main>

            <footer className="site-footer">
                <div className="footer-inner">
                    <p>&copy; {year} AegisID Security. All rights reserved.</p>
                    <nav className="footer-links" aria-label="Footer">
                        <Link to="/">Security overview</Link>
                        <Link to="/store">Store</Link>
                        <Link to="/cart">Cart</Link>
                        <Link to="/register">Create account</Link>
                        <Link to="/login">Sign in</Link>
                    </nav>
                </div>
            </footer>
        </>
    );
}
