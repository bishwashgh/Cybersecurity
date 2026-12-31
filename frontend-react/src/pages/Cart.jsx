import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";
import { formatPrice } from "./Store.jsx";

const EMPTY_SHIPPING = {
    full_name: "",
    address_line: "",
    city: "",
    postal_code: "",
    country: "",
};

const SHIPPING_FIELDS = [
    { name: "full_name", label: "Full name", autoComplete: "name", placeholder: "Alice Morgan" },
    {
        name: "address_line",
        label: "Street address",
        autoComplete: "street-address",
        placeholder: "12 Oak Street",
    },
    { name: "city", label: "City", autoComplete: "address-level2", placeholder: "Bristol" },
    { name: "postal_code", label: "Postal code", autoComplete: "postal-code", placeholder: "BS1 4TX" },
    { name: "country", label: "Country", autoComplete: "country-name", placeholder: "United Kingdom" },
];

export default function Cart() {
    useTitle("Your cart | AegisID");
    const navigate = useNavigate();
    const [cart, setCart] = useState(null);
    const [quantities, setQuantities] = useState({});
    const [shipping, setShipping] = useState(EMPTY_SHIPPING);
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [busyId, setBusyId] = useState(null);
    const [placing, setPlacing] = useState(false);

    function applyCart(data) {
        const nextCart = data || { items: [], totalCents: 0, count: 0 };
        setCart(nextCart);
        const nextQuantities = {};
        (nextCart.items || []).forEach((item) => {
            nextQuantities[item.productId] = item.quantity;
        });
        setQuantities(nextQuantities);
    }

    useEffect(() => {
        let active = true;
        api.get("/api/store/cart").then((result) => {
            if (!active) {
                return;
            }
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (result.ok && result.data) {
                applyCart(result.data);
            } else {
                setError("Could not load your cart. Reload the page and try again.");
            }
        });
        return () => {
            active = false;
        };
        // Run once when the page opens.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    function setQuantity(productId, value) {
        setQuantities((current) => ({ ...current, [productId]: value }));
    }

    async function updateItem(productId) {
        setMessage("");
        setError("");
        setErrors({});
        setBusyId(productId);
        try {
            const quantity = Number(quantities[productId]);
            const result = await api.post("/api/store/cart", {
                product_id: productId,
                quantity: Number.isInteger(quantity) ? quantity : 0,
            });
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (result.ok && result.data) {
                applyCart(result.data);
                return;
            }
            const fieldErrors = (result.data && result.data.errors) || {};
            setErrors(fieldErrors);
            setError(
                fieldErrors.quantity ||
                    (result.data && result.data.error) ||
                    "Could not update the item. Try again."
            );
        } finally {
            setBusyId(null);
        }
    }

    async function removeItem(productId) {
        setMessage("");
        setError("");
        setErrors({});
        setBusyId(productId);
        try {
            const result = await api.post("/api/store/cart/remove", { product_id: productId });
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (result.ok && result.data) {
                applyCart(result.data);
                return;
            }
            setError(
                (result.data && result.data.error) || "Could not remove the item. Try again."
            );
        } finally {
            setBusyId(null);
        }
    }

    async function onSubmit(event) {
        event.preventDefault();
        setMessage("");
        setError("");
        setErrors({});
        setPlacing(true);
        try {
            const result = await api.post("/api/store/checkout", shipping);
            if (result.status === 401) {
                navigate("/login", { replace: true });
                return;
            }
            if (result.status === 201) {
                setMessage((result.data && result.data.message) || "Order placed.");
                applyCart((result.data && result.data.cart) || { items: [], totalCents: 0, count: 0 });
                setShipping(EMPTY_SHIPPING);
                return;
            }
            const fieldErrors = (result.data && result.data.errors) || {};
            if (Object.keys(fieldErrors).length) {
                setErrors(fieldErrors);
                setError("Please fix the problems marked below.");
            } else {
                setError(
                    (result.data && result.data.error) ||
                        "Could not place the order. Try again."
                );
            }
        } finally {
            setPlacing(false);
        }
    }

    const items = cart ? cart.items : [];

    return (
        <section aria-labelledby="cart-title">
            <header className="store-head">
                <div>
                    <p className="eyebrow">Checkout</p>
                    <h1 id="cart-title">Your cart</h1>
                    <p className="intro">
                        The server computes the total from the stored prices and checks the stock.
                    </p>
                </div>
                <div className="store-head-actions">
                    <Link className="button button-secondary button-small" to="/store">
                        Continue shopping
                    </Link>
                    <Link className="button button-ghost button-small" to="/orders">
                        Your orders
                    </Link>
                </div>
            </header>

            {message && <div className="alert alert-success" role="status">{message}</div>}
            {error && <div className="alert alert-error" role="alert">{error}</div>}

            {!cart && <div className="muted-box">Loading your cart...</div>}

            {cart && items.length === 0 && (
                <div className="muted-box">
                    Your cart is empty. <Link to="/store">Open the store</Link> to add a product.
                </div>
            )}

            {cart && items.length > 0 && (
                <div className="cart-layout">
                    <div className="cart-list">
                        {items.map((item) => (
                            <article className="cart-item" key={item.productId}>
                                <div className="cart-item-main">
                                    <h2>{item.name}</h2>
                                    <p className="help">
                                        {formatPrice(item.priceCents)} each &middot; {item.stock} in stock
                                    </p>
                                </div>
                                <div className="cart-item-controls">
                                    <label className="sr-only" htmlFor={"qty_" + item.productId}>
                                        Quantity for {item.name}
                                    </label>
                                    <input
                                        id={"qty_" + item.productId}
                                        type="number"
                                        min="1"
                                        max={Math.min(20, item.stock)}
                                        value={quantities[item.productId] ?? item.quantity}
                                        onChange={(event) =>
                                            setQuantity(item.productId, event.target.value)
                                        }
                                    />
                                    <button
                                        type="button"
                                        className="button button-secondary button-small"
                                        disabled={busyId === item.productId}
                                        onClick={() => updateItem(item.productId)}
                                    >
                                        Update
                                    </button>
                                    <button
                                        type="button"
                                        className="button button-ghost button-small"
                                        disabled={busyId === item.productId}
                                        onClick={() => removeItem(item.productId)}
                                    >
                                        Remove
                                    </button>
                                    <span className="cart-line-total">
                                        {formatPrice(item.lineTotalCents)}
                                    </span>
                                </div>
                            </article>
                        ))}
                        <p className="cart-total">
                            Order total <strong>{formatPrice(cart.totalCents)}</strong>
                        </p>
                    </div>

                    <form className="checkout-form panel-card" onSubmit={onSubmit} noValidate>
                        <h2>Shipping address</h2>
                        <p className="help">
                            Use letters, numbers, spaces and simple marks. The server checks each field.
                        </p>
                        {SHIPPING_FIELDS.map((field) => (
                            <div className="field" key={field.name}>
                                <label htmlFor={field.name}>{field.label}</label>
                                <input
                                    type="text"
                                    id={field.name}
                                    name={field.name}
                                    autoComplete={field.autoComplete}
                                    placeholder={field.placeholder}
                                    maxLength="120"
                                    required
                                    aria-invalid={errors[field.name] ? "true" : undefined}
                                    value={shipping[field.name]}
                                    onChange={(event) =>
                                        setShipping((current) => ({
                                            ...current,
                                            [field.name]: event.target.value,
                                        }))
                                    }
                                />
                                {errors[field.name] && (
                                    <p className="error">{errors[field.name]}</p>
                                )}
                            </div>
                        ))}
                        <button
                            type="submit"
                            className="button button-primary button-full"
                            disabled={placing}
                        >
                            {placing ? "Placing order..." : "Place order"}
                        </button>
                        <p className="help">
                            No card details are asked for. This shop is a demo.
                        </p>
                    </form>
                </div>
            )}
        </section>
    );
}
