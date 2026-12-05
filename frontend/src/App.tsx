import { useEffect, useState } from "react";
import { Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { api } from "./lib/api/client";
import type { Evaluation } from "./lib/api/types";
import { readEvaluationIds, rememberEvaluation } from "./lib/evaluationStore";
import { DashboardPage } from "./pages/DashboardPage";
import { ConversationsPage } from "./pages/ConversationsPage";
import { NewConversationPage } from "./pages/NewConversationPage";
import { ConversationDetailPage } from "./pages/ConversationDetailPage";

export default function App() {
  const [evaluationIds, setEvaluationIds] = useState<Record<string, string>>(
    () => readEvaluationIds(),
  );
  const [evaluations, setEvaluations] = useState<Record<string, Evaluation>>(
    {},
  );

  useEffect(() => {
    let active = true;
    const ids = Object.values(evaluationIds);
    Promise.all(ids.map((id) => api.getEvaluation(id).catch(() => null))).then(
      (results) => {
        if (!active) return;
        setEvaluations(
          Object.fromEntries(
            results
              .filter((item): item is Evaluation => item !== null)
              .map((item) => [item.evaluation_id, item]),
          ),
        );
      },
    );
    return () => {
      active = false;
    };
  }, []);

  function saveEvaluation(evaluation: Evaluation) {
    setEvaluationIds(rememberEvaluation(evaluation));
    setEvaluations((current) => ({
      ...current,
      [evaluation.evaluation_id]: evaluation,
    }));
  }

  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route
          index
          element={
            <DashboardPage
              evaluations={evaluations}
              evaluationIds={evaluationIds}
            />
          }
        />
        <Route
          path="conversations"
          element={
            <ConversationsPage
              evaluations={evaluations}
              evaluationIds={evaluationIds}
            />
          }
        />
        <Route path="conversations/new" element={<NewConversationPage />} />
        <Route
          path="conversations/:conversationId"
          element={
            <ConversationDetailPage
              evaluations={evaluations}
              evaluationIds={evaluationIds}
              onEvaluation={saveEvaluation}
            />
          }
        />
        <Route
          path="*"
          element={
            <div className="panel error-panel">
              <div className="eyebrow">PAGE NOT FOUND</div>
              <h2>This page does not exist.</h2>
            </div>
          }
        />
      </Route>
    </Routes>
  );
}
