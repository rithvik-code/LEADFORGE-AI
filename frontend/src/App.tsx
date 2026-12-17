import { useEffect } from "react";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./layouts/AppShell";
import { OverviewPage } from "./pages/OverviewPage";
import { LeadInboxPage } from "./pages/LeadInboxPage";
import { LeadDetailPage } from "./pages/LeadDetailPage";
import { QualificationPage } from "./pages/QualificationPage";
import { ConversationsPage } from "./pages/ConversationsPage";
import { HumanReviewPage } from "./pages/HumanReviewPage";
import { EvaluationPage } from "./pages/EvaluationPage";
import { WorkflowsPage } from "./pages/WorkflowsPage";
import { SystemPage } from "./pages/SystemPage";
import { SettingsPage } from "./pages/SettingsPage";
import { EmptyState } from "./components/ui";

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: "auto" });
  }, [pathname]);
  return null;
}

function NotFoundPage() {
  return (
    <div className="glass-panel p-6">
      <EmptyState
        title="Page not found"
        description="That route does not exist in LEADFORGE AI. Use the navigation to continue."
        action={<Link to="/" className="btn-primary">Return to Overview</Link>}
      />
    </div>
  );
}

export default function App() {
  return (
    <>
      <ScrollToTop />
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<OverviewPage />} />
          <Route path="leads" element={<LeadInboxPage />} />
          <Route path="leads/:id" element={<LeadDetailPage />} />
          <Route path="qualification" element={<QualificationPage />} />
          <Route path="conversations" element={<ConversationsPage />} />
          <Route path="reviews" element={<HumanReviewPage />} />
          <Route path="evaluation" element={<EvaluationPage />} />
          <Route path="workflows" element={<WorkflowsPage />} />
          <Route path="system" element={<SystemPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  );
}
