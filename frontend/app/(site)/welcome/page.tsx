import type { Metadata } from "next";
import { Welcome } from "./welcome";

export const metadata: Metadata = {
  title: "Check your email",
  description: "Your AdxLead account is created. Confirm your email address, then we check the account and email you when it can start.",
  robots: { index: false, follow: false },
};

export default function Page() {
  return <Welcome />;
}
