import WaitingRoom from "./WaitingRoom";
import AdminDashboard from "./AdminDashboard";
import ClientDashboard from "./ClientDashboard";

function App() {
  // Simple router switch based on the URL pathname
  const path = window.location.pathname.replace(/\/+$/, "") || "/";

  if (path === "/admin") {
    return <AdminDashboard />;
  }

  if (path === "/dashboard" || path === "/client") {
    return <ClientDashboard />;
  }

  return <WaitingRoom />;
}

export default App;
