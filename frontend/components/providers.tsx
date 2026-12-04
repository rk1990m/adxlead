"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ApiError, api, ensureCsrf, setCsrf } from "@/lib/api";
import type { Me } from "@/lib/api";
import { FeedbackProvider } from "./ui/feedback";

const AuthCtx = createContext<{ me: Me | null; refresh: () => Promise<Me | null>; logout: () => Promise<void> }>({
  me: null, refresh: async () => null, logout: async () => {},
});
export const useAuth = () => useContext(AuthCtx);

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: true,
        retry: (n, e) => !(e instanceof ApiError && [401, 403, 404].includes(e.status)) && n < 2,
      },
    },
  }));
  const [me, setMe] = useState<Me | null>(null);
  const router = useRouter();
  const path = usePathname();

  const refresh = useCallback(async () => {
    try {
      const m = await ensureCsrf();
      setMe(m);
      return m;
    } catch {
      setMe(null);
      return null;
    }
  }, []);

  const logout = useCallback(async () => {
    await api.post("/auth/logout").catch(() => {});
    setCsrf(null);
    client.clear();
    setMe(null);
    router.replace("/login");
  }, [client, router]);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    const onUnauth = () => {
      setMe((m) => (m ? { ...m, authenticated: false } : m));
      if (!window.location.pathname.startsWith("/login")) {
        router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}&expired=1`);
      }
    };
    window.addEventListener("adx:unauthorized", onUnauth);
    return () => window.removeEventListener("adx:unauthorized", onUnauth);
  }, [router, path]);

  return (
    <QueryClientProvider client={client}>
      <AuthCtx.Provider value={{ me, refresh, logout }}>
        <FeedbackProvider>{children}</FeedbackProvider>
      </AuthCtx.Provider>
    </QueryClientProvider>
  );
}
