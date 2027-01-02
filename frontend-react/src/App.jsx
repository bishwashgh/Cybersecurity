import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout.jsx";
import GuestOnly from "./components/GuestOnly.jsx";
import Home from "./pages/Home.jsx";
import Register from "./pages/Register.jsx";
import Registered from "./pages/Registered.jsx";
import CheckEmail from "./pages/CheckEmail.jsx";
import VerifyEmail from "./pages/VerifyEmail.jsx";
import Login from "./pages/Login.jsx";
import Profile from "./pages/Profile.jsx";
import ChangePassword from "./pages/ChangePassword.jsx";
import Store from "./pages/Store.jsx";
import Cart from "./pages/Cart.jsx";
import Orders from "./pages/Orders.jsx";
import Admin from "./pages/Admin.jsx";

export default function App() {
    return (
        <Routes>
            <Route element={<Layout />}>
                <Route path="/" element={<Home />} />
                <Route path="/register" element={<GuestOnly><Register /></GuestOnly>} />
                <Route path="/registered" element={<Registered />} />
                <Route path="/check-email" element={<GuestOnly><CheckEmail /></GuestOnly>} />
                <Route path="/verify-email" element={<VerifyEmail />} />
                <Route path="/login" element={<GuestOnly><Login /></GuestOnly>} />
                <Route path="/profile" element={<Profile />} />
                <Route path="/account" element={<Navigate to="/profile" replace />} />
                <Route path="/change-password" element={<ChangePassword />} />
                <Route path="/store" element={<Store />} />
                <Route path="/cart" element={<Cart />} />
                <Route path="/orders" element={<Orders />} />
                <Route path="/admin" element={<Admin />} />
                <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
        </Routes>
    );
}
