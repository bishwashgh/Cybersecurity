import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";
import { formatPrice } from "./Store.jsx";

export default function Orders() {
    useTitle("Your orders | AegisID");
    const navigate = useNavigate();
    const [orders, setOrders] = useState(null);
    const [error, setError] = useState("");

    useEffect(() => {
        let active = true;
        api.get("/api/store/orders").then((result) => {
            if (!active) {
                return;
            }
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (result.ok && result.data && Array.isArray(result.data.orders)) {
                setOrders(result.data.orders);
            } else {
                setError("Could not load your orders. Reload the page and try again.");
            }
        });
        return () => {
            active = false;
        };
        // Run once when the page opens.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    return (
        <section aria-labelledby="orders-title">
            <header className="store-head">
                <div>
                    <p className="eyebrow">Order history</p>
                    <h1 id="orders-title">Your orders</h1>
                    <p className="intro">Only your own orders appear here.</p>
                </div>
                <div className="store-head-actions">
                    <Link className="button button-secondary button-small" to="/store">
                        Open the store
                    </Link>
                    <Link className="button button-ghost button-small" to="/cart">
                        Your cart
                    </Link>
                </div>
            </header>

            {error && <div className="alert alert-error" role="alert">{error}</div>}
            {!orders && !error && <div className="muted-box">Loading your orders...</div>}

            {orders && orders.length === 0 && (
                <div className="muted-box">
                    You have no orders yet. <Link to="/store">Open the store</Link> to start.
                </div>
            )}

            {orders && orders.length > 0 && (
                <div className="order-list">
                    {orders.map((order) => (
                        <article className="order-card" key={order.id}>
                            <div className="section-head">
                                <h2>Order #{order.id}</h2>
                                <span className="status-pill is-on">{order.status}</span>
                            </div>
                            <p className="help">
                                Placed on{" "}
                                <time dateTime={order.createdAt}>
                                    {String(order.createdAt || "").slice(0, 16).replace("T", " ")} UTC
                                </time>
                            </p>
                            <ul className="order-items">
                                {(order.items || []).map((item, index) => (
                                    <li key={index}>
                                        <span>
                                            {item.name} &times; {item.quantity}
                                        </span>
                                        <span>{formatPrice(item.lineTotalCents)}</span>
                                    </li>
                                ))}
                            </ul>
                            <p className="cart-total">
                                Total <strong>{formatPrice(order.totalCents)}</strong>
                            </p>
                        </article>
                    ))}
                </div>
            )}
        </section>
    );
}
