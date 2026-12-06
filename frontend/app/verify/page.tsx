"use client";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { AuthLayout } from "@/components/auth-layout";

export default function VerifyPage() {
  const [state, setState] = useState<"working" | "ok" | "bad">("working");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get("token") || "";
    window.history.replaceState(null, "", "/verify");            // don't keep the token in the address bar
    api.post("/auth/verify", { token }).then(() => setState("ok"))
      .catch((e) => { setMsg(e instanceof ApiError ? e.message : "Something went wrong."); setState("bad"); });
  }, []);
  return (
    <AuthLayout title={state === "ok" ? "Email confirmed" : state === "bad" ? "Link not valid" : "Confirming your email"}>
      {state === "working" && <p className="text-[15px] text-muted">One moment…</p>}
      {state === "ok" && <><p className="text-[15px] leading-relaxed text-muted">Thanks. You can log in now. While we check your account (usually within one working day), you can set up your business and first campaign; sending starts after approval.</p>
        <a href="/login" className="mt-6 inline-block text-[14px] font-medium text-pine hover:underline">Log in</a></>}
      {state === "bad" && <><p className="text-[15px] leading-relaxed text-muted">{msg}</p><a href="/login" className="mt-6 inline-block text-[14px] font-medium text-pine hover:underline">Go to log in</a></>}
    </AuthLayout>
  );
}
