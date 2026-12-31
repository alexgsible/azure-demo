import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import Projections from "./Projections.jsx";
import "./styles.css";

const Page = window.location.pathname.startsWith("/projections") ? Projections : App;
createRoot(document.getElementById("root")).render(<Page />);
