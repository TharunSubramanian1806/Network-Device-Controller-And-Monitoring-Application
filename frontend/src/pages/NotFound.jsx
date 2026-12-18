import { Link } from "react-router-dom";
import EmptyState from "../components/EmptyState";

export default function NotFound() {
  return (
    <div className="wlc-card">
      <EmptyState
        iconClass="bi-compass"
        title="Page Not Found (404)"
        description="The requested page does not exist."
        action={
          <Link to="/" className="btn btn-primary btn-sm">
            Return to Dashboard
          </Link>
        }
      />
    </div>
  );
}
