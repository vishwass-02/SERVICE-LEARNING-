import { lazy, Suspense, type ReactNode, useEffect, useRef } from "react";
import { BrowserRouter, MemoryRouter, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { isNative, initNativeShell } from "@/lib/native";

// The hosted demo (VITE_ARTIFACT build) runs in a sandboxed frame whose URL isn't ours: route in memory there.
const Router = import.meta.env.VITE_ARTIFACT ? MemoryRouter : BrowserRouter;

/** In the Android/iOS app: hardware back button goes back (exits from Home), status bar colour, splash. */
function NativeShell() {
  const nav = useNavigate();
  const loc = useLocation();
  const path = useRef(loc.pathname);
  path.current = loc.pathname;
  useEffect(() => {
    if (!isNative()) return;
    let cleanup: (() => void) | undefined;
    void initNativeShell({ back: () => nav(-1), atRoot: () => ["/", "/home", "/login", "/onboarding"].includes(path.current) })
      .then((c) => { cleanup = c; });
    return () => cleanup?.();
  }, [nav]);
  return null;
}
import AppShell from "@/components/AppShell";
import { Spinner } from "@/components/ui";
import { useSession } from "@/lib/session";
import Splash from "@/pages/Splash";
import Home from "@/pages/Home";

// Home and Splash ship in the main bundle; everything else loads on demand (NFR-6).
const Onboarding = lazy(() => import("@/pages/Onboarding"));
const Login = lazy(() => import("@/pages/Login"));
const Scan = lazy(() => import("@/pages/Scan"));
const Result = lazy(() => import("@/pages/Result"));
const Treatment = lazy(() => import("@/pages/Treatment"));
const Plants = lazy(() => import("@/pages/Plants"));
const PlantNew = lazy(() => import("@/pages/PlantNew"));
const PlantDetail = lazy(() => import("@/pages/PlantDetail"));
const PlantReport = lazy(() => import("@/pages/PlantReport"));
const QrSheet = lazy(() => import("@/pages/QrSheet"));
const QrResolve = lazy(() => import("@/pages/QrResolve"));
const History = lazy(() => import("@/pages/History"));
const Library = lazy(() => import("@/pages/Library"));
const DiseaseDetail = lazy(() => import("@/pages/DiseaseDetail"));
const Weather = lazy(() => import("@/pages/Weather"));
const Alerts = lazy(() => import("@/pages/Alerts"));
const Sensors = lazy(() => import("@/pages/Sensors"));
const Settings = lazy(() => import("@/pages/Settings"));
const Admin = lazy(() => import("@/pages/Admin"));
const NotFound = lazy(() => import("@/pages/NotFound"));

function RequireSession({ children }: { children: ReactNode }) {
  const { user } = useSession();
  return user ? <>{children}</> : <Navigate to="/" replace />;
}

export default function App() {
  return (
    <Router>
      <NativeShell />
      <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/" element={<Splash />} />
          <Route path="/onboarding" element={<Onboarding />} />
          <Route path="/login" element={<Login />} />
          <Route path="/plants/:id/report" element={<RequireSession><PlantReport /></RequireSession>} />
          <Route path="/plants/qr-sheet" element={<RequireSession><QrSheet /></RequireSession>} />
          <Route element={<RequireSession><AppShell /></RequireSession>}>
            <Route path="/home" element={<Home />} />
            <Route path="/scan" element={<Scan />} />
            <Route path="/result/:id" element={<Result />} />
            <Route path="/treatment/:diseaseId" element={<Treatment />} />
            <Route path="/plants" element={<Plants />} />
            <Route path="/plants/new" element={<PlantNew />} />
            <Route path="/plants/:id" element={<PlantDetail />} />
            <Route path="/p/:token" element={<QrResolve />} />
            <Route path="/history" element={<History />} />
            <Route path="/library" element={<Library />} />
            <Route path="/library/:id" element={<DiseaseDetail />} />
            <Route path="/weather" element={<Weather />} />
            <Route path="/alerts" element={<Alerts />} />
            <Route path="/sensors" element={<Sensors />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/admin" element={<Admin />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </Suspense>
    </Router>
  );
}
