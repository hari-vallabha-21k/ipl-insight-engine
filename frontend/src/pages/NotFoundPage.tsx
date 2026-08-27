import { Link } from "react-router-dom";
import { Card, Eyebrow } from "@/components/ui";

export function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] items-center justify-center">
      <Card className="max-w-md p-10 text-center">
        <Eyebrow>404</Eyebrow>
        <h1 className="mt-3 font-mono text-stat-lg font-semibold text-ink">Out for a duck</h1>
        <p className="mt-2 text-ink-muted">That page isn't in our scorebook. Let's get you back to the action.</p>
        <Link
          to="/"
          className="mt-6 inline-block rounded-lg bg-signal px-5 py-2.5 text-sm font-semibold text-white transition-opacity hover:opacity-90"
        >
          Back to dashboard
        </Link>
      </Card>
    </div>
  );
}
