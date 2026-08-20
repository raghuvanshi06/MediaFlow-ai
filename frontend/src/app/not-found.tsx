import Link from "next/link";
import { Button, EmptyState } from "@/components/ui";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-2xl py-16">
      <EmptyState
        title="Not found"
        description="That page does not exist in this workspace."
        action={
          <Link href="/">
            <Button variant="primary">Back to dashboard</Button>
          </Link>
        }
      />
    </div>
  );
}
