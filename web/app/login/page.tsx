"use client";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { internalReturnPath } from "@/lib/return-path";
import { useBranding } from "@/components/Branding";

export default function LoginPage() {
  const router = useRouter();
  const brand = useBranding();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const form = new FormData(e.currentTarget);
    try {
      await api("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({
          username: form.get("username"),
          password: form.get("password"),
        }),
      });
      const params = new URLSearchParams(window.location.search);
      router.push(internalReturnPath(params.get("returnTo"), window.location.origin));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="loginPage">
      <form className="loginCard" onSubmit={submit}>
        {brand.logo ? <img src={brand.logo} width={56} height={56} alt="" /> : <div className="loginLogo" aria-hidden="true" />}
        <h1>Sign in to {brand.name}</h1>
        <p>Access your private workspace.</p>
        {error && <div className="errorBox" role="alert">{error}</div>}
        <div className="field">
          <label htmlFor="user">Username</label>
          <input className="input" id="user" name="username" autoComplete="username" required />
        </div>
        <div className="field" style={{ marginTop: 13 }}>
          <label htmlFor="password">Password</label>
          <input className="input" type="password" id="password" name="password" autoComplete="current-password" required />
        </div>
        <button className="button primary" style={{ width: "100%", marginTop: 18 }} disabled={busy}>
          {busy ? "Authenticating…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
