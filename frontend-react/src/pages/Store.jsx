import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api.js";
import { useTitle } from "../lib/useTitle.js";

export function formatPrice(cents) {
    return "$" + (Number(cents) / 100).toFixed(2);
}

export default function Store() {
    useTitle("Secure store | AegisID");
    const navigate = useNavigate();
    const [products, setProducts] = useState([]);
    const [loading, setLoading] = useState(true);
    const [signedIn, setSignedIn] = useState(true);
    const [cartCount, setCartCount] = useState(0);
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [busyId, setBusyId] = useState(null);

    useEffect(() => {
        let active = true;
        Promise.all([api.get("/api/store/products"), api.get("/api/store/cart")]).then(
            ([productResult, cartResult]) => {
                if (!active) {
                    return;
                }
                if (productResult.ok && productResult.data && Array.isArray(productResult.data.products)) {
                    setProducts(productResult.data.products);
                } else {
                    setError("Could not load the products. Reload the page and try again.");
                }
                if (cartResult.ok && cartResult.data) {
                    setCartCount(cartResult.data.count || 0);
                    setSignedIn(true);
                } else if (cartResult.status === 401) {
                    setSignedIn(false);
                }
                setLoading(false);
            }
        );
        return () => {
            active = false;
        };
    }, []);

    async function addToCart(product) {
        if (!signedIn) {
            navigate("/login");
            return;
        }
        setMessage("");
        setError("");
        setBusyId(product.id);
        try {
            const result = await api.post("/api/store/cart", {
                product_id: product.id,
                quantity: 1,
            });
            if (result.status === 401) {
                setSignedIn(false);
                navigate("/login");
                return;
            }
            if (result.ok && result.data) {
                setCartCount(result.data.count || 0);
                setSignedIn(true);
                setMessage(product.name + " added to your cart.");
                return;
            }
            const fieldErrors = (result.data && result.data.errors) || {};
            setError(
                fieldErrors.quantity ||
                    (result.data && result.data.error) ||
                    "Could not add the item. Try again."
            );
        } finally {
            setBusyId(null);
        }
    }

    return (
        <section aria-labelledby="store-title">
            <header className="store-head">
                <div>
                    <h1 id="store-title">Store</h1>
                    <p className="intro">
                        Six security products. Prices and stock come from the server, and your cart is linked to your account.
                    </p>
                </div>
                <div className="store-head-actions">
                    {signedIn ? (
                        <Link className="button button-primary button-small" to="/cart">
                            View cart ({cartCount})
                        </Link>
                    ) : (
                        <Link className="button button-primary button-small" to="/login">
                            Sign in to buy
                        </Link>
                    )}
                </div>
            </header>

            {message && <div className="alert alert-success" role="status">{message}</div>}
            {error && <div className="alert alert-error" role="alert">{error}</div>}
            {!signedIn && (
                <p className="muted-box">
                    You can see the products here. <Link to="/login">Sign in</Link> or{" "}
                    <Link to="/register">create an account</Link> to add items to your cart.
                </p>
            )}

            {loading && <div className="muted-box">Loading products...</div>}

            {!loading && (
                <div className="store-grid">
                    {products.map((product) => (
                        <article className="product-card" key={product.id}>
                            <div className="product-head">
                                <h2>{product.name}</h2>
                                <span className="product-price">{formatPrice(product.priceCents)}</span>
                            </div>
                            <p className="product-text">{product.description}</p>
                            <p className="stock-note">
                                {product.available ? product.stock + " in stock" : "Out of stock"}
                            </p>
                            <button
                                type="button"
                                className="button button-primary button-full button-small"
                                disabled={!product.available || busyId === product.id}
                                onClick={() => addToCart(product)}
                            >
                                {busyId === product.id ? "Adding..." : "Add to cart"}
                            </button>
                        </article>
                    ))}
                </div>
            )}

            <p className="switch">
                <button
                    type="button"
                    className="button button-ghost button-small"
                    onClick={() => navigate("/profile")}
                >
                    Back to your profile
                </button>
            </p>
        </section>
    );
}
