import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";
import PasswordInput from "../components/PasswordInput.jsx";
import { formatPrice } from "./Store.jsx";

const TABS = [
    { id: "overview", label: "Overview" },
    { id: "users", label: "Users" },
    { id: "orders", label: "Orders" },
    { id: "products", label: "Products" },
    { id: "security", label: "Security log" },
    { id: "pending", label: "Pending" },
];

const EMPTY_PRODUCT = {
    id: null,
    name: "",
    description: "",
    priceCents: "",
    stock: "",
};

function errorText(result, fallback) {
    const data = (result && result.data) || {};
    if (data.error) {
        return data.error;
    }
    if (data.errors) {
        const first = Object.values(data.errors).find(Boolean);
        if (first) {
            return first;
        }
    }
    return fallback;
}

function shortTime(value) {
    return String(value || "").slice(0, 16).replace("T", " ");
}

export default function Admin() {
    useTitle("Admin dashboard | AegisID");
    const [checking, setChecking] = useState(true);
    const [adminEmail, setAdminEmail] = useState("");
    const [loginEmail, setLoginEmail] = useState("");
    const [loginPassword, setLoginPassword] = useState("");
    const [tab, setTab] = useState("overview");
    const [summary, setSummary] = useState(null);
    const [users, setUsers] = useState([]);
    const [orders, setOrders] = useState([]);
    const [products, setProducts] = useState([]);
    const [events, setEvents] = useState([]);
    const [pending, setPending] = useState([]);
    const [search, setSearch] = useState("");
    const [productForm, setProductForm] = useState(EMPTY_PRODUCT);
    const [notice, setNotice] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const [version, setVersion] = useState(0);

    useEffect(() => {
        let active = true;
        api.get("/api/admin/me").then((result) => {
            if (!active) {
                return;
            }
            if (result.ok && result.data && result.data.email) {
                setAdminEmail(result.data.email);
            } else if (result.status === 503) {
                setError(errorText(result, "Admin login is not configured."));
            }
        }).finally(() => {
            if (active) {
                setChecking(false);
            }
        });
        return () => {
            active = false;
        };
    }, []);

    useEffect(() => {
        if (!adminEmail) {
            return undefined;
        }
        let active = true;
        async function load() {
            setError("");
            let result;
            if (tab === "overview") {
                result = await api.get("/api/admin/summary");
                if (active && result.ok) {
                    setSummary(result.data);
                }
            } else if (tab === "users") {
                const query = search.trim()
                    ? "?search=" + encodeURIComponent(search.trim())
                    : "";
                result = await api.get("/api/admin/users" + query);
                if (active && result.ok) {
                    setUsers(result.data.users || []);
                }
            } else if (tab === "orders") {
                result = await api.get("/api/admin/orders");
                if (active && result.ok) {
                    setOrders(result.data.orders || []);
                }
            } else if (tab === "products") {
                result = await api.get("/api/admin/products");
                if (active && result.ok) {
                    setProducts(result.data.products || []);
                }
            } else if (tab === "security") {
                const query = search.trim()
                    ? "?search=" + encodeURIComponent(search.trim())
                    : "";
                result = await api.get("/api/admin/events" + query);
                if (active && result.ok) {
                    setEvents(result.data.events || []);
                }
            } else if (tab === "pending") {
                result = await api.get("/api/admin/pending");
                if (active && result.ok) {
                    setPending(result.data.pending || []);
                }
            }
            if (!active || !result) {
                return;
            }
            if (result.status === 401) {
                setAdminEmail("");
                setError("Admin session expired. Sign in again.");
            } else if (!result.ok) {
                setError(errorText(result, "Could not load the admin data."));
            }
        }
        load();
        return () => {
            active = false;
        };
    }, [adminEmail, tab, search, version]);

    async function onLogin(event) {
        event.preventDefault();
        setError("");
        setNotice("");
        setBusy(true);
        try {
            const result = await api.post("/api/admin/login", {
                email: loginEmail,
                password: loginPassword,
            });
            if (!result.ok) {
                setError(errorText(result, "Could not sign in as admin."));
                return;
            }
            api.reset();
            setAdminEmail(result.data.email || loginEmail);
            setLoginPassword("");
            setTab("overview");
            setVersion((value) => value + 1);
        } finally {
            setBusy(false);
        }
    }

    async function onLogout() {
        setBusy(true);
        setError("");
        const result = await api.post("/api/admin/logout", {});
        setBusy(false);
        if (!result.ok) {
            setError(errorText(result, "Could not sign out."));
            return;
        }
        api.reset();
        setAdminEmail("");
        setSummary(null);
        setUsers([]);
        setOrders([]);
        setProducts([]);
        setEvents([]);
        setPending([]);
        setNotice("");
    }

    async function runPost(path, payload, successText) {
        setBusy(true);
        setError("");
        setNotice("");
        try {
            const result = await api.post(path, payload);
            if (!result.ok) {
                setError(errorText(result, "That action failed. Try again."));
                return false;
            }
            setNotice((result.data && result.data.message) || successText);
            setVersion((value) => value + 1);
            return true;
        } finally {
            setBusy(false);
        }
    }

    async function deleteUser(user) {
        if (!window.confirm(`Delete user ${user.username} and all their data?`)) {
            return;
        }
        await runPost("/api/admin/users/delete", { user_id: user.id }, "User deleted.");
    }

    async function resetMfa(user) {
        if (!window.confirm(`Reset two-factor sign-in for ${user.username}?`)) {
            return;
        }
        await runPost("/api/admin/users/reset-mfa", { user_id: user.id }, "Two-factor sign-in reset.");
    }

    async function changeOrderStatus(orderId, status) {
        await runPost(
            "/api/admin/orders/status",
            { order_id: orderId, status },
            "Order status changed."
        );
    }

    async function saveProduct(event) {
        event.preventDefault();
        const payload = {
            id: productForm.id,
            name: productForm.name,
            description: productForm.description,
            priceCents: Number(productForm.priceCents),
            stock: Number(productForm.stock),
        };
        const saved = await runPost(
            "/api/admin/products/save",
            payload,
            "Product saved."
        );
        if (saved) {
            setProductForm(EMPTY_PRODUCT);
        }
    }

    function editProduct(product) {
        setProductForm({
            id: product.id,
            name: product.name,
            description: product.description,
            priceCents: String(product.priceCents),
            stock: String(product.stock),
        });
        setError("");
        setNotice("");
    }

    async function deleteProduct(product) {
        if (!window.confirm(`Delete product ${product.name}?`)) {
            return;
        }
        const deleted = await runPost(
            "/api/admin/products/delete",
            { product_id: product.id },
            "Product deleted."
        );
        if (deleted && productForm.id === product.id) {
            setProductForm(EMPTY_PRODUCT);
        }
    }

    async function deletePending(item) {
        if (!window.confirm(`Delete pending registration for ${item.email}?`)) {
            return;
        }
        await runPost("/api/admin/pending/delete", { id: item.id }, "Pending registration deleted.");
    }

    if (checking) {
        return <div className="muted-box">Checking admin session...</div>;
    }

    if (!adminEmail) {
        return (
            <section className="auth-card admin-auth" aria-labelledby="admin-login-title">
                <header className="card-head">
                    <h1 id="admin-login-title">Admin sign in</h1>
                    <p className="intro">
                        Use the admin email and password set in the server environment variables.
                    </p>
                </header>
                {error && <div className="alert alert-error" role="alert">{error}</div>}
                <form onSubmit={onLogin} noValidate>
                    <div className="field">
                        <label htmlFor="admin_email">Admin email</label>
                        <input
                            type="email"
                            id="admin_email"
                            name="admin_email"
                            autoComplete="username"
                            required
                            value={loginEmail}
                            onChange={(event) => setLoginEmail(event.target.value)}
                        />
                    </div>
                    <div className="field">
                        <label htmlFor="admin_password">Admin password</label>
                        <PasswordInput
                            id="admin_password"
                            name="admin_password"
                            autoComplete="current-password"
                            required
                            value={loginPassword}
                            onChange={(event) => setLoginPassword(event.target.value)}
                        />
                    </div>
                    <button type="submit" className="button button-primary button-full" disabled={busy}>
                        {busy ? "Signing in..." : "Sign in to admin"}
                    </button>
                </form>
                <p className="switch"><Link to="/">Back to AegisID</Link></p>
            </section>
        );
    }

    return (
        <section className="admin-page" aria-labelledby="admin-title">
            <header className="admin-head">
                <div>
                    <p className="home-kicker">Administration</p>
                    <h1 id="admin-title">Admin dashboard</h1>
                    <p className="intro">Signed in as {adminEmail}</p>
                </div>
                <div className="admin-head-actions">
                    <Link className="button button-secondary button-small" to="/">View site</Link>
                    <button
                        type="button"
                        className="button button-ghost button-small"
                        disabled={busy}
                        onClick={onLogout}
                    >
                        Sign out
                    </button>
                </div>
            </header>

            {notice && <div className="alert alert-success" role="status">{notice}</div>}
            {error && <div className="alert alert-error" role="alert">{error}</div>}

            <nav className="admin-tabs" aria-label="Admin sections">
                {TABS.map((item) => (
                    <button
                        key={item.id}
                        type="button"
                        className={"admin-tab" + (tab === item.id ? " is-active" : "")}
                        aria-current={tab === item.id ? "page" : undefined}
                        onClick={() => {
                            setTab(item.id);
                            setSearch("");
                            setNotice("");
                            setError("");
                        }}
                    >
                        {item.label}
                    </button>
                ))}
            </nav>

            {tab === "overview" && summary && (
                <>
                    <div className="admin-grid">
                        <div className="stat-card"><span>Users</span><strong>{summary.users}</strong></div>
                        <div className="stat-card"><span>Orders</span><strong>{summary.orders}</strong></div>
                        <div className="stat-card"><span>Revenue</span><strong>{formatPrice(summary.revenueCents)}</strong></div>
                        <div className="stat-card"><span>Products</span><strong>{summary.products}</strong></div>
                        <div className="stat-card"><span>Low stock</span><strong>{summary.lowStock}</strong></div>
                        <div className="stat-card"><span>Pending emails</span><strong>{summary.pendingVerifications}</strong></div>
                        <div className="stat-card"><span>Security events</span><strong>{summary.securityEvents}</strong></div>
                    </div>

                    <div className="admin-two-col">
                        <div className="panel-card">
                            <h2>Recent orders</h2>
                            {summary.recentOrders.length === 0 && <p className="help">No orders yet.</p>}
                            {summary.recentOrders.length > 0 && (
                                <div className="admin-table-wrap">
                                    <table className="admin-table">
                                        <thead><tr><th>Order</th><th>User</th><th>Total</th><th>Status</th></tr></thead>
                                        <tbody>
                                            {summary.recentOrders.map((order) => (
                                                <tr key={order.id}>
                                                    <td>#{order.id}</td>
                                                    <td>{order.username || "Deleted user"}</td>
                                                    <td>{formatPrice(order.totalCents)}</td>
                                                    <td>{order.status}</td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </div>
                        <div className="panel-card">
                            <h2>Recent security events</h2>
                            {summary.recentEvents.length === 0 && <p className="help">No events yet.</p>}
                            {summary.recentEvents.length > 0 && (
                                <ul className="activity-list">
                                    {summary.recentEvents.map((event) => (
                                        <li key={event.id}>
                                            <span className="activity-event">{event.event}</span>
                                            <span className="activity-detail">
                                                {event.username ? event.username : "Unknown user"}
                                                {event.detail ? " - " + event.detail : ""}
                                            </span>
                                            <time>{shortTime(event.at)}</time>
                                        </li>
                                    ))}
                                </ul>
                            )}
                        </div>
                    </div>
                </>
            )}

            {tab === "users" && (
                <div className="panel-card">
                    <div className="section-head">
                        <h2>Users</h2>
                        <span className="status-pill">{users.length} shown</span>
                    </div>
                    <div className="admin-search">
                        <input
                            type="text"
                            aria-label="Search users"
                            placeholder="Search username or email"
                            value={search}
                            onChange={(event) => setSearch(event.target.value)}
                        />
                    </div>
                    <div className="admin-table-wrap">
                        <table className="admin-table">
                            <thead>
                                <tr><th>User</th><th>Email</th><th>2FA</th><th>Orders</th><th>Created</th><th>Actions</th></tr>
                            </thead>
                            <tbody>
                                {users.map((user) => (
                                    <tr key={user.id}>
                                        <td><strong>{user.username}</strong><span className="admin-muted"> #{user.id}</span></td>
                                        <td>{user.email || "-"}</td>
                                        <td>{user.mfaEnabled ? "On" : "Off"}</td>
                                        <td>{user.orderCount}</td>
                                        <td>{shortTime(user.createdAt)}</td>
                                        <td>
                                            <div className="admin-actions">
                                                {user.mfaEnabled && (
                                                    <button type="button" className="button button-secondary button-small" disabled={busy} onClick={() => resetMfa(user)}>
                                                        Reset 2FA
                                                    </button>
                                                )}
                                                <button type="button" className="button button-ghost button-small admin-danger" disabled={busy} onClick={() => deleteUser(user)}>
                                                    Delete
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                    {users.length === 0 && <p className="help">No users match this search.</p>}
                </div>
            )}

            {tab === "orders" && (
                <div className="admin-table-wrap panel-card">
                    <div className="section-head">
                        <h2>Orders</h2>
                        <span className="status-pill">{orders.length} shown</span>
                    </div>
                    {orders.length === 0 && <p className="help">No orders yet.</p>}
                    {orders.map((order) => (
                        <article className="admin-order" key={order.id}>
                            <div className="section-head">
                                <h3>Order #{order.id}</h3>
                                <div className="admin-actions">
                                    <label className="sr-only" htmlFor={"status-" + order.id}>Order status</label>
                                    <select
                                        id={"status-" + order.id}
                                        className="admin-select"
                                        value={order.status}
                                        disabled={busy}
                                        onChange={(event) => changeOrderStatus(order.id, event.target.value)}
                                    >
                                        <option value="placed">placed</option>
                                        <option value="processing">processing</option>
                                        <option value="shipped">shipped</option>
                                        <option value="delivered">delivered</option>
                                        <option value="cancelled">cancelled</option>
                                    </select>
                                </div>
                            </div>
                            <p className="help">
                                {order.username || "Deleted user"} {order.email ? "(" + order.email + ")" : ""} - {shortTime(order.createdAt)} UTC - {formatPrice(order.totalCents)}
                            </p>
                            <p className="help">
                                Ship to: {order.shipping.fullName}, {order.shipping.addressLine}, {order.shipping.city} {order.shipping.postalCode}, {order.shipping.country}
                            </p>
                            <ul className="order-items">
                                {order.items.map((item, index) => (
                                    <li key={index}>
                                        <span>{item.name} x {item.quantity}</span>
                                        <span>{formatPrice(item.lineTotalCents)}</span>
                                    </li>
                                ))}
                            </ul>
                        </article>
                    ))}
                </div>
            )}

            {tab === "products" && (
                <div className="admin-two-col">
                    <div className="panel-card">
                        <h2>{productForm.id ? "Edit product #" + productForm.id : "Add product"}</h2>
                        <form className="admin-product-form" onSubmit={saveProduct} noValidate>
                            <div className="field">
                                <label htmlFor="product_name">Name</label>
                                <input
                                    type="text"
                                    id="product_name"
                                    maxLength="100"
                                    required
                                    value={productForm.name}
                                    onChange={(event) => setProductForm({ ...productForm, name: event.target.value })}
                                />
                            </div>
                            <div className="field">
                                <label htmlFor="product_description">Description</label>
                                <textarea
                                    id="product_description"
                                    rows="3"
                                    maxLength="500"
                                    required
                                    value={productForm.description}
                                    onChange={(event) => setProductForm({ ...productForm, description: event.target.value })}
                                />
                            </div>
                            <div className="admin-form-grid">
                                <div className="field">
                                    <label htmlFor="product_price">Price (cents)</label>
                                    <input
                                        type="number"
                                        id="product_price"
                                        min="1"
                                        required
                                        value={productForm.priceCents}
                                        onChange={(event) => setProductForm({ ...productForm, priceCents: event.target.value })}
                                    />
                                </div>
                                <div className="field">
                                    <label htmlFor="product_stock">Stock</label>
                                    <input
                                        type="number"
                                        id="product_stock"
                                        min="0"
                                        required
                                        value={productForm.stock}
                                        onChange={(event) => setProductForm({ ...productForm, stock: event.target.value })}
                                    />
                                </div>
                            </div>
                            <div className="admin-actions">
                                <button type="submit" className="button button-primary button-small" disabled={busy}>
                                    {busy ? "Saving..." : "Save product"}
                                </button>
                                {productForm.id && (
                                    <button type="button" className="button button-ghost button-small" onClick={() => setProductForm(EMPTY_PRODUCT)}>
                                        Cancel edit
                                    </button>
                                )}
                            </div>
                        </form>
                    </div>
                    <div className="panel-card">
                        <div className="section-head">
                            <h2>Products</h2>
                            <span className="status-pill">{products.length} total</span>
                        </div>
                        <div className="admin-table-wrap">
                            <table className="admin-table">
                                <thead><tr><th>Name</th><th>Price</th><th>Stock</th><th>Actions</th></tr></thead>
                                <tbody>
                                    {products.map((product) => (
                                        <tr key={product.id}>
                                            <td><strong>{product.name}</strong><span className="admin-muted"> #{product.id}</span></td>
                                            <td>{formatPrice(product.priceCents)}</td>
                                            <td>{product.stock}</td>
                                            <td>
                                                <div className="admin-actions">
                                                    <button type="button" className="button button-secondary button-small" onClick={() => editProduct(product)}>Edit</button>
                                                    <button type="button" className="button button-ghost button-small admin-danger" disabled={busy} onClick={() => deleteProduct(product)}>Delete</button>
                                                </div>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
            )}

            {tab === "security" && (
                <div className="panel-card">
                    <div className="section-head">
                        <h2>Security events</h2>
                        <span className="status-pill">{events.length} shown</span>
                    </div>
                    <div className="admin-search">
                        <input
                            type="text"
                            aria-label="Search security events"
                            placeholder="Search user, event or detail"
                            value={search}
                            onChange={(event) => setSearch(event.target.value)}
                        />
                    </div>
                    <div className="admin-table-wrap">
                        <table className="admin-table">
                            <thead><tr><th>Time</th><th>User</th><th>Event</th><th>Detail</th></tr></thead>
                            <tbody>
                                {events.map((event) => (
                                    <tr key={event.id}>
                                        <td>{shortTime(event.at)}</td>
                                        <td>{event.username || "-"}</td>
                                        <td><strong>{event.event}</strong></td>
                                        <td>{event.detail || "-"}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                    {events.length === 0 && <p className="help">No events match this search.</p>}
                </div>
            )}

            {tab === "pending" && (
                <div className="panel-card">
                    <div className="section-head">
                        <h2>Pending email verification</h2>
                        <span className="status-pill">{pending.length} shown</span>
                    </div>
                    <div className="admin-table-wrap">
                        <table className="admin-table">
                            <thead><tr><th>User</th><th>Email</th><th>Created</th><th>Expires</th><th>Action</th></tr></thead>
                            <tbody>
                                {pending.map((item) => (
                                    <tr key={item.id}>
                                        <td><strong>{item.username}</strong></td>
                                        <td>{item.email}</td>
                                        <td>{shortTime(item.createdAt)}</td>
                                        <td>{shortTime(new Date(item.expiresAt * 1000).toISOString())}</td>
                                        <td>
                                            <button type="button" className="button button-ghost button-small admin-danger" disabled={busy} onClick={() => deletePending(item)}>
                                                Delete
                                            </button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                    {pending.length === 0 && <p className="help">No pending registrations.</p>}
                </div>
            )}
        </section>
    );
}
