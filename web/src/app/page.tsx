"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Tenant } from "@/lib/api";

// Land on the first tenant the user can see.
export default function Home() {
  const router = useRouter();
  const [message, setMessage] = useState("Loading…");

  useEffect(() => {
    api<Tenant[]>("/tenants")
      .then((tenants) => {
        if (tenants.length === 0) setMessage("Your account has no client access yet.");
        else router.replace(`/t/${tenants[0].tenant_id}/leads`);
      })
      .catch((e: Error) => setMessage(e.message));
  }, [router]);

  return <div className="p-10 text-muted">{message}</div>;
}
