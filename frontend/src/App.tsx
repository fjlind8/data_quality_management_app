import { Header } from "./components/Header";
import { BusinessUser } from "./pages/BusinessUser";
import { Steward } from "./pages/Steward";
import { useRole } from "./lib/store";

export default function App() {
  const role = useRole((s) => s.role);
  return (
    <div className="min-h-full">
      <Header />
      {role === "business" ? <BusinessUser /> : <Steward />}
    </div>
  );
}
