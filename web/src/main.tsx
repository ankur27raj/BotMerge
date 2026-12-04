import { createRoot } from "react-dom/client";
import { Dashboard } from "./owner";
import { Chat } from "./widget";
import "./style.css";

const match = location.pathname.match(/^\/widget\/([0-9a-f-]{36})\/?$/i);
createRoot(document.getElementById("root")!).render(
  match ? <Chat botId={match[1]} /> : <Dashboard />,
);
