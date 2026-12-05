import { FlaskConical } from "lucide-react";

/** Unmissable development-only banner; rendered only when the bundle was built with VITE_MOCK=1. */
export function MockBanner() {
  return (
    <div className="nb-mock-banner" role="status">
      <FlaskConical aria-hidden="true" />
      MOCK MODE · synthetic fixtures · no backend · no SFS data
    </div>
  );
}
